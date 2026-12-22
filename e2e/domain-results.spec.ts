/**
 * P4-03 done-when: every domain's Result and visualizer, on the all-domains
 * production build. Replaces `domain-shell-coming-online.spec.ts`, which pinned
 * the placeholder cards.
 *
 * Every bundled run of every domain opens a Result of that domain with the
 * numbers its fixture holds, and a visualizer with all of the domain's panels
 * and the synthetic label (R7). No page says "coming online".
 */
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { DEFAULT_URL, DOMAINS_URL } from "./urls";
import { fixture, sci3, type RunFixture } from "./fixture-data";

const PLACEHOLDER = /coming[ -]online|depth pass|follow-up pass/i;

const DOMAINS: Array<{
  id: string;
  dir: string;
  label: string;
  result: (run: RunFixture) => string;
  panels: RegExp[];
}> = [
  {
    id: "chemistry.molecular",
    dir: "chemistry",
    label: "Chemistry",
    result: () => "chemistry-result",
    panels: [
      /^Orbital occupation$/,
      /^SCF energy convergence$/,
      /^Slater (flow|determinants)/,
      /^Active Hamiltonian terms$/,
    ],
  },
  {
    id: "condmat.lattice",
    dir: "condmat",
    label: "Condensed Matter",
    result: () => "condmat-result",
    panels: [
      /^Lattice \+ bond strengths$/,
      /^OTOC butterfly cone$/,
      /^Spectral function A\(k, ω\)$/,
    ],
  },
  {
    id: "amo.rydberg",
    dir: "amo",
    label: "AMO",
    result: () => "amo-result",
    panels: [/^Neutral-atom array$/, /^Blockade correlations/],
  },
  {
    id: "hep.lattice",
    dir: "hep",
    label: "HEP",
    result: () => "hep-result",
    panels: [
      /^Gauge plaquettes/,
      /^Chiral condensate/,
      /^String tension \/ breaking$/,
      /^Particle observables$/,
    ],
  },
  {
    id: "nuclear.structure",
    dir: "nuclear",
    label: "Nuclear",
    result: () => "nuclear-result",
    panels: [/^Shell occupation/, /^LNV (tracker|indicator)/, /^model_domain · /],
  },
  {
    id: "gravity.syk",
    dir: "gravity",
    label: "Gravity",
    result: (run) =>
      run.is_learned_hamiltonian ? "gravity-result-with-warning" : "gravity-result",
    panels: [/^Energy spectrum$/, /^Spectral form factor g\(t\)$/],
  },
  {
    id: "statmech.sampling",
    dir: "statmech",
    label: "Stat Mech",
    result: () => "statmech-result",
    panels: [/^Estimator trace$/],
  },
];

const runsOf = (dir: string) =>
  readdirSync(join(process.cwd(), "public", "fixtures", dir, "runs"))
    .filter((f) => f.endsWith(".json"))
    .map((f) => fixture<RunFixture>(`${dir}/runs/${f}`));

function watch(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy|hydrat/i.test(m.text())) {
      errors.push(m.text());
    }
  });
  return errors;
}

/** The numbers a run fixture holds, as the Result page writes them. */
function expectedNumbers(run: RunFixture): string[] {
  const e = run.energies;
  const energies = [e?.classical_energy, e?.quantum_energy].filter((v) => typeof v === "number");
  const shown =
    run.domain === "chemistry.molecular"
      ? energies.map((v) => `${v.toFixed(6)} Ha`)
      : energies.map(sci3);
  return [
    ...shown,
    ...(run.quantities ?? []).map((q) =>
      typeof q.uncertainty === "number"
        ? `${sci3(q.value)} ± ${sci3(q.uncertainty)}`
        : sci3(q.value),
    ),
    ...Object.values(run.particle_obs ?? {}).map(
      (o) => `${sci3(o.value)} ± ${sci3(o.uncertainty)}`,
    ),
  ];
}

