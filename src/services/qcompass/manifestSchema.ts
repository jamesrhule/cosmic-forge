/**
 * QCompass — Manifest schema service.
 *
 * Returns the JSONSchema7 used by rjsf to render the configurator form
 * for a given domain: the domain plugin's schema from the compute API when
 * `VITE_API_URL` is set (P4-02), else `public/fixtures/<domain>/
 * manifest-schema.json`.
 *
 * @example
 *   const schema = await getManifestSchema("hep.lattice");
 */
import type { JSONSchema7 } from "json-schema";
import * as sdk from "@qcompass/frontend-sdk";
import { loadFixture } from "@/lib/fixtures";
import { api, usesApi } from "@/lib/sdk";
import { getDomain } from "@/lib/domains/registry";
import type { DomainId } from "@/lib/domains/types";

type Schema = JSONSchema7 & { [key: string]: unknown };

/**
 * An optional plain field as a plain field.
 *
 * The API writes one as `anyOf: [{type: "string"}, {type: "null"}]` with the
 * default `null`. rjsf draws that as a menu of two unnamed options and never
 * shows the input. Leaving the field empty sends nothing, which means `null`.
 * Objects and lists keep their menu: there, "none" is a choice of its own.
 */
function plainOptionalFields(schema: Schema): Schema {
  const inside = (map: unknown) =>
    Object.fromEntries(
      Object.entries((map ?? {}) as Record<string, Schema>).map(([k, v]) => [k, plain(v)]),
    );
  const out: Schema = { ...schema };
  if (schema.properties) out.properties = inside(schema.properties);
  if (schema.$defs)
    out.$defs = Object.fromEntries(
      Object.entries(schema.$defs as Record<string, Schema>).map(([k, v]) => [
        k,
        plainOptionalFields(v),
      ]),
    );
  return out;
}

const PLAIN = new Set<unknown>(["string", "integer", "number", "boolean"]);

function plain(property: Schema): Schema {
  const [value, ...others] = ((property.anyOf ?? []) as Schema[]).filter((s) => s.type !== "null");
  if (!property.anyOf || others.length > 0 || !PLAIN.has(value?.type)) return property;
  const { anyOf: _anyOf, default: preset, ...rest } = property;
  return { ...value, ...rest, ...(preset == null ? {} : { default: preset }) };
}

/** @endpoint GET /api/qcompass/domains/{domain}/schema */
export async function getManifestSchema(domain: DomainId): Promise<JSONSchema7> {
  if (usesApi()) {
    return plainOptionalFields((await api((c) => sdk.getDomainSchema(c, domain))) as Schema);
  }
  const plugin = getDomain(domain);
  const path = plugin?.manifestSchemaUrl ?? `${domain}/manifest-schema.json`;
  return loadFixture<JSONSchema7>(path);
}
