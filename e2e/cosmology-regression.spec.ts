/**
 * Cosmology regression (P0-06): the default production build renders the
 * cosmology workbench with real content, never an error page, and with the
 * fixture's numbers. Complements the pixel baselines in
 * cosmology-byte-identity.spec.ts with assertions that name what broke.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { fixture } from "./fixture-data";
import { ERROR_TEXT } from "./stable";

const benchmarks = fixture<{ benchmarks: unknown[] }>("benchmarks.json");

function collectErrors(page: import("@playwright/test").Page): Error[] {
  const errors: Error[] = [];
  page.on("pageerror", (err) => errors.push(err));
  return errors;
}

test.describe("cosmology regression", () => {
  test("/ renders the configurator from SSR without errors", async ({ page }) => {
    const errors = collectErrors(page);
    const response = await page.goto("/");
    expect(response?.status(), "SSR status").toBe(200);
    // SSR HTML already carries the configurator (P0-05: server fixture reads work).
    const html = (await response?.text()) ?? "";
    expect(html).toContain("F1 — primary mechanism");
    expect(html).not.toMatch(/fetch failed/);

    await expect(page.getByText("F1 — primary mechanism")).toBeVisible();
    await expect(page.locator(".katex").first()).toBeVisible();
    await expect(page.getByText("Active context")).toBeVisible();
    await expect(
      page.getByText(`${benchmarks.benchmarks.length} benchmarks available`),
    ).toBeVisible();
    await expect(page.getByText(ERROR_TEXT)).toHaveCount(0);
    expect(errors, "no uncaught exceptions").toEqual([]);
  });

  test("/visualizer lists the baked cosmology runs", async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto("/visualizer");
    await expect(page.getByRole("heading", { name: /Visualizer — pick a run/ })).toBeVisible();
    await expect(page.getByText("kawai-kim-natural").first()).toBeVisible();
    await expect(page.getByText(ERROR_TEXT)).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test("/visualizer/kawai-kim-natural renders all six panels", async ({ page }) => {
    const errors = collectErrors(page);
    const response = await page.goto("/visualizer/kawai-kim-natural");
    expect(response?.status()).toBe(200);
    // Panel landmarks from the six-panel workbench.
    await expect(page.getByTestId("visualizer-gb-window")).toContainText("inflation");
    await expect(page.getByTestId("phase-space-note")).toContainText("16 modes");
    // Today's spectrum at physical frequencies (P1-06), beside published detector curves (P4-05).
    const spectrum = page.getByTestId("visualizer-sgwb");
    await expect(spectrum).toContainText("today");
    await expect(page.getByTestId("sgwb-placeholder-note")).toHaveCount(0);
    await expect(page.getByTestId("sgwb-note")).toContainText("Omega_gw is h²Ω_gw today");
    await expect(page.getByTestId("sgwb-detector-note")).toContainText("LISA, ET, SKA");
    await expect(spectrum.locator("path.recharts-line-curve")).toHaveCount(4);
    await expect(page.getByText("integrand · ∫ up to k, share of the band")).toBeVisible();
    await expect(page.getByText(/chiral GW → η_B/)).toBeVisible();
    await expect(page.getByText(/F1 · Scalar–GB–CS \(primary\)/)).toBeVisible();
    // Engine output (P4-04): its own axis, its refusals, and nothing called synthetic.
    await expect(page.getByText("N − N_end (e-folds)")).toBeVisible();
    await expect(page.getByTestId("lepton-flow-refusal")).toContainText(
      "ΔN_L is not converged in the UV",
    );
    await expect(page.locator("body")).not.toContainText(/synthetic/i);
    // Transport bar at frame 0 of the baked timeline.
    await expect(page.getByText(/^000 \/ \d{3}$/)).toBeVisible();
    // No panel may fall back to its error state (P0-05 fixed the Phase space
    // crash on SSR-dehydrated timelines).
    await expect(page.getByText(ERROR_TEXT)).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  // A notification under the pointer is not dismissed, so while it lay on the
  // button the assistant could not be opened (found by the live suite).
  test("a notification leaves the assistant's button free", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("[data-panel]")).toHaveCount(3); // hydrated
    await page.getByRole("button", { name: /Load from benchmark/ }).click();
    await page.getByRole("button", { name: /Starobinsky R² \(standard couplings\)/ }).click();
    const toast = page.locator("[data-sonner-toast]").first();
    await expect(toast).toBeVisible();
    await toast.hover();
    await page.getByRole("button", { name: "Open assistant" }).click({ timeout: 5_000 });
    await expect(page.getByRole("dialog")).toBeVisible();
  });

  // The points were black: chirality, which the panel is about, was not shown.
  test("the phase-space points have the colour of their chirality", async ({ page }) => {
    await page.goto("/visualizer/kawai-kim-natural?frame=60");
    await expect(page.getByText(/F1 · Scalar–GB–CS \(primary\)/)).toBeVisible();
    await expect(page.getByText(/^060 \/ \d{3}$/)).toBeVisible();
    // Amber for h₋, indigo for h₊: the frame's own χ on the timeline's own scale
    // (visualizerColors.ts), as the engine's reader gives them.
    const store = JSON.parse(
      readFileSync(
        join(process.cwd(), "src/lib/visualizer/__tests__/fixtures/kawai-kim-natural.frames.json"),
        "utf8",
      ),
    ) as { chiralityScale: number; frames: Record<string, { modes: { chirality: number }[] }> };
    const expected = store.frames["60"].modes.map((m) => {
      const share = (Math.max(-1, Math.min(1, m.chirality / store.chiralityScale)) + 1) / 2;
      return [0xd9, 0x77, 0x06].map((a, i) => a + ([0x43, 0x38, 0xca][i] - a) * share);
    });
    // The 3D view, or without WebGL its 2D stand-in, whose points are 90 % opaque.
    const canvas = page.getByTestId("visualizer-phase-space").locator("canvas");
    await expect(canvas).toBeVisible();
    await expect
      .poll(() =>
        canvas.evaluate((el: HTMLCanvasElement, colours) => {
          const copy = document.createElement("canvas");
          [copy.width, copy.height] = [el.width, el.height];
          const context = copy.getContext("2d")!;
          context.drawImage(el, 0, 0);
          const { data } = context.getImageData(0, 0, el.width, el.height);
          const seen = colours.filter((c) => {
            for (let i = 0; i < data.length; i += 4) {
              if (data[i + 3] > 220 && c.every((v, k) => Math.abs(data[i + k] - v) <= 2)) {
                return true;
              }
            }
            return false;
          });
          return seen.length;
        }, expected),
      )
      .toBe(expected.length);
  });
});
