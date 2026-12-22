import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// Gate 1, g1-optional-fields: the API's schemas say `anyOf: [string, null]` for an
// optional field. The form drew that as a choice between "option 1" and "option 2"
// with no input, so nobody could enter a geometry or gravity's warning.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    DATA_SOURCE: "api",
    FEATURES: { ...real.FEATURES, liveBackend: true, persistRuns: false, qcompassAuth: false },
  };
});

vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`fixture read in API mode: ${path}`);
  },
}));

import type { DomainId } from "@/lib/domains/types";
import { QcompassManifestForm } from "../QcompassManifestForm";
// Every domain's real schema: backend/tests/test_manifest_schemas.py keeps it so.
import schemas from "./fixtures/manifest-schemas.json";

const DOMAINS = {
  "amo.rydberg": "amo",
  "chemistry.molecular": "chemistry",
  "condmat.lattice": "condmat",
  "gravity.syk": "gravity",
  "hep.lattice": "hep",
  "nuclear.structure": "nuclear",
  "statmech.sampling": "statmech",
} as const;

beforeEach(() => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input);
    const domain = Object.keys(DOMAINS).find((d) => url.includes(`/domains/${d}/schema`));
    const body = schemas[DOMAINS[domain as keyof typeof DOMAINS]];
    return new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function openForm(domain: string) {
  const sent: Array<Record<string, unknown>> = [];
  const { container } = render(
    <QcompassManifestForm domain={domain as DomainId} onSubmit={(data) => sent.push(data)} />,
  );
  await screen.findByRole("button", { name: "Submit" });
  const field = (id: string) => container.querySelector<HTMLInputElement>(`#root_${id}`);
  const fill = (id: string, value: string) => {
    const input = field(id);
    if (!input) throw new Error(`no input for ${id}`);
    fireEvent.change(input, { target: { value } });
  };
  const submit = async () => {
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    return JSON.parse(JSON.stringify(sent[0])) as Record<string, unknown>;
  };
  return { container, field, fill, submit };
}

describe("the configurator form on the API's own schemas", () => {
  it("takes a molecule of the user's own: geometry, basis and reference", async () => {
    const form = await openForm("chemistry.molecular");
    form.fill("molecule", "HeH");
    form.fill("geometry", "He 0 0 0; H 0 0 0.77");
    form.fill("basis", "6-31g");
    const reference = form.field("reference") as unknown as HTMLSelectElement;
    const labels = Array.from(reference.options, (o) => o.text);
    expect(labels).toEqual(expect.arrayContaining(["FCI", "DMRG", "CCSD(T)"]));
    fireEvent.change(reference, { target: { value: String(labels.indexOf("FCI") - 1) } });
    expect(await form.submit()).toMatchObject({
      molecule: "HeH",
      geometry: "He 0 0 0; H 0 0 0.77",
      basis: "6-31g",
      reference: "FCI",
    });
  });

  it("sends nothing for a field that is left empty or cleared again", async () => {
    const form = await openForm("chemistry.molecular");
    form.fill("molecule", "H2");
    form.fill("basis", "sto-3g");
    form.fill("basis", "");
    const sent = await form.submit();
    for (const key of ["basis", "geometry", "reference", "fcidump_path", "active_space"]) {
      expect(sent[key] ?? null, key).toBeNull();
    }
  });

  it("takes the warning a learned gravity Hamiltonian must carry (R18)", async () => {
    const form = await openForm("gravity.syk");
    form.fill("provenance_warning", "Fitted, not first-principles.");
    expect(form.field("provenance_warning")?.value).toBe("Fitted, not first-principles.");
  });

  it.each(Object.keys(DOMAINS))(
    "%s: no plain value hides behind an option menu",
    async (domain) => {
      const { container } = await openForm(domain);
      const properties = schemas[DOMAINS[domain as keyof typeof DOMAINS]].properties;
      for (const [name, property] of Object.entries(properties as Record<string, object>)) {
        const kinds = "anyOf" in property ? (property.anyOf as Array<{ type?: string }>) : [];
        if (!kinds.some((k) => k.type === "string" || k.type === "integer" || k.type === "number"))
          continue;
        expect(container.querySelector(`#root_${name}__anyof_select`), name).toBeNull();
        expect(container.querySelector(`#root_${name}`), name).not.toBeNull();
      }
    },
  );
});
