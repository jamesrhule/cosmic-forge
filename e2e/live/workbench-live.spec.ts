/**
 * P4-02 done-when: against a locally started compute API and worker (on a
 * throwaway Postgres), the workbench completes a cosmology run and a
 * chemistry run with zero fixture reads.
 *
 * - The build has VITE_API_URL set (scripts/e2e_live_serve.sh), so every
 *   service uses the generated SDK.
 * - Every `/fixtures/` request is aborted AND recorded; each test asserts
 *   none was attempted. Server-side (SSR) fixture reads are impossible in
 *   this build: `loadFixture` refuses them when VITE_API_URL is set.
 * - The results are real: the test reads the same run back from the API and
 *   checks it was computed by the worker (UCGLE-F1 pipeline output with its
 *   S1–S15 audit; PySCF FCI for H2, whose energy the page must show), never
 *   a fixture (R7).
 */
import { expect, test, type APIRequestContext, type Page, type Request } from "@playwright/test";
import { sci3 } from "../fixture-data";
import { LIVE_API_URL } from "./urls";

function guardFixtures(page: Page): { fixtureReads: string[]; apiCalls: string[] } {
  const fixtureReads: string[] = [];
  const apiCalls: string[] = [];
  void page.route("**/fixtures/**", (route) => {
    // The six-panel page's equations: reference text and no result, in every build
    // (src/lib/__tests__/dataSource.test.ts).
    if (route.request().url().endsWith("/fixtures/formulas/F1-F7.json")) return route.continue();
    fixtureReads.push(route.request().url());
    return route.abort();
  });
  page.on("request", (req: Request) => {
    if (req.url().startsWith(LIVE_API_URL)) apiCalls.push(`${req.method()} ${req.url()}`);
  });
  return { fixtureReads, apiCalls };
}