for (const d of DOMAINS) {
  test.describe(`${d.id}`, () => {
    test.use({ baseURL: DOMAINS_URL });
    const runs = runsOf(d.dir);

    test("has bundled runs", () => expect(runs.length).toBeGreaterThanOrEqual(3));

    for (const run of runs) {
      test(`${run.id}: Result shows the domain's component with the run's numbers`, async ({
        page,
      }) => {
        const errors = watch(page);
        await page.goto(`/domains/${d.id}/runs/${run.id}`);

        await expect(page.getByRole("heading", { level: 1 })).toContainText(d.label);
        const tabs = page.getByRole("navigation", { name: /sections/ });
        for (const t of ["Configurator", "Runs", "Research", "Visualizer"]) {
          await expect(tabs.getByRole("link", { name: t })).toBeVisible();
        }
        const result = page.getByTestId(d.result(run));
        await expect(result).toBeVisible();
        const text = (await result.textContent()) ?? "";
        const numbers = expectedNumbers(run);
        expect(numbers.length, "the fixture holds numbers").toBeGreaterThan(0);
        for (const n of numbers) expect(text).toContain(n);
        for (const q of run.quantities ?? []) expect(text).toContain(q.label);

        // R18: provenance on every result, and the synthetic badge (R7).
        await expect(
          result.getByRole("heading", { name: "Provenance", exact: true }),
        ).toBeVisible();
        await expect(result).toContainText(String(run.provenance.classical_reference_hash));
        await expect(
          page.getByTestId("run-detail-header").getByTestId("synthetic-fixture-badge"),
        ).toBeVisible();

        // The problem that ran, or that the record doesn't hold it.
        const problem = page.getByTestId("run-problem");
        const kept = (run.payload.result as { instance?: unknown } | undefined)?.instance;
        await expect(problem).toBeVisible();
        if (kept) await expect(problem.locator("dd").first()).toBeVisible();
        else await expect(problem).toContainText("doesn't hold the problem");

        expect(await page.locator("body").innerText()).not.toMatch(PLACEHOLDER);
        expect(errors).toEqual([]);

        // From the result to its visualizer.
        await page.getByTestId("open-visualizer").click();
        await expect(page).toHaveURL(new RegExp(`/domains/${d.id}/visualizer/${run.id}$`));
      });

      test(`${run.id}: visualizer shows every panel with data, labelled synthetic`, async ({
        page,
      }) => {
        const errors = watch(page);
        const response = await page.goto(`/domains/${d.id}/visualizer/${run.id}`);
        expect(response?.status(), "SSR status").toBe(200);
        const surface = page.getByTestId("domain-visualizer");
        await expect(surface).toBeVisible();
        await expect(surface.getByTestId("synthetic-fixture-label")).toBeVisible();
        const panels = page.getByTestId("domain-visualizer-panels");
        for (const title of d.panels) {
          await expect(panels.getByText(title).first()).toBeVisible();
        }
        // The frames are this run's: the counter says how many there are.
        await expect(surface).toContainText(/[1-9]\d* \/ [1-9]\d* frames/);
        expect(await page.locator("body").innerText()).not.toMatch(PLACEHOLDER);
        expect(errors).toEqual([]);
      });
    }

    test("runs list and research page hold the domain's runs, not a placeholder", async ({
      page,
    }) => {
      for (const tab of ["runs", "research", "visualizer"]) {
        await page.goto(`/domains/${d.id}/${tab}`);
        await expect(page.locator("main").last()).toContainText(/\S/);
        await expect(page.getByText(/^Loading/)).toHaveCount(0);
        expect(await page.locator("body").innerText()).not.toMatch(PLACEHOLDER);
      }
      await page.goto(`/domains/${d.id}/research`);
      const table = page.getByTestId("domain-runs-table");
      await expect(table.locator("tbody tr[data-run]")).toHaveCount(runs.length);
    });

    test("flag off → not reachable", async ({ page }) => {
      const response = await page.goto(`${DEFAULT_URL}/domains/${d.id}/runs/${runs[0].id}`);
      expect(response?.status()).toBe(404);
    });
  });
}

