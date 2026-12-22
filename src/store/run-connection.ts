/**
 * Runs whose event stream is down and being retried (gate-live-5).
 * `runEventStream` (`src/lib/sdk.ts`) writes it; the views that follow a run
 * read it to say "reconnecting" instead of guessing at the run's status.
 */
import { create } from "zustand";

const useRunConnections = create<{ reconnecting: ReadonlySet<string> }>(() => ({
  reconnecting: new Set(),
}));

export function setReconnecting(runId: string, on: boolean): void {
  const { reconnecting } = useRunConnections.getState();
  if (reconnecting.has(runId) === on) return;
  const next = new Set(reconnecting);
  if (on) next.add(runId);
  else next.delete(runId);
  useRunConnections.setState({ reconnecting: next });
}

export function useReconnecting(runId: string | undefined): boolean {
  return useRunConnections((s) => runId !== undefined && s.reconnecting.has(runId));
}
