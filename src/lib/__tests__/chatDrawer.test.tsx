import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";

// The drawer half of r2-capabilities-8 (with gate-live-8): it says what the
// server says when there is no answer, and which kind of build it is in.
const h = vi.hoisted(() => ({ source: "api" }));
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    get DATA_SOURCE() {
      return h.source;
    },
    FEATURES: { ...real.FEATURES, persistRuns: false, qcompassAuth: false, auditToolCalls: false },
  };
});
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`unexpected fixture ${path}`);
  },
  loadJsonlFixture: async function* (path: string) {
    if (h.source === "api") throw new Error(`fixture read in API mode: ${path}`);
    const text = readFileSync(resolve(__dirname, "../../../public/fixtures", path), "utf8");
    for (const line of text.trim().split("\n")) yield JSON.parse(line);
  },
  sleep: async () => {},
}));

// Each test imports the drawer afresh, Markdown renderer included.
vi.setConfig({ testTimeout: 30_000 });

type Sent = { modelId: string; provider?: string; messages: Array<Record<string, unknown>> };
let sent: Sent[] = [];
let answer = "";
const sse = (...events: Array<[string, unknown]>) =>
  events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

async function ask(question: string) {
  fireEvent.change(await screen.findByRole("textbox", { name: "Message the assistant" }), {
    target: { value: question },
  });
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));
}

async function openDrawer() {
  vi.resetModules();
  const [{ ChatDrawer }, { useChat }] = await Promise.all([
    import("@/components/chat/chat-drawer"),
    import("@/store/ui"),
  ]);
  useChat.getState().setOpen(true);
  render(createElement(ChatDrawer));
  return useChat;
}

beforeEach(() => {
  h.source = "api";
  sent = [];
  window.localStorage.clear();
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    expect(url).toBe("http://api.test/v1/chat");
    sent.push(JSON.parse(String(init.body)));
    return new Response(answer, { headers: { "Content-Type": "text/event-stream" } });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// The scripted answers are written from the bundled run, so its own summary says what they say.
const SUMMARY = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "public/fixtures/runs/kawai-kim-natural.json"), "utf8"),
  ) as { audit: { summary: { passed: number; total: number } } }
).audit.summary;
const AUDIT = `${SUMMARY.passed} of ${SUMMARY.total} audit checks`;

describe("the assistant drawer in an API build", () => {
  const MISSING =
    "BLOCKED-ON-JAMES:ANTHROPIC_API_KEY; the package 'anthropic' is not installed on this server";

  it("a server without a model says what is missing, in place of the answer", async () => {
    answer = sse(["error", { type: "error", code: "UNAVAILABLE", message: MISSING }]);
    await openDrawer();
    await ask("Summarise the audit");
    const error = await screen.findByTestId("chat-error");
    expect(error.textContent).toContain("The assistant isn't set up on this server yet.");
    expect(error.textContent).toContain(MISSING);
    expect(document.body.textContent).not.toMatch(/sample data|unreachable|Fixture mode/i);
  });

  it("any other failure is an unfinished answer, with what the server said", async () => {
    answer = sse(
      ["token", { type: "token", delta: "The audit" }],
      [
        "error",
        { type: "error", code: "UPSTREAM_FAILURE", message: "the anthropic provider failed" },
      ],
    );
    await openDrawer();
    await ask("Summarise the audit");
    const error = await screen.findByTestId("chat-error");
    expect(error.textContent).toContain("The assistant could not finish its answer.");
    expect(error.textContent).toContain("the anthropic provider failed");
    expect(screen.getByText("The audit")).toBeTruthy();
  });

  it("a stream that just stops is not a complete answer", async () => {
    answer = sse(["token", { type: "token", delta: "The audit" }]);
    await openDrawer();
    await ask("Summarise the audit");
    expect((await screen.findByTestId("chat-error")).textContent).toContain(
      "The connection closed before the answer was complete.",
    );
  });

  it("asks a hosted model, lets the API pick its provider, and never sends a failed answer back", async () => {
    // What an API build stored before: the local default no image can run.
    window.localStorage.setItem(
      "ucgle-chat",
      JSON.stringify({
        state: { conversationId: "c1", messages: [], selectedModelId: "llama-3.1-8b-instruct-q4" },
        version: 1,
      }),
    );
    answer = sse(["error", { type: "error", code: "UNAVAILABLE", message: MISSING }]);
    const chat = await openDrawer();
    await ask("first");
    await screen.findByTestId("chat-error");
    await vi.waitFor(() => expect(chat.getState().isStreaming).toBe(false));
    await ask("second");
    await vi.waitFor(() => expect(sent.length).toBe(2));
    expect(sent.map((b) => [b.modelId, b.provider])).toEqual([
      ["claude-sonnet-4-6", undefined],
      ["claude-sonnet-4-6", undefined],
    ]);
    expect(sent[1].messages.map((m) => [m.role, m.content])).toEqual([
      ["user", "first"],
      ["user", "second"],
    ]);
    // The API refuses a message with fields it doesn't know.
    const known = ["id", "role", "content", "toolCalls", "toolResults", "createdAt", "modelId"];
    for (const m of sent[1].messages) for (const k of Object.keys(m)) expect(known).toContain(k);
  });

  it("the footer says it is live", async () => {
    await openDrawer();
    expect((await screen.findByText(/Enter to send/)).textContent).toContain("Live backend");
  });
});

describe("the assistant drawer in a fixture build (R7)", () => {
  it("labels a scripted answer, and the footer says fixture mode", async () => {
    h.source = "fixtures";
    await openDrawer();
    expect((await screen.findByText(/Enter to send/)).textContent).toContain(
      "Fixture mode (no live backend)",
    );
    await ask("Summarise the audit");
    // The bundled run's own audit: chatTranscripts.test.ts holds the numbers to its file.
    expect(await screen.findByText(new RegExp(`${AUDIT} pass`))).toBeTruthy();
    expect((await screen.findByTestId("synthetic-fixture-badge")).textContent).toBe(
      "Synthetic fixture — not a computed result",
    );
    expect(sent).toEqual([]);
  });
});
