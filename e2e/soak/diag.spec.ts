import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { test } from "@playwright/test";
import { LIVE_SOAK_FILE } from "../live/urls";
test("diag", async ({ page }) => {
  while (!existsSync(LIVE_SOAK_FILE)) await new Promise((r) => setTimeout(r, 300));
  const run = readFileSync(LIVE_SOAK_FILE, "utf8");
  await page.goto(`/visualizer/${run}`);
  await page.getByTestId("visualizer-no-timeline").waitFor();
  writeFileSync(`${LIVE_SOAK_FILE}.go`, "");
  const t0 = Date.now();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("HeapProfiler.enable");
  while (Date.now() - t0 < 240_000) {
    await page.waitForTimeout(1500);
    const mb: string[] = [];
    for (let i = 0; i < 4; i++) {
      await cdp.send("HeapProfiler.collectGarbage");
      mb.push(((await cdp.send("Runtime.getHeapUsage")).usedSize / 1048576).toFixed(1));
    }
    console.log(`DIAG ${((Date.now() - t0) / 1000).toFixed(0)} ${mb.join(" ")}`);
  }
});
