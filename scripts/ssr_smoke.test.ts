// @vitest-environment node
/**
 * scripts/ssr_smoke.sh must leave nothing running (ops5-ssr-smoke): it killed
 * `npx` and left the `wrangler dev` that npx had started, which then answered
 * on the port of the next run. Here a stand-in `npx` starts a server as a child
 * of its own, as the real one does, and answers as the Worker should.
 */
import { spawn, spawnSync } from "node:child_process";
import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { delimiter, join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Each run waits for a server to come up, and a loaded machine takes its time.
vi.setConfig({ testTimeout: 60_000 });

const SMOKE = resolve(__dirname, "ssr_smoke.sh");
const SERVER = `
import { createServer } from "node:http";
const port = process.argv[process.argv.indexOf("--port") + 1];
const HEADERS = {
  "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
  "X-Frame-Options": "DENY",
  "Strict-Transport-Security": "max-age=63072000",
  "X-Content-Type-Options": "nosniff",
  ...(process.env.LONG ? { "X-Long-1": "x".repeat(9e4), "X-Long-2": "x".repeat(9e4) } : {}),
};
const STATUS = [[/^\\/$|^\\/(pricing|status)$/, 200], [/^\\/%ff$/, 400], [/^\\/\\//, 308], [/^\\/visualizer\\//, 307]];
createServer((req, res) => {
  const status = STATUS.find(([path]) => path.test(req.url))?.[1] ?? 404;
  const bare = process.env.BARE === req.url;
  res.writeHead(status, bare ? {} : HEADERS).end();
}).listen(Number(port), "127.0.0.1");
`;
const NPX = `#!/usr/bin/env bash
node "$STUB/server.mjs" "$@" &
echo $! >"$STUB/pid"
wait
`;

let stub: string;
let port: number;
/** Does anything answer on the port? (The pid of a killed process can outlive it.) */
const answers = () =>
  fetch(`http://127.0.0.1:${port}/`).then(
    () => true,
    () => false,
  );
const environment = (extra: Record<string, string> = {}) => ({
  ...process.env,
  PATH: `${stub}${delimiter}${process.env.PATH}`,
  STUB: stub,
  SSR_SMOKE_PORT: String(port),
  ...extra,
});
const smoke = (extra?: Record<string, string>) =>
  spawnSync("bash", [SMOKE], { encoding: "utf8", timeout: 50_000, env: environment(extra) });

beforeEach(async () => {
  stub = mkdtempSync(join(tmpdir(), "ssr-smoke-"));
  writeFileSync(join(stub, "server.mjs"), SERVER);
  writeFileSync(join(stub, "npx"), NPX);
  chmodSync(join(stub, "npx"), 0o755);
  const probe = createServer().listen(0, "127.0.0.1");
  await new Promise((ready) => probe.once("listening", ready));
  port = (probe.address() as AddressInfo).port;
  await new Promise((closed) => probe.close(closed));
});
afterEach(() => {
  try {
    process.kill(Number(readFileSync(join(stub, "pid"), "utf8")), "SIGKILL");
  } catch {
    /* it is gone, as it should be */
  }
  rmSync(stub, { recursive: true, force: true });
});

describe("scripts/ssr_smoke.sh", () => {
  it.each([
    ["passes", {}, 0],
    ["fails", { BARE: "/%ff" }, 1],
  ])("stops the server npx started when it %s", async (_, env, status) => {
    const run = smoke(env);
    expect(run.status, run.stdout + run.stderr).toBe(status);
    expect(readFileSync(join(stub, "pid"), "utf8")).toMatch(/^\d+$/m); // it was started
    expect(await answers()).toBe(false);
  });

  it("checks the answers Start gives before any app code (ops5-start-headers)", () => {
    expect(smoke().stdout).toMatch(/headers 400 \/%ff\nheaders 308 \/\/r5-probe\/\n/);
    for (const path of ["/%ff", "//r5-probe/"]) {
      const run = smoke({ BARE: path });
      expect(run.status).toBe(1);
      expect(run.stdout).toContain(`headers ${path}: missing CSP frame-ancestors 'none'`);
    }
  });

  it("does not miss a header because grep found it early", () => {
    // More than a pipe holds after the headers: what fed grep died of SIGPIPE every time.
    const run = smoke({ LONG: "1" });
    expect(run.stdout).not.toContain("missing");
    expect(run.status).toBe(0);
  });

  it("refuses a port that something else answers on", async () => {
    // In a process of its own: spawnSync blocks this one.
    const other = createServer((_, res) => res.end());
    await new Promise<void>((ready) => other.listen(port, "127.0.0.1", ready));
    const run = spawn("bash", [SMOKE], { env: environment() });
    let stderr = "";
    run.stderr.on("data", (chunk) => (stderr += chunk));
    const status = await new Promise((done) => run.once("close", done));
    await new Promise((closed) => other.close(closed));
    expect(status).toBe(1);
    expect(stderr).toContain(`port ${port} is in use`);
  });
});
