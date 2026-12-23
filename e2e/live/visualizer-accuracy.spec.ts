/**
 * P4-04 done-when: "an accuracy test proves no physical value is computed in the
 * browser and a real run renders."
 *
 * Real runs, computed by the worker the live stack starts. Each page is compared
 * with the HDF5 file the run's engine left in its bucket, which
 * `timeline_numbers.py` reads with h5py and zarr alone:
 *
 * 1. every number on the six-panel page carries the name of its quantity in the
 *    accuracy contract, and is that file's number at that frame;
 * 2. the same page fed a store whose numbers contradict one another repeats them.
 *    Anything the browser worked out from the others would differ;
 * 3. the same for a statmech and a chemistry run.
 *
 * `src/lib/__tests__/accuracyContract.test.ts` reads the panels' source for
 * arithmetic on these quantities, and `visualizerTamper.test.tsx` checks what the
 * charts are given.
 */
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { LIVE_API_URL, LIVE_BUCKETS_FILE } from "./urls";

const HERE = dirname(fileURLToPath(import.meta.url));
test.use({ actionTimeout: 30_000 });
const ROOT = resolve(HERE, "../..");
const TMP = mkdtempSync(join(tmpdir(), "viz-accuracy-"));
type Numbers = Record<string, string[]>;

/** `timeline_numbers.py` with these arguments; its JSON. */
function python(...args: string[]): string {
  return execFileSync(
    "uv",
    ["run", "--frozen", "python", join(HERE, "timeline_numbers.py"), ...args],
    { cwd: ROOT, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] },
  );
}

/** The HDF5 file this run's engine left, straight from the bucket. */
function sourceFile(runId: string): string {
  const dir = join(readFileSync(LIVE_BUCKETS_FILE, "utf8"), "run-artifacts", runId);
  const files = readdirSync(dir).filter((f) => /^visualization-.*\.h5$/.test(f));
  expect(files).toHaveLength(1);
  return join(dir, files[0]);
}

const runs = (domain: string) => `${LIVE_API_URL}/api/qcompass/domains/${domain}/runs`;

/** Submit `data` and wait until the run's timeline is baked. */
async function bakedRun(request: APIRequestContext, domain: string, data: object): Promise<string> {
  const submitted = await request.post(runs(domain), { data });
  expect(submitted.status(), await submitted.text()).toBe(202);
  const { runId } = (await submitted.json()) as { runId: string };
  await expect
    .poll(
      async () => {
        const url = `${runs(domain)}/${runId}/visualization?frames=1`;
        const got = (await (await request.get(url)).json()) as { status?: string; detail?: string };
        return got.status === "baked" ? "baked" : got.detail;
      },
      { timeout: 240_000, intervals: [1000] },
    )
    .toBe("baked");
  return runId;
}

/** Every number the page shows as the engine's, by quantity. */
async function shown(page: Page): Promise<Numbers> {
  return page.locator("[data-contract]").evaluateAll((elements) => {
    const out: Record<string, string[]> = {};
    for (const e of elements)
      (out[e.getAttribute("data-contract")!] ??= []).push((e.textContent ?? "").trim());
    return out;
  });
}

/**
 * Text of the panels that looks like a computed number and says nothing of where it
 * is from: what is left without the contract's elements, chart axes and the
 * engine's own words (its refusals, and what a phase or the axis means).
 */
async function unnamedNumbers(page: Page): Promise<string[]> {
  return page.getByTestId("visualizer-layout").evaluate((layout) => {
    const copy = layout.cloneNode(true) as HTMLElement;
    const known = [
      "[data-contract]",
      '[class*="recharts-cartesian-axis"]',
      ".katex",
      '[data-testid="lepton-flow-refusal"]',
      // The engine's note, compared word for word below, and the detector curves' citation.
      '[data-testid="sgwb-note"]',
      '[data-testid="sgwb-detector-note"]',
      '[data-testid="cosmology-run-header"]',
      '[data-testid="visualizer-transport"]',
    ];
    copy.querySelectorAll(known.join(",")).forEach((e) => e.remove());
    const text = [...copy.querySelectorAll("*")]
      .flatMap((e) => [...e.childNodes])
      .filter((n) => n.nodeType === 3 && !["STYLE", "SCRIPT"].includes(n.parentElement!.tagName))
      .map((n) => n.textContent ?? "");
    return text.filter((t) => /\d\.\d|\de[-+−]?\d|\d×10/i.test(t));
  });
}

async function openFrame(page: Page, runId: string, frame: number): Promise<void> {
  await page.goto(`/visualizer/${runId}?frame=${frame}`);
  await expect(page.getByTestId("visualizer-lepton-flow")).toContainText(`frame ${frame}`);
  await expect(page.getByText("Loading chart…")).toHaveCount(0);
}