test.describe("workbench on the live API (P4-02)", () => {
  test("the API and worker are up on Postgres", async ({ request }) => {
    const ready = await request.get(`${LIVE_API_URL}/readyz`);
    expect(ready.status()).toBe(200);
    const body = (await ready.json()) as {
      status: string;
      checks: Record<string, { ok: boolean }>;
    };
    expect(body.status).toBe("ready");
    expect(body.checks.database.ok).toBe(true);
    expect(body.checks.queue.ok).toBe(true);
  });

  test("cosmology: Configurator run completes with zero fixture reads", async ({
    page,
    request,
  }) => {
    const { fixtureReads, apiCalls } = guardFixtures(page);
    await page.goto("/");
    // The benchmark catalog comes from GET /api/benchmarks.
    await expect(page.getByText(/benchmarks available/)).toBeVisible();

    // The server renders the narrow layout and hydration then mounts the three
    // panels; input before that is lost (gate-live-11).
    await expect(page.locator("[data-panel]")).toHaveCount(3);

    // Smallest real configuration the pipeline supports: V2 defaults at "fast".
    const fast = page.locator("#prec-fast");
    await page.locator("label[for=prec-fast]").click();
    await expect(fast).toHaveAttribute("aria-checked", "true");
    const submitted = page.waitForResponse(
      (r) =>
        r.url().startsWith(`${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs`) &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: /Run simulation/ }).click();
    const response = await submitted;
    expect(response.status(), "API enqueues and answers 202").toBe(202);
    const { runId } = (await response.json()) as { runId: string };

    const status = page.getByTestId("workbench-run-status");
    await expect(status).toContainText(runId);
    await expect(status).toHaveAttribute("data-status", "completed", { timeout: 240_000 });

    // The worker computed it: the stored run is the UCGLE-F1 pipeline's
    // output, with its audit and the requested precision.
    const stored = await request.get(
      `${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs/${runId}`,
    );
    expect(stored.status()).toBe(200);
    const run = (await stored.json()) as {
      status: string;
      synthetic?: boolean;
      payload: {
        result: {
          eta_B: unknown;
          run_result: {
            config: { potential: { kind: string; params: Record<string, number> } };
            audit: { checks: unknown[] };
            eta_B: { value: number | string | null; refusal?: string | null };
          } & { config: { precision: string } };
        };
      };
    };
    expect(run.status).toBe("completed");
    expect(run.synthetic ?? false).toBe(false);
    expect(run.payload.result.run_result.config.precision).toBe("fast");
    // The DEFAULT config ran: Decision 15's paper benchmark in Configurator units.
    const potential = run.payload.result.run_result.config.potential;
    expect(potential.kind).toBe("natural");
    expect(potential.params).toEqual({ f: 2.118624e19, Lambda4: 2.563334027300118e-9 });
    expect(run.payload.result.run_result.audit.checks.length).toBeGreaterThan(0);
    // The page shows the engine's η_B, never a fixture's: the published value,
    // or, while the engine refuses it (pipeline.eta_B_refusal; P1-04), the
    // refusal with its reason and no number.
    const eta = run.payload.result.run_result.eta_B;
    const shown = page.getByTestId("workbench-run-eta-b");
    if (eta.refusal) {
      expect(eta.value === null || eta.value === "NaN").toBe(true);
      await expect(shown).toHaveText(`η_B not published — ${eta.refusal}`);
    } else {
      expect(typeof eta.value).toBe("number");
      expect(Number.isFinite(eta.value)).toBe(true);
      await expect(shown).toContainText("η_B =");
    }

    expect(apiCalls.some((c) => c.startsWith("GET ") && c.includes("/stream"))).toBe(true);
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  // Critic BLOCKER 3 / c5: the cosmology visualizer views in an API build list
  // the tenant's real runs (or say there are none) and read no fixture: no
  // bundled demo catalogue, no "240 frames" metadata and no made-up frames. A
  // computed run's page draws its own timeline (P4-04; what it shows is checked in
  // visualizer-accuracy.spec.ts), and its Result what the engine computed.
  test("cosmology visualizers list real runs with zero fixture reads", async ({
    page,
    request,
  }) => {
    const { fixtureReads, apiCalls } = guardFixtures(page);
    const listed = await request.get(`${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs`);
    expect(listed.status()).toBe(200);
    const rows = (await listed.json()) as Array<{ id: string; status: string }>;
    const runIds = rows.map((r) => r.id);
    // The domain's visualizer tab offers completed runs only.
    const computed = rows.find((r) => r.status === "completed")?.id;

    await page.goto("/visualizer");
    await expect(page.getByTestId("visualizer-api-index")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Visualizer — your cosmology runs" }),
    ).toBeVisible();
    if (runIds.length === 0) {
      await expect(page.getByText("No cosmology runs yet")).toBeVisible();
    } else {
      const cards = page.getByTestId("visualizer-api-run");
      await expect(cards).toHaveCount(runIds.length);
      for (const id of runIds) await expect(cards.filter({ hasText: id })).toHaveCount(1);
    }
    const index = (await page.textContent("main")) ?? "";
    expect(index).not.toMatch(/240 frames|k-modes|baked GPU buffers/);
    for (const bundled of ["kawai-kim-natural", "starobinsky-standard", "gb-off-control"]) {
      expect(index).not.toContain(bundled);
    }
    expect(apiCalls.some((c) => c.endsWith("/api/qcompass/domains/cosmology.ucglef1/runs"))).toBe(
      true,
    );

    if (computed) {
      // Its six panels are its own: the page waits for the worker, then draws them.
      await page.getByTestId("visualizer-api-run").filter({ hasText: computed }).click();
      const header = page.getByTestId("cosmology-run-header");
      await expect(header).toContainText(computed, { timeout: 120_000 });
      await expect(page.getByText("N − N_end (e-folds)")).toBeVisible();

      // The domain's visualizer tab leads to the same page.
      await page.goto("/domains/cosmology.ucglef1/visualizer");
      await page
        .getByRole("link", { name: new RegExp(computed) })
        .first()
        .click();
      await expect(page).toHaveURL(new RegExp(`/visualizer/${computed}`));
      await expect(header).toContainText(computed);
      await expect(page.getByTestId("synthetic-fixture-label")).toHaveCount(0);
      await expect(page.getByTestId("synthetic-fixture-badge")).toHaveCount(0);
      await page.goto(`/domains/cosmology.ucglef1/runs/${computed}`);

      const stored = (await (
        await request.get(`${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs/${computed}`)
      ).json()) as { payload: { result: { run_result: Record<string, never> } } };
      const { eta_B, F_GB, F_GB_refusal, audit } = stored.payload.result.run_result as unknown as {
        eta_B: { refusal?: string | null };
        F_GB: number | string | null;
        F_GB_refusal?: string | null;
        audit: { checks: Array<{ id: string; name: string }> };
      };
      const result = page.getByTestId("cosmology-result");
      const headline = result.getByTestId("cosmology-headline");
      if (eta_B.refusal) {
        await expect(headline).toContainText(`η_B not published — ${eta_B.refusal}`);
      }
      if (F_GB_refusal) await expect(headline).toContainText(F_GB_refusal);
      else await expect(headline).toContainText(sci3(Number(F_GB)));
      await expect(headline).not.toContainText("NaN");
      await expect(result.getByTestId("cosmology-audit").locator("li")).toHaveCount(
        audit.checks.length,
      );
      for (const c of audit.checks) await expect(result).toContainText(c.name);
      await expect(result.getByTestId("run-problem")).toContainText("2.118624e+19");
    } else {
      await page.goto("/domains/cosmology.ucglef1/visualizer");
      await expect(page.getByText("Pick a run to visualize.")).toBeVisible();
    }
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  test("chemistry: H2 manifest run completes with zero fixture reads", async ({
    page,
    request,
  }) => {
    const { fixtureReads } = guardFixtures(page);
    await page.goto("/domains/chemistry.molecular/configurator");
    await expect(
      page.getByRole("heading", { level: 1, name: "Chemistry · Molecular" }),
    ).toBeVisible();

    // The form is the chemistry plugin's schema from GET …/schema.
    await page.locator("#root_molecule").fill("H2");
    await page.locator("#root_backend_preference").selectOption("classical");
    const submitted = page.waitForResponse(
      (r) =>
        r.url().startsWith(`${LIVE_API_URL}/api/qcompass/domains/chemistry.molecular/runs`) &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: /^Submit$/ }).click();
    const response = await submitted;
    expect(response.status()).toBe(202);
    const { runId } = (await response.json()) as { runId: string };

    await page.waitForURL(new RegExp(`/domains/chemistry\\.molecular/runs/${runId}$`));
    await expect(page.getByTestId("run-status")).toHaveAttribute("data-status", "completed", {
      timeout: 180_000,
    });
    await expect(page.getByRole("heading", { name: "Provenance", exact: true })).toBeVisible();

    const stored = await request.get(
      `${LIVE_API_URL}/api/qcompass/domains/chemistry.molecular/runs/${runId}`,
    );
    const run = (await stored.json()) as {
      status: string;
      provenance: { classical_reference_hash: string };
      energies: { classical_energy: number; classical_method: string; units: string };
      payload: { result: { classical_energy: number }; classical_reference_hash: string };
    };
    expect(run.status).toBe("completed");
    // The page shows the FCI energy the worker computed for H2 in STO-3G
    // (-1.1373 Ha at 0.74 Å), and doesn't call it unavailable (gate-live-4).
    const energy = run.payload.result.classical_energy;
    expect(energy).toBeCloseTo(-1.13728, 4);
    expect(run.energies).toMatchObject({
      classical_energy: energy,
      classical_method: "FCI",
      units: "Ha",
    });
    const card = page.getByTestId("chemistry-result");
    await expect(card.getByText(`${energy.toFixed(6)} Ha`, { exact: true })).toBeVisible();
    await expect(card.getByText("Classical (FCI)")).toBeVisible();
    await expect(card.getByText(/unavailable|No classical reference/)).toHaveCount(0);
    // The geometry the engine used (its default for H2), drawn by 3Dmol.
    const molecule = page.getByTestId("molecule");
    await expect(molecule.locator("tbody tr").nth(1)).toHaveText(/H\s*0\s*0\s*0\.74/);
    await expect(molecule.getByTestId("molecule-3d").locator("canvas")).toBeVisible();
    // The classical reference the worker computed is what the page shows.
    expect(run.provenance.classical_reference_hash).not.toBe("");
    await expect(page.getByText(run.provenance.classical_reference_hash)).toBeVisible();

    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  /** Submit `problem` through the API and wait until its run ends. */
  async function runToEnd(
    request: APIRequestContext,
    domain: string,
    problem: Record<string, unknown>,
  ): Promise<{ id: string; status: string }> {
    const base = `${LIVE_API_URL}/api/qcompass/domains/${domain}/runs`;
    const submitted = await request.post(base, { data: problem });
    expect(submitted.status()).toBe(202);
    const { runId } = (await submitted.json()) as { runId: string };
    let status = "queued";
    await expect
      .poll(
        async () => {
          const run = (await (await request.get(`${base}/${runId}`)).json()) as { status: string };
          status = run.status;
          return status;
        },
        { timeout: 120_000 },
      )
      .toMatch(/completed|failed/);
    return { id: runId, status };
  }

  // P4-03: the domains that had a "coming online" card, on real results.
  for (const { domain, testId, problem } of [
    {
      domain: "condmat.lattice",
      testId: "condmat-result",
      problem: { kind: "heisenberg", backend_preference: "classical", heisenberg: { L: 6 } },
    },
    {
      domain: "amo.rydberg",
      testId: "amo-result",
      problem: {
        kind: "mis_toy",
        backend_preference: "classical",
        mis_toy: {
          n_nodes: 5,
          edges: [
            [0, 1],
            [1, 2],
            [2, 3],
            [3, 4],
          ],
        },
      },
    },
    {
      domain: "statmech.sampling",
      testId: "statmech-result",
      problem: { kind: "qae", qae: { n_samples: 4096 } },
    },
    {
      domain: "nuclear.structure",
      testId: "nuclear-result",
      problem: {
        kind: "zero_nu_bb_toy",
        backend_preference: "classical",
        zero_nu_bb_toy: { L: 4 },
      },
    },
  ]) {
    test(`${domain}: a real run's Result shows what the engine stored`, async ({
      page,
      request,
    }) => {
      const { fixtureReads } = guardFixtures(page);
      const { id, status } = await runToEnd(request, domain, problem);
      expect(status).toBe("completed");
      const run = (await (
        await request.get(`${LIVE_API_URL}/api/qcompass/domains/${domain}/runs/${id}`)
      ).json()) as {
        energies?: { classical_energy?: number; classical_note?: string };
        quantities?: Array<{ label: string; value: number }>;
        particle_obs?: Record<string, { value?: number }>;
      };
      const numbers = [
        run.energies?.classical_energy,
        ...(run.quantities ?? []).map((q) => q.value),
        ...Object.values(run.particle_obs ?? {}).map((o) => o.value),
      ].filter((v): v is number => typeof v === "number");
      expect(numbers.length).toBeGreaterThan(0);

      await page.goto(`/domains/${domain}/runs/${id}`);
      const result = page.getByTestId(testId);
      await expect(result).toBeVisible();
      for (const v of numbers) await expect(result).toContainText(sci3(v));
      for (const q of run.quantities ?? []) await expect(result).toContainText(q.label);
      if (run.energies?.classical_note) {
        await expect(result).toContainText(run.energies.classical_note);
      }
      await expect(result.getByTestId("run-problem")).toContainText(
        `Problem kind: ${problem.kind}`,
      );
      await expect(page.locator("body")).not.toContainText(/coming[ -]online/i);
      // Side by side with the domain's other runs.
      await page.goto(`/domains/${domain}/research`);
      const row = page.locator(`tr[data-run="${id}"]`);
      await expect(row).toContainText(sci3(numbers[0]));
      expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
    });
  }

  // gate-live-2 (R18): the guard fires on a real run, on both pages.
  test("gravity: a learned-Hamiltonian run shows its warning", async ({ page, request }) => {
    const { fixtureReads } = guardFixtures(page);
    const warning = "Fitted to measured correlators; not a first-principles prediction.";
    const run = await runToEnd(request, "gravity.syk", {
      kind: "syk_sparse",
      syk_sparse: { N: 8, sparsity: 0.5 },
      is_learned_hamiltonian: true,
      provenance_warning: warning,
    });
    expect(run.status).toBe("completed");

    await page.goto(`/domains/gravity.syk/runs/${run.id}`);
    const result = page.getByTestId("gravity-result-with-warning");
    await expect(result).toBeVisible();
    await expect(result.getByText(warning).first()).toBeVisible();
    await expect(page.getByText("model_domain · SYK_sparse").first()).toBeVisible();

    await page.goto(`/domains/gravity.syk/visualizer/${run.id}`);
    await expect(page.getByText(warning).first()).toBeVisible();
    await expect(page.getByTestId("gravity-first-principles")).toHaveCount(0);
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  // g1-optional-fields: the plugins' optional fields have an input in the form.
  test("chemistry: a geometry and basis typed into the form are what is computed", async ({
    page,
  }) => {
    await page.goto("/domains/chemistry.molecular/configurator");
    await page.locator("#root_molecule").fill("H2");
    await page.locator("#root_geometry").fill("H 0 0 0; H 0 0 1.0");
    await page.locator("#root_basis").fill("6-31g");
    await page.locator("#root_reference").selectOption({ label: "FCI" });
    await page.getByRole("button", { name: /^Submit$/ }).click();
    await page.waitForURL(/\/domains\/chemistry\.molecular\/runs\/[^/]+$/);
    await expect(page.getByTestId("run-status")).toHaveAttribute("data-status", "completed", {
      timeout: 120_000,
    });
    // PySCF FCI/6-31G at 1.0 Å; the registry's H2 (STO-3G, 0.74 Å) gives -1.137284.
    await expect(page.getByTestId("chemistry-result")).toContainText("-1.126778 Ha");
  });

  test("gravity: a learned Hamiltonian can be submitted from the form", async ({ page }) => {
    const warning = "Fitted to measured correlators; entered in the form.";
    await page.goto("/domains/gravity.syk/configurator");
    await page.locator("#root_kind").selectOption({ label: "syk_sparse" });
    await page.locator("#root_is_learned_hamiltonian").check();
    await page.locator("#root_provenance_warning").fill(warning);
    await page.locator("#root_syk_sparse__anyof_select").selectOption({ index: 0 });
    await page.locator("#root_syk_sparse_N").fill("8");
    await page.getByRole("button", { name: /^Submit$/ }).click();
    await page.waitForURL(/\/domains\/gravity\.syk\/runs\/[^/]+$/);
    await expect(page.getByTestId("run-status")).toHaveAttribute("data-status", "completed", {
      timeout: 120_000,
    });
    await expect(page.getByTestId("gravity-result-with-warning")).toContainText(warning);
  });

  // R7: this kernel has no electric field; +34.7 is not the model's energy.
  test("hep: a number the kernel does not stand behind says so", async ({ page, request }) => {
    const { fixtureReads } = guardFixtures(page);
    const run = await runToEnd(request, "hep.lattice", {
      kind: "schwinger",
      schwinger: { L: 8, m: 0.1, g: 1.0, theta: 3.14159 },
    });
    expect(run.status).toBe("completed");
    await page.goto(`/domains/hep.lattice/runs/${run.id}`);
    await expect(page.getByText("Energy estimate", { exact: true })).toBeVisible();
    await expect(page.getByText(/leaves the electric-field energy out/)).toBeVisible();
    await expect(page.getByText("Ground-state energy", { exact: true })).toHaveCount(0);
    await expect(page.getByTestId("observable-chiral_condensate")).toContainText(
      "without the electric-field energy",
    );
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });

  // gate-live-6: a failed run says why, also when it is opened afterwards.
  test("hep: a failed run's page says why it failed", async ({ page, request }) => {
    const { fixtureReads } = guardFixtures(page);
    const run = await runToEnd(request, "hep.lattice", {
      kind: "schwinger",
      schwinger: { L: 12 },
      backend_preference: "classical",
    });
    expect(run.status).toBe("failed");
    await page.goto(`/domains/hep.lattice/runs/${run.id}`);
    await expect(page.getByTestId("run-failure")).toContainText(
      "Schwinger ED only supported up to L=10",
    );
    expect(fixtureReads, "no /fixtures/ request was attempted").toEqual([]);
  });
});
