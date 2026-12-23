import { tmpdir } from "node:os";
import { join } from "node:path";

/**
 * The live stack's three servers (P4-02): scripts/live_stack.py,
 * scripts/e2e_live_serve.sh and e2e/live/mock-supabase.ts.
 */
const API_PORT = process.env.LIVE_API_PORT ?? "8791";
export const LIVE_API_URL = `http://127.0.0.1:${API_PORT}`;
export const LIVE_WEB_URL = `http://127.0.0.1:${process.env.LIVE_WEB_PORT ?? "4312"}`;
export const LIVE_SUPABASE_URL = `http://127.0.0.1:${process.env.LIVE_SUPABASE_PORT ?? "8792"}`;

/** scripts/live_stack.py writes its pid here; SIGHUP kills and restarts the API. */
export const LIVE_STACK_PIDFILE = join(tmpdir(), `qcompass-live-stack-${API_PORT}.pid`);
/** ... there while the soak's run waits for the spec, with `LIVE_SOAK_SECONDS` (e2e/soak) ... */
export const LIVE_SOAK_FILE = join(tmpdir(), `qcompass-live-stack-${API_PORT}.soak`);
/** ... and the path of its bucket directory (QCOMPASS_ARTIFACT_DIR) here. */
export const LIVE_BUCKETS_FILE = join(tmpdir(), `qcompass-live-stack-${API_PORT}.buckets`);
