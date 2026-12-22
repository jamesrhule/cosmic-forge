import { afterEach, describe, expect, it, vi } from "vitest";

// r16-claims-3 (with gate-live-14): in a built app /qa does not exist. It used
// to load two demo runs first, which an API build does not have, so it answered
// 500 before it could say 404.
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async () => {
    throw new Error("the QA page loaded data in a production build");
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));

import { isNotFound } from "@tanstack/react-router";
import { Route } from "@/routes/qa";

const options = Route.options as unknown as { beforeLoad?: () => unknown };

afterEach(() => vi.unstubAllEnvs());

describe("/qa", () => {
  it("is not found in a production build, before its loader runs", () => {
    vi.stubEnv("DEV", false);
    let thrown: unknown;
    try {
      options.beforeLoad?.();
    } catch (err) {
      thrown = err;
    }
    expect(isNotFound(thrown)).toBe(true);
  });

  it("is there in a dev build", () => {
    vi.stubEnv("DEV", true);
    expect(() => options.beforeLoad?.()).not.toThrow();
  });
});
