import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";

// Whose conversation it is, and what is scripted in it (g1pass-chat-after-signout,
// g1fe-chat-v1-history, g1fe-chat-aborted-label). The assistant's conversation
// stayed in localStorage after sign-out: the next user in that browser saw it,
// and their next question sent it to the model. A scripted answer stored
// without its label, by an earlier build or cut off half-way, did the same as
// if a model had written it.
const h = vi.hoisted(() => ({
  source: "api",
  session: null as unknown,
  /** `getSession` waits for this, as it does while a token is refreshed. */
  resolving: null as Promise<void> | null,
  listeners: new Set<(event: string, session: unknown) => void>(),
}));
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    get DATA_SOURCE() {
      return h.source;
    },
    FEATURES: { ...real.FEATURES, persistRuns: false, qcompassAuth: true, auditToolCalls: false },
  };
});
/** How many events of a transcript are out; a test lets the next ones go. */
let released = Infinity;
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`unexpected fixture ${path}`);
  },
  loadJsonlFixture: async function* (path: string, _delay: number, signal?: AbortSignal) {
    const text = readFileSync(resolve(__dirname, "../../../public/fixtures", path), "utf8");
    for (const [i, line] of text.trim().split("\n").entries()) {
      while (i >= released && !signal?.aborted) await new Promise((r) => setTimeout(r, 5));
      if (signal?.aborted) throw Object.assign(new Error("Aborted"), { name: "AbortError" });
      yield JSON.parse(line);
    }
  },
  sleep: async () => {},
}));
vi.mock("@/integrations/supabase/client", () => {
  const none = async () => ({ data: null, error: null });
  const query = { select: () => query, eq: () => Object.assign(none(), { maybeSingle: none }) };
  return {
    supabase: {
      from: () => query,
      auth: {
        getSession: async () => {
          await h.resolving;
          return { data: { session: h.session } };
        },
        onAuthStateChange: (fn: (event: string, session: unknown) => void) => {
          h.listeners.add(fn);
          return { data: { subscription: { unsubscribe: () => h.listeners.delete(fn) } } };
        },
        // A server that never answers: signing out must not wait for it.
        signOut: () => new Promise(() => {}),
        admin: { signOut: () => new Promise(() => {}) },
      },
    },
  };
});

// Each page load imports the app afresh, Markdown renderer included.
vi.setConfig({ testTimeout: 30_000 });

const STORE = "ucgle-chat";
const session = (name: string) => ({
  access_token: `jwt-${name}`,
  user: { id: `${name}-0000-4000-8000-000000000001`, email: `${name}@example.test` },
});
/** What Supabase tells every open tab. */
const announce = (event: string, next: unknown) =>
  act(async () => {
    h.session = next;
    for (const fn of h.listeners) fn(event, next);
  });

type Sent = { authorization: string | null; signal: AbortSignal; messages: string[] };
let sent: Sent[] = [];
/** The answer in progress: `say` sends a token, `end` completes it. */
let live: { say: (text: string) => void; end: () => void };

