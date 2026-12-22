import type { GravityFrame, VisualizationManifest } from "@/types/manifest";
import { ProvenanceWarningBanner } from "@/components/visualizer/panels/gravity/ProvenanceWarningBanner";
import { SpectrumLevels } from "@/components/visualizer/panels/gravity/SpectrumLevels";
import { SpectralFormFactor } from "@/components/visualizer/panels/gravity/SpectralFormFactor";
import { PanelShell } from "@/components/visualizer/panels/PanelShell";

export interface GravityDomainLayoutProps {
  manifest: VisualizationManifest;
  frame: GravityFrame | null;
  frames: GravityFrame[];
}

/** R18: the provenance guard wraps every gravity panel. */
export function GravityDomainLayout({ manifest, frame, frames }: GravityDomainLayoutProps) {
  return (
    <div className="space-y-3 md:col-span-2">
      <ProvenanceWarningBanner frames={frames}>
        <div className="grid gap-3 md:grid-cols-2">
          <SpectrumLevels frame={frame} />
          <PanelShell title="Spectral form factor g(t)" bodyClassName="overflow-auto p-3">
            <SpectralFormFactor
              frame={frame}
              times={manifest.metadata?.axis ? frames.map((f) => f.tau) : null}
            />
          </PanelShell>
        </div>
      </ProvenanceWarningBanner>
    </div>
  );
}
