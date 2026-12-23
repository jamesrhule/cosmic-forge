import { Suspense, forwardRef, useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { useVisualizerStore } from "@/store/visualizer";
import { useFrameLookup } from "@/hooks/useFrameAt";
import { usePrefersReducedMotion } from "@/hooks/usePrefersReducedMotion";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

interface PhaseSpaceR3FProps {
  timelineA: BakedVisualizationTimeline;
  timelineB?: BakedVisualizationTimeline | null;
}

/**
 * Lazy chunk: holds @react-three/fiber + three.js. Pulled in only when
 * the Phase-Space panel actually mounts and WebGL is available.
 */
const PhaseSpaceR3F = forwardRef<HTMLCanvasElement, PhaseSpaceR3FProps>(function PhaseSpaceR3F(
  { timelineA, timelineB },
  ref,
) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Surface the underlying <canvas> so the export menu can grab it.
  useEffect(() => {
    const el = containerRef.current?.querySelector<HTMLCanvasElement>("canvas") ?? null;
    if (typeof ref === "function") ref(el);
    else if (ref) (ref as React.MutableRefObject<HTMLCanvasElement | null>).current = el;
  }, [ref]);

  return (
    <div ref={containerRef} className="h-full w-full">
      <Canvas
        dpr={[1, 2]}
        // Drawn when a frame, an alignment or the timeline changes (`invalidate`), not 60
        // times a second: without a GPU that alone kept the page's thread busy.
        frameloop="demand"
        orthographic
        camera={{ zoom: 80, position: [0, 0, 8] }}
        gl={{ antialias: true, preserveDrawingBuffer: true }}
        onCreated={({ gl }) => {
          gl.setClearColor(new THREE.Color("#0b0b14"), 0);
        }}
      >
        <ambientLight intensity={0.6} />
        <Suspense fallback={null}>
          <ParticleField timeline={timelineA} partnerOffset={timelineB ? -0.45 : 0} />
          {timelineB ? <ParticleField timeline={timelineB} partnerOffset={0.45} faded /> : null}
        </Suspense>
        <Axes />
      </Canvas>
    </div>
  );
});

export default PhaseSpaceR3F;

interface ParticleFieldProps {
  timeline: BakedVisualizationTimeline;
  partnerOffset: number;
  /** Drawn over another run. */
  faded?: boolean;
}

function ParticleField({ timeline, partnerOffset, faded = false }: ParticleFieldProps) {
  const meshRef = useRef<THREE.InstancedMesh | null>(null);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const tmpColor = useMemo(() => new THREE.Color(), []);
  const { invalidate } = useThree();

  const frameRef = useRef(useVisualizerStore.getState().currentFrameIndex);
  useEffect(
    () =>
      useVisualizerStore.subscribe(
        (s) => s.currentFrameIndex,
        (i) => {
          frameRef.current = i;
          invalidate();
        },
      ),
    [invalidate],
  );

  const lookup = useFrameLookup(timeline);
  // Another alignment or a longer timeline shows something else without the transport moving.
  useEffect(() => invalidate(), [lookup, timeline, invalidate]);
  const reducedMotion = usePrefersReducedMotion();
  const lastFrameRef = useRef(-2);
  const drawnRef = useRef<BakedVisualizationTimeline | null>(null);

  useFrame(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    // -1: this run has no frame here, so none of its modes is shown.
    const frameIdx = lookup(frameRef.current) ?? -1;

    // Reduced motion: only re-skin instances when the master frame
    // index actually changes (driven by user scrub or transport step).
    // Skips the per-rAF buffer rewrite so playback is felt as discrete
    // jumps instead of continuous motion.
    if (reducedMotion && frameIdx === lastFrameRef.current && drawnRef.current === timeline) return;
    lastFrameRef.current = frameIdx;
    drawnRef.current = timeline;

    const positions = timeline.baked.positions[Math.max(0, frameIdx)];
    const colors = timeline.baked.colors[Math.max(0, frameIdx)];
    const count = frameIdx < 0 ? 0 : timeline.baked.modeCount[frameIdx];
    if (!positions || !colors) return;

    for (let i = 0; i < timeline.baked.maxModes; i++) {
      const off = i * 3;
      if (i >= count || !Number.isFinite(positions[off])) {
        dummy.position.set(0, 0, 0);
        dummy.scale.setScalar(0);
      } else {
        const x = positions[off];
        const y = positions[off + 1];
        const z = positions[off + 2];
        dummy.position.set(x * 0.4, y * 0.6 + partnerOffset, z * 0.6);
        dummy.scale.setScalar(0.04);
      }
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
      // The palette (visualizerColors.ts) is in sRGB.
      tmpColor.setRGB(
        colors[off] || 0.4,
        colors[off + 1] || 0.4,
        colors[off + 2] || 0.4,
        THREE.SRGBColorSpace,
      );
      mesh.setColorAt(i, tmpColor);
    }
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  });

  return (
    <instancedMesh
      ref={meshRef}
      args={[undefined, undefined, timeline.baked.maxModes]}
      frustumCulled={false}
    >
      <sphereGeometry args={[1, 12, 12]} />
      {/* Unlit, so a point has exactly its palette colour. `vertexColors` stays off:
          the sphere has no per-vertex colours, and with it every point was black. */}
      <meshBasicMaterial toneMapped={false} transparent={faded} opacity={faded ? 0.7 : 1} />
    </instancedMesh>
  );
}

function Axes() {
  return (
    <group>
      {/* As faint as the 2D stand-in's grid: the panel's text stands on it. */}
      <gridHelper
        args={[6, 12, "#78788c", "#78788c"]}
        rotation={[Math.PI / 2, 0, 0]}
        material-transparent
        material-opacity={0.18}
      />
    </group>
  );
}