test.describe("the visualizer computes no physical value (P4-04)", () => {
  test.describe.configure({ mode: "serial" });
  let runId = "";
  let frames: number[] = [];
  let store = "";

  test("a real F1 run renders, and its every number is the engine's", async ({ page, request }) => {
    const bundled = JSON.parse(
      readFileSync(resolve(ROOT, "public/fixtures/runs/kawai-kim-natural.json"), "utf8"),
    );
    runId = await bakedRun(request, "cosmology.ucglef1", {
      manifest: {
        domain: "cosmology",
        version: "1.0",
        problem: { ...bundled.config, precision: "fast" },
        backend_request: { kind: "classical" },
      },
    });
    const url = `${runs("cosmology.ucglef1")}/${runId}/visualization`;
    const meta = (await (await request.get(`${url}?frames=1`)).json()) as {
      synthetic: boolean;
      source: string;
      manifest: {
        frame_count: number;
        transform_provenance: unknown[];
        metadata: { phase_boundaries: Record<string, [number, number]> };
      };
    };
    expect([meta.synthetic, meta.source]).toEqual([false, "engine"]);
    expect(meta.manifest.transform_provenance.length).toBeGreaterThan(5);
    store = join(TMP, "store.zip");
    writeFileSync(store, await (await request.get(`${url}/store`)).body());
    const phases = meta.manifest.metadata.phase_boundaries;
    expect(Object.keys(phases)).toEqual(
      expect.arrayContaining(["inflation", "reheating", "radiation", "sphaleron"]),
    );
    frames = [
      ...new Set([
        0,
        60,
        phases.reheating[0] - 1,
        ...Object.values(phases).map(([first]) => first),
        meta.manifest.frame_count - 1,
      ]),
    ].sort((a, b) => a - b);

    const fixtureReads: string[] = [];
    await page.route("**/fixtures/**", (route) => {
      // The equations of the formula panel: reference text, no result (dataSource.test.ts).
      if (route.request().url().endsWith("/fixtures/formulas/F1-F7.json")) return route.continue();
      fixtureReads.push(route.request().url());
      return route.abort();
    });
    const want = JSON.parse(
      python("expected", store, "--source", sourceFile(runId), ...frames.map(String)),
    ) as Record<string, Numbers>;
    for (const frame of frames) {
      await openFrame(page, runId, frame);
      expect(await shown(page), `frame ${frame}`).toEqual(want[String(frame)]);
      expect(await unnamedNumbers(page), `frame ${frame}`).toEqual([]);
      // One spectrum and one integrand per run: their panels say whose frame they are.
      for (const [panel, texts] of Object.entries(want.panels))
        for (const text of texts) await expect(page.getByTestId(panel)).toContainText(text);
    }

    // How it was made, with the numbers of the seam between M2 and M1.
    await page.getByRole("button", { name: "Provenance" }).click();
    const made = page.getByTestId("timeline-provenance-run");
    await expect(made).toContainText("ucgle_f1.viz_export.mode_histories");
    expect(await shown(page)).toMatchObject(want.join);
    await page.keyboard.press("Escape");

    // It renders: six panels, curves in the three charts, and no synthetic label.
    await expect(page.getByTestId("visualizer-gb-window")).toBeVisible();
    for (const panel of ["visualizer-gb-window", "visualizer-sgwb", "visualizer-anomaly"]) {
      const curves = page.getByTestId(panel).locator("path.recharts-line-curve");
      await expect(curves.first()).toHaveAttribute("d", /^M.*[LC]/);
    }
    await openFrame(page, runId, 60);
    await expect(page.locator("canvas").first()).toBeVisible();
    await expect(page.getByTestId("phase-space-note")).toContainText(/\d+ modes/);
    await expect(page.locator("body")).not.toContainText(/synthetic/i);
    // Decision 23: no number for a refused η_B, and never the observed value.
    await expect(page.getByTestId("lepton-flow-refusal")).toContainText("η_B not published:");
    await expect(page.locator("body")).not.toContainText(/6\.1\d*\s*(e-10|×10)/);
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  test("the page repeats a store whose numbers contradict one another", async ({
    page,
    request,
  }) => {
    expect(store, "the run of the test before (these run in order)").not.toBe("");
    const tampered = join(TMP, "tampered.zip");
    python("tamper", store, tampered);
    const url = `${runs("cosmology.ucglef1")}/${runId}/visualization/store`;
    const headers = (await request.get(url)).headers();
    let served = 0;
    await page.route(url, (route) => {
      served += 1;
      return route.fulfill({
        body: readFileSync(tampered),
        contentType: headers["content-type"],
        headers: { "access-control-allow-origin": "*" },
      });
    });
    const args = frames.map(String);
    const want = JSON.parse(python("expected", tampered, ...args)) as Record<string, Numbers>;
    const real = JSON.parse(python("expected", store, ...args)) as Record<string, Numbers>;
    for (const frame of frames) {
      expect(want[String(frame)]).not.toEqual(real[String(frame)]);
      await openFrame(page, runId, frame);
      expect(await shown(page), `frame ${frame}`).toEqual(want[String(frame)]);
    }
    expect(served, "the browser read the tampered store").toBeGreaterThanOrEqual(frames.length);
  });

  for (const { domain, data } of [
    {
      domain: "statmech.sampling",
      data: { kind: "qae", qae: { n_samples: 4096, truth: 0.3 }, seed: 7 },
    },
    {
      domain: "chemistry.molecular",
      data: { molecule: "H2", backend_preference: "classical", geometry: "H 0 0 0; H 0 0 0.9" },
    },
  ]) {
    test(`${domain}: a real run's panels print the engine's numbers`, async ({ page, request }) => {
      const id = await bakedRun(request, domain, data);
      await page.goto(`/domains/${domain}/visualizer/${id}`);
      const surface = page.getByTestId("domain-visualizer");
      await expect(surface).toBeVisible();
      await expect(surface.getByTestId("synthetic-fixture-label")).toHaveCount(0);
      const slider = surface.getByRole("slider");
      await slider.focus();
      await slider.press("End");
      const want = JSON.parse(python("domain", sourceFile(id))) as Numbers;
      await expect.poll(() => shown(page)).toEqual(want);
    });
  }
});
