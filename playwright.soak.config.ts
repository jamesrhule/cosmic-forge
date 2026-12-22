import live from "./playwright.live.config";

/**
 * The visualizer's soak (P4-05): the live stack with a source that streams for
 * `LIVE_SOAK_SECONDS` (ten minutes in CI, job `viz-soak`), and one spec that watches the
 * memory of the server and of the page meanwhile.
 */
const seconds = Number((process.env.LIVE_SOAK_SECONDS ??= "600"));

export default {
  use: { ...live.use, trace: (process.env.DIAG_TRACE ?? "retain-on-failure") as "off" },
  ...live,
  testDir: "./e2e/soak",
  retries: 0,
  timeout: (seconds + 300) * 1000,
};
