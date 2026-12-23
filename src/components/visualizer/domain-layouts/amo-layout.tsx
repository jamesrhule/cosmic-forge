import type { AmoFrame, VisualizationManifest } from "@/types/manifest";
import { AtomArray3D } from "@/components/visualizer/panels/amo/AtomArray3D";
import { BlockadeCorrelations } from "@/components/visualizer/panels/amo/BlockadeCorrelations";

export interface AmoDomainLayoutProps {
  manifest: VisualizationManifest;
  frame: AmoFrame | null;
  frames: AmoFrame[];
}

export function AmoDomainLayout({ manifest, frame }: AmoDomainLayoutProps) {
  return (
    <>
      <AtomArray3D frame={frame} lengths={manifest.metadata.labels?.positions} />
      <BlockadeCorrelations frame={frame} />
    </>
  );
}