async function api(url: string, init: RequestInit): Promise<Response> {
  const authorization = (init.headers as Record<string, string>).Authorization ?? null;
  if (url.endsWith("/api/qcompass/tenants")) {
    return new Response(JSON.stringify([{ id: "acme", label: "acme", role: "member" }]));
  }
  expect(url).toBe("http://api.test/v1/chat");
  const { messages } = JSON.parse(String(init.body)) as {
    messages: Array<{ role: string; content: string }>;
  };
  sent.push({
    authorization,
    signal: init.signal!,
    messages: messages.map((m) => `${m.role}: ${m.content}`),
  });
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      const emit = (name: string, data: unknown) =>
        controller.enqueue(
          new TextEncoder().encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`),
        );
      live = {
        say: (delta) => emit("token", { type: "token", delta }),
        end: () => {
          emit("message_complete", { type: "message_complete", message: { role: "assistant" } });
          emit("end", {});
          controller.close();
        },
      };
      init.signal!.addEventListener("abort", () => {
        controller.error(Object.assign(new Error("Aborted"), { name: "AbortError" }));
      });
    },
  });
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}

/** A page load: new module state, the same browser. */
async function loadPage() {
  cleanup();
  vi.resetModules();
  h.listeners.clear();
  const [{ ChatDrawer }, { useChat }, { AuthProvider, useAuth }, keys] = await Promise.all([
    import("@/components/chat/chat-drawer"),
    import("@/store/ui"),
    import("@/lib/auth"),
    import("@/store/auth"),
  ]);
  const Who = () => {
    const { user, signOut } = useAuth();
    return createElement(
      "button",
      { onClick: () => void signOut(), "data-testid": "who" },
      user?.email ?? "nobody",
    );
  };
  render(createElement(AuthProvider, null, createElement(Who), createElement(ChatDrawer)) as never);
  const open = (on = true) => act(async () => useChat.getState().setOpen(on));
  await open();
  return { useChat, open, keys: keys.useAuth };
}

async function ask(question: string) {
  fireEvent.change(await screen.findByRole("textbox", { name: "Message the assistant" }), {
    target: { value: question },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Send message" }));
}
/** Ask and let the answer come in whole. */
async function converse(question: string, answer: string) {
  const before = sent.length;
  await ask(question);
  await vi.waitFor(() => expect(sent.length).toBe(before + 1));
  await act(async () => {
    live.say(answer);
    live.end();
  });
  expect(await screen.findByText(answer)).toBeTruthy();
  await screen.findByRole("button", { name: "Send message" });
}
const log = () => screen.getByRole("log").textContent ?? "";
const stored = () => window.localStorage.getItem(STORE) ?? "";
const badges = () => screen.queryAllByTestId("synthetic-fixture-badge").length;

// The scripted answers are written from the bundled run, so its own summary says what they say.
const SUMMARY = (
  JSON.parse(
    readFileSync(resolve(process.cwd(), "public/fixtures/runs/kawai-kim-natural.json"), "utf8"),
  ) as { audit: { summary: { passed: number; total: number } } }
).audit.summary;
const AUDIT = `${SUMMARY.passed} of ${SUMMARY.total} audit checks`;
const SCRIPTED = `${AUDIT} pass, and the audit has a blocking failure.`;
const oldStore = (version: number) =>
  JSON.stringify({
    state: {
      conversationId: "c1",
      messages: [
        { id: "1", role: "user", content: "Summarise the audit", createdAt: "2026-11-01" },
        { id: "2", role: "assistant", content: SCRIPTED, createdAt: "2026-11-01" },
      ],
      selectedModelId: "llama-3.1-8b-instruct-q4",
    },
    version,
  });

beforeEach(() => {
  h.source = "api";
  h.session = null;
  h.resolving = null;
  released = Infinity;
  sent = [];
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(api));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a conversation stored by an earlier build (g1fe-chat-v1-history)", () => {
  // v1 stored scripted answers without a label. v2 labelled the complete ones
  // only, and did not say whose the conversation was.
  it.each([1, 2])("version %i: it is neither shown nor sent to the model", async (version) => {
    window.localStorage.setItem(STORE, oldStore(version));
    h.session = session("ana");
    await loadPage();
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    await converse("hello", "Hello.");
    expect(sent.map((s) => s.messages)).toEqual([["user: hello"]]);
    expect(log()).not.toContain(SCRIPTED);
    expect(stored()).not.toContain(SCRIPTED);
  });
});

describe("every scripted answer says so from its first character (g1fe-chat-aborted-label)", () => {
  it("while it is written, when it is cut off, after a reload, and in an API build", async () => {
    h.source = "fixtures";
    released = 0;
    const page = await loadPage();
    await ask("Summarise the audit");
    // Nothing has been said yet.
    expect(await screen.findByText("thinking…")).toBeTruthy();
    expect(badges()).toBe(1);
    released = 25;
    await vi.waitFor(() => expect(log()).toContain(AUDIT));
    expect(log()).not.toContain("This answer is scripted");
    expect(badges()).toBe(1);

    await page.open(false);
    released = Infinity;
    await vi.waitFor(() => expect(page.useChat.getState().isStreaming).toBe(false));
    await page.open();
    expect(log()).toContain(AUDIT);
    expect(log()).not.toContain("This answer is scripted"); // cut off
    expect(badges()).toBe(1);

    await loadPage();
    await vi.waitFor(() => expect(log()).toContain(AUDIT));
    expect(badges()).toBe(1);

    // The same browser, once this origin serves a build with an API.
    h.source = "api";
    await loadPage();
    await vi.waitFor(() => expect(log()).toContain(AUDIT));
    expect(badges()).toBe(1);
    await converse("hello", "Hello.");
    expect(badges()).toBe(1); // the model's answer is not scripted
    expect(sent.map((s) => s.messages)).toEqual([["user: Summarise the audit", "user: hello"]]);
  });
});

describe("a conversation ends with its owner's session (g1pass-chat-after-signout)", () => {
  const ANA = "What is wrong with my unpublished run qc_ana?";
  const ANSWER = "The run qc_ana stopped early.";

  it.each(["api", "fixtures"])(
    "in a build with %s: signing out leaves nothing of it for the next user",
    async (source) => {
      h.source = source;
      h.session = session("ana");
      const page = await loadPage();
      await screen.findByText("ana@example.test");
      if (source === "api") await converse(ANA, ANSWER);
      else {
        await ask(ANA);
        await vi.waitFor(() => expect(stored()).toContain("load_run"));
        await vi.waitFor(() => expect(page.useChat.getState().isStreaming).toBe(false));
      }
      expect(stored()).toContain(ANA);
      act(() => {
        page.useChat.getState().setDraft("and qc_ana_2?");
        page.useChat.getState().addContext({ kind: "run", label: "qc_ana", runId: "qc_ana" });
      });

      act(() => page.useChat.getState().setOpen(false));
      fireEvent.click(screen.getByTestId("who"));
      // Before anything is awaited: the user may close the tab right now.
      expect(stored()).not.toContain("qc_ana");
      expect(page.useChat.getState()).toMatchObject({ messages: [], draft: "", contextChips: [] });

      await announce("SIGNED_IN", session("ben"));
      await page.open();
      expect(await screen.findByText("No conversation yet.")).toBeTruthy();
      expect(document.body.textContent).not.toContain("qc_ana");
      if (source === "api") {
        await converse("hello", "Hello.");
        expect(sent.at(-1)).toMatchObject({
          authorization: "Bearer jwt-ben",
          messages: ["user: hello"],
        });
      }
    },
  );

  it("a session that ended elsewhere: the next page load shows it to nobody else", async () => {
    h.session = session("ana");
    await loadPage();
    await converse(ANA, ANSWER);
    expect(stored()).toContain(ANA);
    // Expired, or signed out in another browser: this one was never told.
    h.session = null;
    let resolved = () => {};
    h.resolving = new Promise((r) => (resolved = r));
    await loadPage();
    // Not even while it is still being found out who is here.
    expect(await screen.findByText("Checking your session…")).toBeTruthy();
    expect(log()).not.toContain("qc_ana");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "hello" } });
    expect(
      (screen.getByRole("button", { name: "Send message" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    await act(async () => resolved());
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    expect(stored()).not.toContain("qc_ana");
  });

  it("another user's session on this page ends it, a visitor's conversation too", async () => {
    await loadPage();
    await converse("asked by nobody", "Answered to nobody.");
    await announce("SIGNED_IN", session("ana"));
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    await converse(ANA, ANSWER);
    await announce("SIGNED_IN", session("ben")); // signed in from another tab
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    expect(stored()).not.toContain("qc_ana");
    expect(sent.map((s) => s.messages)).toEqual([["user: asked by nobody"], [`user: ${ANA}`]]);
  });

  it("an answer in progress stops, and none of it reaches the next conversation", async () => {
    h.session = session("ana");
    const page = await loadPage();
    await ask(ANA);
    await vi.waitFor(() => expect(sent.length).toBe(1));
    await act(async () => live.say("The run qc_ana"));
    expect(await screen.findByText("The run qc_ana")).toBeTruthy();
    const anas = sent[0].signal;
    await announce("SIGNED_OUT", null);
    expect(anas.aborted).toBe(true);
    await announce("SIGNED_IN", session("ben"));
    await converse("hello", "Hello.");
    expect(page.useChat.getState().messages.map((m) => m.content)).toEqual(["hello", "Hello."]);
  });

  it("an API key is a caller too: dropping or changing it ends the conversation", async () => {
    const page = await loadPage();
    await act(async () => page.keys.getState().setToken("qck_ana"));
    await converse(ANA, ANSWER);
    await act(async () => page.keys.getState().setToken("qck_ben"));
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    await converse("hello from ben", "Hello.");
    expect(sent.at(-1)).toMatchObject({
      authorization: "Bearer qck_ben",
      messages: ["user: hello from ben"],
    });
    await act(async () => page.keys.getState().signOut());
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    expect(stored()).not.toMatch(/qc_ana|from ben|qck_/);
  });

  it("signing out forgets an API key the user had set as well", async () => {
    h.session = session("ana");
    const page = await loadPage();
    await act(async () => page.keys.getState().setToken("qck_ana"));
    await converse(ANA, ANSWER);
    fireEvent.click(screen.getByTestId("who")); // the user menu's "Sign out"
    expect(page.keys.getState().token).toBeNull();
    expect(await screen.findByText("No conversation yet.")).toBeTruthy();
    await announce("SIGNED_IN", session("ben"));
    await converse("hello from ben", "Hello.");
    expect(sent.at(-1)).toMatchObject({
      authorization: "Bearer jwt-ben",
      messages: ["user: hello from ben"],
    });
  });
});

describe("its owner keeps it", () => {
  it("over a reload, a token refresh and a second look at the session", async () => {
    h.session = session("ana");
    await loadPage();
    await converse("first", "One.");
    await announce("TOKEN_REFRESHED", { ...session("ana"), access_token: "jwt-ana-2" });
    await loadPage();
    await vi.waitFor(() => expect(log()).toContain("One."));
    await converse("second", "Two.");
    expect(sent.at(-1)?.messages).toEqual(["user: first", "assistant: One.", "user: second"]);
  });

  it("what is typed and pinned before the session is known stays", async () => {
    h.session = session("ana");
    let resolved = () => {};
    h.resolving = new Promise((r) => (resolved = r));
    const page = await loadPage();
    act(() => {
      page.useChat.getState().setDraft("half a question");
      page.useChat.getState().addContext({ kind: "run", label: "qc_1", runId: "qc_1" });
    });
    await act(async () => resolved());
    await screen.findByText("ana@example.test");
    expect(page.useChat.getState()).toMatchObject({
      draft: "half a question",
      contextChips: [{ runId: "qc_1" }],
    });
  });
});