test.describe("what the panels and results draw", () => {
  test.use({ baseURL: DOMAINS_URL });

  // The theme's colours are oklch(); wrapped in hsl() they are no colour, and
  // the line a chart is about was not there.
  test("chart lines and bars have a colour the browser can draw", async ({ page }) => {
    for (const [path, mark] of [
      ["/domains/chemistry.molecular/visualizer/h2-sto3g", ".recharts-line-curve"],
      ["/domains/hep.lattice/visualizer/schwinger-1plus1d", ".recharts-line-curve"],
      ["/domains/nuclear.structure/visualizer/ovbb-1plus1d", ".recharts-rectangle"],
      ["/domains/amo.rydberg/visualizer/blockade-ground", ".recharts-symbols"],
    ]) {
      await page.goto(path);
      const drawn = page.locator(mark).first();
      const paint = mark.includes("line-curve") ? "stroke" : "fill";
      await expect(drawn, path).toHaveCSS(paint, /^(oklch|rgb|color)\(/);
    }
  });

  test("the independent set, the lattice and the chain are drawn from the problem", async ({
    page,
  }) => {
    await page.goto("/domains/condmat.lattice/runs/hubbard-4x4");
    const lattice = page.getByRole("img", { name: "4 by 4 lattice" });
    await expect(lattice).toBeVisible();
    await expect(lattice.locator("circle")).toHaveCount(16);
    await expect(lattice.locator("line")).toHaveCount(24);
    await page.goto("/domains/condmat.lattice/runs/heisenberg-1d");
    await expect(page.getByRole("img", { name: "Chain of 20" }).locator("circle")).toHaveCount(20);
    await page.goto("/domains/statmech.sampling/runs/qae-toy");
    await expect(page.getByRole("img", { name: "Estimate and target value" })).toBeVisible();
  });
});

/** Width over height of what is drawn on a plain background, 0 when nothing is. */
async function drawnBox(page: Page, png: Buffer): Promise<number> {
  return page.evaluate(async (b64) => {
    const image = new Image();
    image.src = `data:image/png;base64,${b64}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [image.width, image.height];
    const context = canvas.getContext("2d")!;
    context.drawImage(image, 0, 0);
    const { data } = context.getImageData(0, 0, image.width, image.height);
    const at = (x: number, y: number) => 4 * (y * image.width + x);
    const background = at(12, 12);
    const xs: number[] = [];
    const ys: number[] = [];
    for (let y = 12; y < image.height - 12; y++) {
      for (let x = 12; x < image.width - 12; x++) {
        const differs = [0, 1, 2].some(
          (c) => Math.abs(data[at(x, y) + c] - data[background + c]) > 40,
        );
        if (differs) {
          xs.push(x);
          ys.push(y);
        }
      }
    }
    if (xs.length === 0) return 0;
    const size = (v: number[]) =>
      v.reduce((a, b) => Math.max(a, b)) - v.reduce((a, b) => Math.min(a, b)) + 1;
    return size(xs) / size(ys);
  }, png.toString("base64"));
}

test.describe("the molecule (3Dmol)", () => {
  test.use({ baseURL: DOMAINS_URL });

  test("is loaded in the browser only, and drawn or explained", async ({ page, request }) => {
    const path = "/domains/chemistry.molecular/runs/h2-sto3g";
    const html = await (await request.get(path)).text();
    expect(html).not.toMatch(/3dmol/i);

    const errors = watch(page);
    const scripts: string[] = [];
    page.on("request", (r) => {
      if (r.resourceType() === "script") scripts.push(r.url());
    });
    await page.goto(path);
    const molecule = page.getByTestId("molecule");
    await expect(molecule).toContainText("2 atoms");
    await expect(molecule.locator("tbody tr")).toHaveCount(2);
    await expect(molecule.locator("tbody tr").nth(1)).toHaveText(/H\s*0\s*0\s*0\.74/);

    const webgl = await page.evaluate(() => {
      const c = document.createElement("canvas");
      return Boolean(c.getContext("webgl2") || c.getContext("webgl"));
    });
    if (webgl) {
      const view = molecule.getByTestId("molecule-3d");
      await expect(view.locator("canvas")).toBeVisible();
      // Both atoms are seen, side by side: H2 lies along the line of sight as given.
      await expect.poll(async () => drawnBox(page, await view.screenshot())).toBeGreaterThan(1.3);
      expect(
        scripts.some((u) => /3dmol/i.test(u)),
        "its own lazy chunk",
      ).toBe(true);
    } else {
      await expect(molecule.getByTestId("molecule-no-3d")).toContainText("needs WebGL");
    }
    expect(errors).toEqual([]);
  });

  test("a problem without a geometry says so", async ({ page }) => {
    await page.goto("/domains/chemistry.molecular/runs/femoco-toy");
    const molecule = page.getByTestId("molecule");
    await expect(molecule).toContainText("This problem has no geometry to draw.");
    await expect(molecule.locator("canvas")).toHaveCount(0);
  });
});

test.describe("cosmology's domain pages", () => {
  test.use({ baseURL: DEFAULT_URL });

  test("a run's Result shows its values, spectrum, audit and comparisons", async ({ page }) => {
    const errors = watch(page);
    await page.goto("/domains/cosmology.ucglef1/runs");
    await page.getByRole("link", { name: /kawai-kim-natural/ }).click();
    const result = page.getByTestId("cosmology-result");
    // Engine output (Decision 23): the refused η_B with its reason, and F_GB as computed.
    const { eta_B, F_GB } = fixture<{ eta_B: { refusal: string }; F_GB: number }>(
      "runs/kawai-kim-natural.json",
    );
    const headline = result.getByTestId("cosmology-headline");
    await expect(headline).toContainText(`η_B not published — ${eta_B.refusal}`);
    await expect(headline).toContainText(sci3(F_GB));
    await expect(result).not.toContainText("6.10×10⁻¹⁰");
    await expect(result.getByTestId("cosmology-audit").locator("li")).toHaveCount(15);
    await expect(result.getByTestId("cosmology-comparisons")).toContainText(
      "The engine compared nothing",
    );
    // The run's spectrum and three published detector curves (P4-05); the engine's own on demand.
    const curves = result.locator(".recharts-line-curve");
    await expect(curves).toHaveCount(4);
    await expect(result.getByTestId("sgwb-note")).toContainText("Omega_gw is h²Ω_gw today");
    await expect(result.getByTestId("cosmology-detectors").locator("tbody tr")).toHaveCount(6);
    await result.getByRole("button", { name: "Taiji, 4 yr, ratio 10" }).click();
    await expect(curves).toHaveCount(5);
    await expect(
      page.getByTestId("run-detail-header").getByTestId("synthetic-fixture-badge"),
    ).toHaveCount(0);
    expect(await page.locator("body").innerText()).not.toMatch(PLACEHOLDER);
    expect(errors).toEqual([]);

    await page.getByTestId("open-visualizer").click();
    await expect(page).toHaveURL(/\/visualizer\/kawai-kim-natural/);
    await expect(page.getByText(/F1 · Scalar–GB–CS/)).toBeVisible();
  });

  test("a spectrum far below any detector is shown as it was computed", async ({ page }) => {
    // The benchmark's own spectrum, as weak as a reheating at 10 GeV leaves it.
    const run = fixture<{ spectra: { sgwb: { f_Hz: number[]; Omega_gw: number[] } } }>(
      "runs/kawai-kim-natural.json",
    );
    const { sgwb } = run.spectra;
    sgwb.Omega_gw = sgwb.Omega_gw.map((_, i) => 1.5e-16 * 10 ** (-0.15 * i));
    await page.route("**/fixtures/runs/kawai-kim-natural.json", (route) =>
      route.fulfill({ json: run }),
    );
    await page.goto("/domains/cosmology.ucglef1/runs");
    await page.getByRole("link", { name: /kawai-kim-natural/ }).click();
    const result = page.getByTestId("cosmology-result");
    const curves = result.locator(".recharts-line-curve");
    await expect(curves).toHaveCount(4);
    // The run's own curve only, so that every place on the axis is one of its frequencies.
    for (const detector of ["LISA", "ET", "SKA"])
      await result.getByRole("button", { name: detector, exact: true }).click();
    await expect(curves).toHaveCount(1);
    const box = (await result.locator(".recharts-cartesian-grid").boundingBox())!;
    // Along the curve's right half, where every value is below 1e-25.
    const seen = new Set<string>();
    for (const at of [0.6, 0.7, 0.8, 0.9]) {
      await page.mouse.move(box.x + at * box.width, box.y + box.height / 2);
      const tooltip = result.locator(".recharts-tooltip-wrapper");
      await expect(tooltip).toContainText("kawai-kim-natural");
      const text = await tooltip.innerText();
      const f = /f = (\S+) Hz/.exec(text)![1];
      const i = sgwb.f_Hz.findIndex((x) => x.toExponential(2) === f);
      expect(text).toContain(sgwb.Omega_gw[i].toExponential(2));
      expect(sgwb.Omega_gw[i]).toBeLessThan(1e-25);
      seen.add(sgwb.Omega_gw[i].toExponential(2));
    }
    expect(seen.size).toBe(4);
  });

  test("the offline assistant says of a run what its page says", async ({ page }) => {
    await page.goto("/domains/cosmology.ucglef1/runs/kawai-kim-natural");
    const heading = await page.getByTestId("cosmology-audit").locator("h3").innerText();
    const [, passed, total] = /(\d+) of (\d+) checks passed/.exec(heading)!;
    await page.getByRole("button", { name: "Open assistant" }).click();
    const box = page.getByRole("textbox").last();
    await box.fill("Summarize the audit");
    await box.press("Enter");
    const chat = page.getByRole("dialog").last();
    await expect(chat).toContainText(`${passed} of ${total} audit checks pass`);
    await expect(chat).toContainText("blocking failure");
    await expect(chat).toContainText("This answer is scripted");
    await expect(chat).not.toContainText("6.10×10⁻¹⁰");
  });

  test("the visualizer tab offers the completed runs, each with a timeline", async ({ page }) => {
    await page.goto("/domains/cosmology.ucglef1/visualizer");
    const offered = page.locator("main li");
    await expect(offered).toHaveCount(3);
    await expect(offered.filter({ hasText: "failing-run" })).toHaveCount(0);
    for (const id of ["kawai-kim-natural", "starobinsky-standard", "gb-off-control"]) {
      await expect(offered.filter({ hasText: id })).toHaveCount(1);
    }
  });

  test("a failed run says so and shows no result", async ({ page }) => {
    await page.goto("/domains/cosmology.ucglef1/runs/failing-run");
    await expect(page.getByTestId("run-failure")).toBeVisible();
    await expect(page.getByTestId("cosmology-result")).toHaveCount(0);
  });
});
