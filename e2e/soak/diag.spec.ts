import { existsSync, readFileSync, writeFileSync, createWriteStream } from "node:fs";
import { test } from "@playwright/test";
import { LIVE_SOAK_FILE } from "../live/urls";
const OUT = process.env.DIAG_OUT!;
test("diag", async ({ page }) => {
  while (!existsSync(LIVE_SOAK_FILE)) await new Promise((r) => setTimeout(r, 300));
  const run = readFileSync(LIVE_SOAK_FILE, "utf8");
  await page.goto(`/visualizer/${run}`);
  await page.getByTestId("visualizer-no-timeline").waitFor();
  writeFileSync(`${LIVE_SOAK_FILE}.go`, "");
  const t0 = Date.now();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("HeapProfiler.enable");
  const snap = async (name: string) => {
    const s = createWriteStream(`${OUT}/${name}.heapsnapshot`);
    const on = (e: { chunk: string }) => s.write(e.chunk);
    cdp.on("HeapProfiler.addHeapSnapshotChunk", on);
    await cdp.send("HeapProfiler.takeHeapSnapshot", { reportProgress: false });
    cdp.off("HeapProfiler.addHeapSnapshotChunk", on);
    await new Promise((r) => s.end(r));
  };
  const n = { hi: 0, lo: 0 };
  const seen: number[] = [];
  while (Date.now() - t0 < 230_000) {
    await page.waitForTimeout(3000);
    await cdp.send("HeapProfiler.collectGarbage");
    const { usedSize } = await cdp.send("Runtime.getHeapUsage");
    const mb = usedSize / 1048576;
    const s = (Date.now() - t0) / 1000;
    seen.push(mb);
    const lo = Math.min(...seen.slice(-15));
    let what = "";
    if (s > 80) {
      const k = mb > lo + 3 ? "hi" : "lo";
      if (n[k] < 2) { n[k]++; what = `${k}${n[k]}`; await snap(what); }
    }
    console.log(`DIAG ${s.toFixed(0)} ${mb.toFixed(1)} ${what}`);
  }
});
