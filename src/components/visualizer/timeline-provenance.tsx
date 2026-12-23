import { FileSearch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Served } from "@/components/visualizer/served";
import type { VisualizationTimeline } from "@/types/visualizer";

/**
 * How a computed timeline came about: its axis, where its phases start, what the
 * engine refuses to publish, and every step between the engine's output and this
 * page (`transform_provenance`, P4-04). All of it is the store's own manifest.
 */
export function TimelineProvenance({ timelines }: { timelines: VisualizationTimeline[] }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          size="sm"
          variant="ghost"
          title="How these numbers were made"
          data-testid="timeline-provenance"
        >
          <FileSearch className="mr-1 h-3.5 w-3.5" />
          <span className="text-[11px]">Provenance</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[70vh] w-[30rem] max-w-[95vw] overflow-y-auto">
        <div className="space-y-4 text-xs">
          <p className="text-muted-foreground">
            Every number on this page was computed by the Python engine. The browser places it on an
            axis, colours it or rounds it for display, and nothing else.
          </p>
          {timelines.map((t) => (
            <RunProvenance key={t.runId} timeline={t} />
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}

function RunProvenance({ timeline }: { timeline: VisualizationTimeline }) {
  const engine = timeline.meta?.engine;
  if (!engine)
    return (
      <section>
        <h3 className="font-mono font-medium">{timeline.runId}</h3>
        <p>Synthetic: no engine computed these frames.</p>
      </section>
    );
  return (
    <section className="space-y-2" data-testid="timeline-provenance-run">
      <h3 className="font-mono font-medium">{timeline.runId}</h3>
      <p>
        Axis: {engine.axis.label}, in {engine.axis.unit}
        {engine.axis.zero ? `; 0 is ${engine.axis.zero}` : ""}.
      </p>
      <ul className="list-disc space-y-0.5 pl-4">
        {Object.entries(engine.phaseConditions).map(([phase, condition]) => (
          <li key={phase}>
            <span className="font-mono">{phase}</span> starts at {condition}
          </li>
        ))}
      </ul>
      <p data-testid="timeline-join">
        The axis joins two solutions at 0: M2&apos;s inflation and M1&apos;s expansion after it.{" "}
        <Served
          quantity="cosmology.join.H_end_M2"
          value={engine.join.H_end_M2}
          label="H at M2’s end:"
        />{" "}
        M_Pl,{" "}
        <Served
          quantity="cosmology.join.H_start_M1"
          value={engine.join.H_start_M1}
          label="at M1’s start:"
        />{" "}
        M_Pl.{" "}
        <Served
          quantity="cosmology.join.T_at_equality_GeV"
          value={engine.join.T_at_equality_GeV}
          label="T where ρ_r = ρ_φ in M1:"
        />{" "}
        GeV,{" "}
        <Served
          quantity="cosmology.join.T_reh_input_GeV"
          value={engine.join.T_reh_input_GeV}
          label="the configured T_reh:"
        />{" "}
        GeV.
        {engine.join.Gamma_phi_GeV != null && engine.join.Gamma_phi_input_GeV != null ? (
          <>
            {" "}
            <Served
              quantity="cosmology.join.Gamma_phi_GeV"
              value={engine.join.Gamma_phi_GeV}
              label="Decay rate in M1:"
            />{" "}
            GeV,{" "}
            <Served
              quantity="cosmology.join.Gamma_phi_input_GeV"
              value={engine.join.Gamma_phi_input_GeV}
              label="the configured Γ_φ:"
            />{" "}
            GeV.
          </>
        ) : null}
      </p>
      {Object.entries(engine.refusals).map(([what, why]) => (
        <p key={what}>
          Not published: <span className="font-mono">{what}</span>. {why}
        </p>
      ))}
      <ol className="space-y-1.5 border-t pt-2">
        {engine.transformProvenance.map((step) => (
          <li key={`${step.quantity}:${step.op}`}>
            <span className="font-mono">{step.quantity}</span> · {step.op}
            <br />
            <span className="font-mono text-[10px] text-muted-foreground">{step.by}</span>
            {step.detail ? <span className="block">{step.detail}</span> : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
