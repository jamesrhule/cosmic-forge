import { useState } from "react";
import { Download, MessageSquare, PlayCircle, RotateCcw, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { ArxivLink } from "@/components/arxiv-link";
import { Sci } from "@/components/sci";
import { configToYaml } from "@/lib/configYaml";
import { kawaiKimDefaults } from "@/lib/configDefaults";
import { etaBNotPublished, readEtaB, type EtaBReading } from "@/lib/etaB";
import { startRun } from "@/services/simulator";
import { streamRun as streamDomainRun } from "@/services/qcompass/runs";
import { usesApi } from "@/lib/sdk";
import { notifyServiceError } from "@/lib/serviceErrors";
import { track, trackError } from "@/lib/telemetry";
import { ServiceErrorPanel } from "@/components/service-error";
import type { ServiceData } from "@/hooks/use-service-data";
import { useReconnecting } from "@/store/run-connection";
import { useChat } from "@/store/ui";
import { useAuth } from "@/lib/auth";
import { FEATURES } from "@/config/features";
import type { BenchmarkIndex, RunConfig } from "@/types/domain";

export interface ActionsRailProps {
  config: RunConfig;
  benchmarks: ServiceData<BenchmarkIndex>;
  canRun: boolean;
  onLoadConfig: (next: RunConfig) => void;
}

/** A run started against the compute API, as its stream last reported it (P4-02). */
interface LiveRun {
  runId: string;
  status: "queued" | "running" | "completed" | "failed";
  progress: number;
  /**
   * This page can't follow the run any more, though it may still be going.
   * That is not `failed`, which only the API can say (gate-live-5).
   */
  lost?: boolean;
  /**
   * η_B as the Python engine reports it (display only): a published value,
   * or the engine's refusal and its reason (`@/lib/etaB`).
   */
  etaB?: EtaBReading;
  message?: string;
}

function etaBOf(payload: Record<string, unknown> | undefined): EtaBReading | undefined {
  const result = payload?.result as
    | { eta_B?: unknown; run_result?: { eta_B?: unknown } }
    | undefined;
  // The RunResult's eta_B object carries the refusal reason; the adapter's
  // bare summary number is the fallback when no RunResult is stored.
  const reading =
    readEtaB(result?.run_result?.eta_B) ??
    (result?.eta_B === undefined ? null : readEtaB({ value: result.eta_B }));
  return reading ?? undefined;
}

export function ActionsRail({ config, benchmarks, canRun, onLoadConfig }: ActionsRailProps) {
  const [submitting, setSubmitting] = useState(false);
  const [liveRun, setLiveRun] = useState<LiveRun | null>(null);
  const reconnecting = useReconnecting(liveRun?.runId);

  // Follow an API run until it ends: the worker's events arrive over SSE.
  // Until the first one, the run is as `last` has it: just submitted, or as it
  // was seen when the connection was lost.
  const followRun = async (last: LiveRun) => {
    const { runId } = last;
    let seen = last;
    const show = (run: LiveRun) => {
      seen = run;
      setLiveRun(run);
    };
    show({ ...last, lost: false, message: undefined });
    try {
      for await (const ev of streamDomainRun("cosmology.ucglef1", runId)) {
        if (ev.type === "running") {
          show({ runId, status: "running", progress: ev.progress });
        } else if (ev.type === "result") {
          show({
            runId,
            status: "completed",
            progress: 1,
            etaB: etaBOf(ev.payload.payload),
          });
          toast.success("Run completed", { description: runId });
        } else if (ev.type === "error") {
          show({ runId, status: "failed", progress: 0, message: ev.message });
          toast.error("Run failed", { description: ev.message });
        }
      }
    } catch (err) {
      const { description } = notifyServiceError(err, "run-stream", { extra: { runId } });
      show({ ...seen, lost: true, message: description });
    }
  };
  const [sheetOpen, setSheetOpen] = useState(false);
  const addContext = useChat((s) => s.addContext);
  const openChat = useChat((s) => s.setOpen);
  const { user } = useAuth();
  const isAnon = !user;
  const willShowDemoFallback = isAnon && !FEATURES.liveBackend;

  const onRun = async () => {
    setSubmitting(true);
    try {
      const { runId } = await startRun(config);
      track("run_started", {
        runId,
        potential: config.potential.kind,
        precision: config.precision,
      });
      if (willShowDemoFallback) {
        toast.message("Showing the demo run", {
          description:
            "Sign in to author your own runs — anonymous submissions replay the canonical Kawai-Kim fixture.",
        });
      } else {
        toast.success("Run queued", {
          description: `Streaming events for ${runId}…`,
        });
      }
      if (usesApi()) void followRun({ runId, status: "queued", progress: 0 });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      trackError("run_failed", {
        message,
        potential: config.potential.kind,
        precision: config.precision,
      });
      notifyServiceError(err, "submit-run");
    } finally {
      setSubmitting(false);
    }
  };

  const onExport = () => {
    const yaml = configToYaml(config);
    const blob = new Blob([yaml], { type: "text/yaml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ucgle-config-${Date.now()}.yaml`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast.success("Config exported");
  };

  const onRestoreV2 = () => {
    onLoadConfig(kawaiKimDefaults());
    toast.success("Restored V2 defaults");
  };

  const onAskAssistant = () => {
    addContext({
      kind: "config",
      label: `${config.potential.kind} · ξ=${config.couplings.xi.toExponential(2)}`,
      config,
    });
    openChat(true);
    toast.message("Config attached to chat");
  };

  return (
    <div className="sticky top-4 space-y-2">
      <Button
        type="button"
        size="lg"
        className="w-full justify-start gap-2"
        disabled={!canRun || submitting}
        onClick={onRun}
      >
        <PlayCircle className="h-4 w-4" />
        {submitting ? "Queueing…" : "Run simulation"}
      </Button>
      {liveRun && (
        <div
          data-testid="workbench-run-status"
          data-status={liveRun.lost ? "lost" : liveRun.status}
          className="rounded-md border bg-card px-2 py-1.5 text-[11px] leading-snug"
        >
          <div className="flex items-center justify-between gap-2">
            <code className="truncate font-mono">{liveRun.runId}</code>
            <span className="font-medium">
              {liveRun.lost
                ? "connection lost"
                : liveRun.status === "running"
                  ? `running ${Math.round(liveRun.progress * 100)}%`
                  : liveRun.status}
            </span>
          </div>
          {liveRun.etaB !== undefined && (
            <div className="mt-0.5 text-muted-foreground" data-testid="workbench-run-eta-b">
              {liveRun.etaB.kind === "published" ? (
                <>
                  η_B = <Sci value={liveRun.etaB.value} sig={3} />
                </>
              ) : (
                etaBNotPublished(liveRun.etaB.reason)
              )}
            </div>
          )}
          {reconnecting && (
            <div className="mt-0.5 text-muted-foreground" data-testid="workbench-run-reconnecting">
              Reconnecting to the run…
            </div>
          )}
          {liveRun.message && <div className="mt-0.5 text-destructive">{liveRun.message}</div>}
          {liveRun.lost && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-1 h-6 px-2 text-[11px]"
              onClick={() => void followRun(liveRun)}
            >
              Reconnect
            </Button>
          )}
        </div>
      )}
      {willShowDemoFallback && (
        <p className="px-1 text-[11px] leading-snug text-muted-foreground">
          Anonymous submissions replay the demo run.{" "}
          <a href="/login" className="font-medium text-primary hover:underline">
            Sign in
          </a>{" "}
          to author your own.
        </p>
      )}

      <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
        <SheetTrigger asChild>
          <Button type="button" variant="outline" className="w-full justify-start gap-2">
            <Sparkles className="h-4 w-4" />
            Load from benchmark
          </Button>
        </SheetTrigger>
        <SheetContent className="w-[480px] sm:max-w-[480px]">
          <SheetHeader>
            <SheetTitle>Benchmark catalog</SheetTitle>
            <SheetDescription>
              Click a benchmark to populate the form with its canonical configuration.
            </SheetDescription>
          </SheetHeader>
          {benchmarks.state === "loading" && (
            <p className="mt-4 text-xs text-muted-foreground">Loading benchmarks…</p>
          )}
          {benchmarks.state === "error" && (
            <div className="mt-4">
              <ServiceErrorPanel error={benchmarks.error} onRetry={benchmarks.retry} />
            </div>
          )}
          {benchmarks.state === "ready" && benchmarks.data.benchmarks.length === 0 && (
            <p className="mt-4 text-xs text-muted-foreground">This server offers no benchmarks.</p>
          )}
          {benchmarks.state === "ready" && (
            <ul className="mt-4 space-y-2 overflow-y-auto pr-1">
              {benchmarks.data.benchmarks.map((b) => (
                <li key={b.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onLoadConfig(b.config);
                      setSheetOpen(false);
                      toast.success(`Loaded ${b.label}`);
                    }}
                    className="w-full rounded-md border bg-card p-3 text-left text-sm transition hover:border-primary hover:bg-accent/50"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-medium">{b.label}</div>
                        <div className="mt-0.5 text-xs text-muted-foreground">{b.description}</div>
                      </div>
                      <ArxivLink id={b.arxivId} />
                    </div>
                    <div className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
                      {typeof b.expectedEta_B === "number" && (
                        <>
                          <span>
                            η_B reference: <Sci value={b.expectedEta_B} sig={2} />
                            {b.synthetic && " (synthetic)"}
                          </span>
                          <span>·</span>
                        </>
                      )}
                      <span className="font-mono">{b.config.potential.kind}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </SheetContent>
      </Sheet>

      <Button
        type="button"
        variant="outline"
        className="w-full justify-start gap-2"
        onClick={onExport}
      >
        <Download className="h-4 w-4" />
        Export config (YAML)
      </Button>

      <Button
        type="button"
        variant="outline"
        className="w-full justify-start gap-2"
        onClick={onAskAssistant}
      >
        <MessageSquare className="h-4 w-4" />
        Ask assistant
      </Button>

      <Separator />

      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="w-full justify-start gap-2 text-muted-foreground"
        onClick={onRestoreV2}
      >
        <RotateCcw className="h-3.5 w-3.5" />
        Restore V2 defaults
      </Button>
    </div>
  );
}
