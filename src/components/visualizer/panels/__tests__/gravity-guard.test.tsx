import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { GravityDomainLayout } from "@/components/visualizer/domain-layouts/gravity-layout";
import { normalizeDomainTimeline } from "@/lib/visualizer/domainFrames";
import type { GravityFrame } from "../types";

// R18 on the visualizer, from the wire: it fails closed like the result page.
const frames = (tags: Record<string, unknown>) => {
  const tl = normalizeDomainTimeline(
    {
      domain: "gravity",
      frames: [0, 1].map((tau) => ({
        tau,
        spectrum: [-1.5, 0.25, 1.75],
        spectral_form_factor: [1, 0.5],
        ...tags,
      })),
    },
    { run_id: "r", domain: "gravity" },
  );
  return tl.frames as GravityFrame[];
};
const show = (tags: Record<string, unknown>) => {
  const f = frames(tags);
  render(<GravityDomainLayout manifest={{} as never} frame={f[0]} frames={f} />);
};
const panels = () => screen.queryAllByRole("img").length;

afterEach(cleanup);

describe("gravity visualizer guard (R18)", () => {
  it.each([
    ["a flag that is missing", {}, "learned-Hamiltonian flag missing"],
    ["a flag that is not a boolean", { is_learned_hamiltonian: "no" }, "flag missing"],
    ["a learned run without a warning", { is_learned_hamiltonian: true }, "without a provenance"],
    [
      "a learned run with a blank warning",
      { is_learned_hamiltonian: true, provenance_warning: "  " },
      "without a provenance",
    ],
  ])("%s: the panels are withheld", (_what, tags, reason) => {
    show(tags);
    expect(screen.getByTestId("gravity-provenance-blocked").textContent).toContain(reason);
    expect(panels()).toBe(0);
  });

  it("a learned run with its warning shows both", () => {
    show({ is_learned_hamiltonian: true, provenance_warning: "Fitted, not derived." });
    expect(document.body.textContent).toContain("Fitted, not derived.");
    expect(screen.queryByTestId("gravity-first-principles")).toBeNull();
    expect(panels()).toBe(2);
  });

  it("a run that says it is not learned shows its spectrum and form factor", () => {
    show({ is_learned_hamiltonian: false, model_domain: "SYK_sparse" });
    expect(screen.getByTestId("gravity-first-principles").textContent).toContain("SYK_sparse");
    expect(document.body.textContent).toContain("3 levels · from -1.500 to 1.750");
    expect(
      screen.getByRole("img", { name: "Energy levels" }).querySelectorAll("line"),
    ).toHaveLength(3);
  });
});
