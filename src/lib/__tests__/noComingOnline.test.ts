import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { DomainId } from "@/lib/domains/types";
import { listDomains } from "@/lib/domains/registry";
import "@/lib/domains/register-all";

vi.mock("@/lib/fixtures", () => ({ loadFixture: async () => ({}) }));
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return { ...real, FEATURES: { ...real.FEATURES, qcompassMultiDomain: true } };
});

// P4-03: no placeholder card is left, in any spelling, and none comes back.
const SRC = resolve(__dirname, "../..");
const PLACEHOLDER = /coming[ -]?(online|soon)|depth pass|follow-up pass/i;

const sources = readdirSync(SRC, { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile() && /\.(tsx?|json|css)$/.test(f.name))
  .map((f) => join(f.parentPath, f.name))
  .filter((f) => !/__tests__|\.test\.|routeTree\.gen/.test(f));

describe("no coming-online placeholder (P4-03)", () => {
  it("in any source file", () => {
    expect(sources.length).toBeGreaterThan(200);
    const found = sources
      .filter((f) => PLACEHOLDER.test(f) || PLACEHOLDER.test(readFileSync(f, "utf8")))
      .map((f) => relative(SRC, f));
    expect(found).toEqual([]);
  });

  it("every registered domain has a Result component of its own", () => {
    const dispatcher = readFileSync(join(SRC, "components/results/DomainResult.tsx"), "utf8");
    // `RESULTS` is a Record over DomainId, so the compiler refuses a missing one.
    const entries = [...dispatcher.matchAll(/"([\w.]+)": (\w+Result),/g)];
    expect(entries).toHaveLength(8);
    const ids = entries.map(([, id]) => id as DomainId);
    expect(ids.sort()).toEqual(
      listDomains()
        .map((d) => d.id)
        .sort(),
    );
    expect(new Set(entries.map(([, , component]) => component)).size).toBe(8);
  });
});
