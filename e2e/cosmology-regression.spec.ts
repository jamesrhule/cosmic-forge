/**
 * Cosmology regression (P0-06): the default production build renders the
 * cosmology workbench with real content, never an error page, and with the
 * fixture's numbers. Complements the pixel baselines in
 * cosmology-byte-identity.spec.ts with assertions that name what broke.
 */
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
    await expect(page.getByText("source").first()).toBeVisible();
    await expect(page.getByText(/integrand · running ∫/)).toBeVisible();
    await expect(page.getByText(/chiral GW → η_B/)).toBeVisible();
    await expect(page.getByText(/F1 · Scalar–GB–CS \(primary\)/)).toBeVisible();
    await expect(page.getByText("τ (e-folds)")).toBeVisible();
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
    await page.goto("/visualizer/kawai-kim-natural");
    await expect(page.getByText(/F1 · Scalar–GB–CS \(primary\)/)).toBeVisible();
    const webgl = await page.evaluate(() => {
      const c = document.createElement("canvas");
      return Boolean(c.getContext("webgl2") || c.getContext("webgl"));
    });
    if (!webgl) {
      await expect(page.getByText(/WebGL/).first()).toBeVisible();
      return;
    }
    // Amber for h₋, indigo for h₊, mixed by their share (visualizerColors.ts).
    type Mode = Record<"h_plus_re" | "h_plus_im" | "h_minus_re" | "h_minus_im", number>;
    const [frame] = fixture<{ frames: Array<{ modes: Mode[] }> }>(
      "visualizations/kawai-kim-natural.json",
    ).frames;
    const expected = frame.modes.map((m) => {
      const plus = Math.hypot(m.h_plus_re, m.h_plus_im);
      const minus = Math.hypot(m.h_minus_re, m.h_minus_im);
      const share = plus / (plus + minus);
      return [0xd9, 0x77, 0x06].map((a, i) => a + ([0x43, 0x38, 0xca][i] - a) * share);
    });
    const canvas = page.locator("canvas").first();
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
              if (data[i + 3] === 255 && c.every((v, k) => Math.abs(data[i + k] - v) <= 2)) {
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
