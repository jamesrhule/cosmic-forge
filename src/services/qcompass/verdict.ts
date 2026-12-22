/**
 * QCompass — Phase-3 verdict report service.
 *
 * Verdict reports are admin-only (PLAN.md correction 9). They are served by
 * the compute API, which verifies the caller's Supabase session and `admin`
 * role. There is no static-file fallback: the old
 * `/fixtures/verdict/*` files are no longer part of the build.
 * The report shown is the newest one the verdict pipeline published; without
 * one the API answers 404 `NO_VERDICT_REPORT`.
 *
 * @example
 *   const v = await getVerdictReport();
 */
import * as sdk from "@qcompass/frontend-sdk";
import { api, usesApi } from "@/lib/sdk";
import type { DomainId } from "@/lib/domains/types";
import { ServiceError } from "@/types/domain";

export interface VerdictRow {
  domain: DomainId;
  status: "DELIVERED" | "PENDING" | "FAILED";
  evidence: string[];
  audit_archive_url?: string;
  notes?: string;
}

export interface VerdictReport {
  generated_at: string;
  reviewer: string;
  rows: VerdictRow[];
  /** R7: not written by the verdict pipeline. */
  synthetic?: boolean;
}

/** @endpoint GET /api/qcompass/verdict */
export async function getVerdictReport(): Promise<VerdictReport> {
  if (!usesApi()) {
    throw new ServiceError(
      "NOT_IMPLEMENTED",
      "The compute API isn't configured (VITE_API_URL); verdict reports are served only by the API.",
    );
  }
  return (await api((c) => sdk.getLatestVerdict(c))) as unknown as VerdictReport;
}
