/**
 * Neutral-atom array (AMO).
 *
 * Merged panel (P0-02): router-branch R3F array (Rydberg-excited atoms
 * highlighted when the frame says so, shaded by ⟨n⟩ when it gives the
 * occupation of a superposition, neutral otherwise) plus the
 * agent-branch blockade-radius overlay, drawn as translucent spheres of
 * the reported radius, and its caption.
 */
import { useMemo } from "react";
import { Canvas } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import type { AmoFrame } from "../types";
import { WebGLGate } from "../WebGLGate";
import { PanelShell } from "../PanelShell";

export interface AtomArray3DProps {
  frame: AmoFrame | null;
  /** What the positions are in, when the timeline says; the synthetic ones are in μm. */
  lengths?: string;
}

/** Blue (ground state) to orange (Rydberg state). */
function occupationColour(n: number): string {
  const at = Math.min(1, Math.max(0, n));
  const mix = [
    [0x60, 0xf9],
    [0xa5, 0x73],
    [0xfa, 0x16],
  ].map(([ground, rydberg]) => Math.round(ground * (1 - at) + rydberg * at));
  return `rgb(${mix.join(",")})`;
}

export function AtomArray3D({ frame, lengths = "μm" }: AtomArray3DProps) {
  const positions = useMemo(() => frame?.atom_positions ?? [], [frame]);
  const radius = useMemo(
    () => new Map((frame?.blockade_radii ?? []).map((b) => [b.atom, b.r_blockade])),
    [frame],
  );
  const centre = useMemo(() => {
    if (positions.length === 0) return [0, 0, 0] as const;
    const mid = (k: "x" | "y" | "z") => {
      const v = positions.map((p) => p[k]);
      return (Math.min(...v) + Math.max(...v)) / 2;
    };
    return [mid("x"), mid("y"), mid("z")] as const;
  }, [positions]);
  // Far enough back to see the whole array, however long.
  const camera = useMemo<[number, number, number]>(() => {
    const across = (k: "x" | "y") => {
      const v = positions.map((p) => p[k]);
      return v.length > 0 ? Math.max(...v) - Math.min(...v) : 0;
    };
    const back = Math.max(1, Math.max(across("x"), across("y")) / 17);
    return [10 * back, 8 * back, 18 * back];
  }, [positions]);
  const excited = positions.filter((p) => p.rydberg === true).length;
  const known = positions.some((p) => p.rydberg !== null);
  const shaded = positions.some((p) => p.occupation !== null);

  return (
    <PanelShell
      title="Neutral-atom array"
      empty={positions.length === 0}
      bodyClassName=""
      caption={
        <>
          {positions.length} atoms ({lengths}) ·{" "}
          {radius.size > 0 ? "blockade radii overlaid" : "no blockade radii"}
          {known ? ` · ${excited} Rydberg-excited` : ""}
          {shaded ? " · colour: Rydberg occupation ⟨n⟩, 0 to 1" : ""}
        </>
      }
    >
      <WebGLGate title="Atom array (3D)">
        <Canvas
          camera={{ position: camera, fov: 45, far: 5000 }}
          dpr={[1, 1.5]}
          style={{ width: "100%", height: "100%" }}
        >
          <ambientLight intensity={0.55} />
          <directionalLight position={[10, 10, 10]} intensity={0.6} />
          {positions.map((p) => {
            const pos: [number, number, number] = [
              p.x - centre[0],
              p.y - centre[1],
              p.z - centre[2],
            ];
            const r = radius.get(p.index);
            return (
              <group key={p.index} position={pos}>
                <mesh>
                  <sphereGeometry args={[0.55, 18, 14]} />
                  <meshStandardMaterial
                    color={
                      p.occupation !== null
                        ? occupationColour(p.occupation)
                        : p.rydberg
                          ? "#f97316"
                          : "#60a5fa"
                    }
                    emissive={p.rydberg ? "#f97316" : "#000000"}
                    emissiveIntensity={p.rydberg ? 0.8 : 0}
                    roughness={0.4}
                  />
                </mesh>
                {r !== undefined && r > 0 ? (
                  <mesh>
                    <sphereGeometry args={[r, 24, 16]} />
                    <meshStandardMaterial
                      color="#60a5fa"
                      transparent
                      opacity={0.08}
                      depthWrite={false}
                    />
                  </mesh>
                ) : null}
              </group>
            );
          })}
          <OrbitControls />
        </Canvas>
      </WebGLGate>
    </PanelShell>
  );
}

export default AtomArray3D;
