import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";

const h = vi.hoisted(() => ({
  models: [] as Array<[string, string]>,
  destroyed: 0,
  fail: false,
  webgl: true as boolean | null,
}));
vi.mock("3dmol/build/3Dmol.es6-min.js", () => ({
  createViewer: () => {
    if (h.fail) throw new Error("no context");
    return {
      addModel: (data: string, format: string) => h.models.push([data, format]),
      setStyle: () => undefined,
      rotate: () => undefined,
      zoomTo: () => undefined,
      render: () => undefined,
      destroy: () => (h.destroyed += 1),
    };
  },
}));
vi.mock("@/lib/webgl", () => ({ useWebGLAvailable: () => h.webgl }));

import { Molecule3D } from "@/components/results/chemistry/Molecule3D";
import { readGeometry, toXyz } from "@/lib/results/geometry";

afterEach(() => {
  cleanup();
  Object.assign(h, { models: [], destroyed: 0, fail: false, webgl: true });
});

const atoms = (text: string) => {
  const g = readGeometry(text);
  return "atoms" in g ? g.atoms : g.reason;
};

describe("reading a geometry (the engine reads the same text itself)", () => {
  it.each([
    ["H 0 0 0; H 0 0 0.74", "2\n\nH 0 0 0\nH 0 0 0.74"],
    ["Li 0 0 0\nH, 0, 0, 1.595 # a comment", "2\n\nLi 0 0 0\nH 0 0 1.595"],
    ["fe 1. .5 -2e-1", "1\n\nFe 1 0.5 -0.2"],
    ["H1 0 0 0; H2 0 0 1", "2\n\nH 0 0 0\nH 0 0 1"],
  ])("%j", (text, xyz) => {
    const g = readGeometry(text);
    expect("atoms" in g && toXyz(g.atoms)).toBe(xyz);
  });

  it.each([
    [null, "no geometry"],
    ["  ;\n # nothing", "no geometry"],
    ["H; H 1 0.74", "Z-matrix"],
    ["Xx 0 0 0", "not an element"],
    ["H 0 0 __import__('os')", "not an element"],
    ["H 0 0 1e999", "not an element"],
    ["H 0 0 0 1 2 3", "not an element"],
    ["GHOST-H 0 0 0", "not an element"],
    ["/etc/passwd 0 0 0", "not an element"],
    [Array(501).fill("H 0 0 0").join(";"), "too many"],
  ])("%j is not drawn: %s", (text, why) => {
    const g = readGeometry(text);
    expect("reason" in g && g.reason).toContain(why);
  });

  it("the viewer never gets a character the user typed, only symbols and numbers", () => {
    for (const text of [
      'H 0 0 0; H 0 0 0.74 # Lattice="1 0 0 0 1 0 0 0 1"',
      "H 0 0 0\u2028; C1 1e2 +3 .5",
    ]) {
      const read = atoms(text);
      if (typeof read === "string") continue;
      expect(toXyz(read)).toMatch(/^\d+\n\n([A-Z][a-z]?( -?[\d.e+-]+){3}\n?)+$/);
    }
  });
});

describe("the molecule card", () => {
  it("draws the geometry and lists its coordinates", async () => {
    const { unmount } = render(<Molecule3D geometry="H 0 0 0; H 0 0 0.74" />);
    expect(await screen.findByTestId("molecule-3d")).toBeTruthy();
    await waitFor(() => expect(h.models).toEqual([["2\n\nH 0 0 0\nH 0 0 0.74", "xyz"]]));
    expect(screen.getAllByRole("row")).toHaveLength(2);
    unmount();
    expect(h.destroyed).toBe(1); // browsers allow a handful of WebGL contexts
  });

  it("without WebGL the coordinates are the view", async () => {
    h.webgl = false;
    render(<Molecule3D geometry="H 0 0 0; H 0 0 0.74" />);
    expect((await screen.findByTestId("molecule-no-3d")).textContent).toContain("needs WebGL");
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(h.models).toEqual([]);
  });

  it("a viewer that can't start says so", async () => {
    h.fail = true;
    render(<Molecule3D geometry="H 0 0 0" />);
    expect((await screen.findByTestId("molecule-no-3d")).textContent).toContain(
      "could not be started",
    );
  });

  it("the server renders the text and no viewer (ClientOnly)", () => {
    const html = renderToString(<Molecule3D geometry="H 0 0 0; H 0 0 0.74" />);
    expect(html).toContain("0.74");
    expect(html).not.toContain("molecule-3d");
  });

  it("3Dmol is only ever loaded by a dynamic import behind an SSR guard", () => {
    const source = readFileSync(resolve(__dirname, "../chemistry/Molecule3D.tsx"), "utf8");
    expect(source).not.toMatch(/^import (?!type).*3dmol/im);
    expect(source).toMatch(/if \(import\.meta\.env\.SSR \|\|[^]*import\("3dmol/);
  });
});
