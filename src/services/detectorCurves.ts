/**
 * Published detector sensitivity curves (P4-05): the power-law-integrated
 * sensitivities of arXiv:2002.04615, from the author's Zenodo record. The API serves
 * them; a build without it reads the same files from `/fixtures/`.
 *
 * They are h²Ω over physical frequencies, so they belong beside a spectrum only when
 * its own frequencies are physical.
 */
import * as sdk from "@qcompass/frontend-sdk";
import { loadFixture, loadFixtureBytes } from "@/lib/fixtures";
import { api, usesApi } from "@/lib/sdk";
import { ServiceError } from "@/types/domain";

export type DetectorIndex = Awaited<ReturnType<typeof sdk.listDetectorCurves>>;

export interface DetectorCurve {
  detector: string;
  f_Hz: number[];
  h2_Omega: number[];
}

/** @endpoint GET /api/detector_sensitivity */
export async function getDetectorIndex(): Promise<DetectorIndex> {
  if (usesApi()) return api((c) => sdk.listDetectorCurves(c));
  return loadFixture<DetectorIndex>("detector_sensitivity/index.json");
}

/** The two columns of a curve; its `#` lines are credit and licence. */
export function parseCurve(detector: string, csv: string): DetectorCurve {
  const [header, ...rows] = csv.split("\n").filter((line) => line && !line.startsWith("#"));
  const cells = rows.map((row) => row.split(",").map(Number));
  if (
    header !== "f_Hz,h2_Omega" ||
    cells.length < 2 ||
    cells.some((c) => c.length !== 2 || !c.every((v) => Number.isFinite(v) && v > 0))
  )
    throw new ServiceError("INVALID_INPUT", `The sensitivity curve of ${detector} can't be read.`);
  return { detector, f_Hz: cells.map((c) => c[0]), h2_Omega: cells.map((c) => c[1]) };
}

/** @endpoint GET /api/detector_sensitivity/{detector}.csv */
export async function getDetectorCurve(detector: string): Promise<DetectorCurve> {
  const csv = usesApi()
    ? await api((c) => sdk.getDetectorCurve(c, detector))
    : new TextDecoder().decode(await loadFixtureBytes(`detector_sensitivity/${detector}.csv`));
  return parseCurve(detector, csv);
}
