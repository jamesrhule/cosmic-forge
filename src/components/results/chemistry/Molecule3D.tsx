/**
 * QCompass — the molecule a chemistry run was given, in 3D (3Dmol.js).
 *
 * 3Dmol needs `window`, so it is loaded in the browser only: inside
 * `ClientOnly`, by a dynamic import that the server build drops. It gets
 * element symbols and numbers read by `readGeometry`, never the user's text.
 * Without WebGL, or when the viewer can't load, the coordinates below it are
 * the whole view. No orbital or density is drawn: the engine returns none.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import type { GLViewer } from "3dmol";
import { ClientOnly } from "@/components/client-only";
import { Card } from "@/components/ui/card";
import { readGeometry, toXyz, type Atom } from "@/lib/results/geometry";
import { useWebGLAvailable } from "@/lib/webgl";

export function Molecule3D({ geometry }: { geometry: string | null }) {
  const read = useMemo(() => readGeometry(geometry), [geometry]);
  return (
    <Card className="space-y-3 p-4" data-testid="molecule">
      <header>
        <h3 className="font-medium">Molecule</h3>
        <p className="text-xs text-muted-foreground">
          {"atoms" in read
            ? "The geometry the run was given, in ångström. Bonds are drawn from the distances, for orientation only."
            : read.reason}
        </p>
      </header>
      {"atoms" in read && (
        <>
          <ClientOnly fallback={<div className="h-64" />}>
            <MoleculeCanvas xyz={toXyz(read.atoms)} />
          </ClientOnly>
          <Coordinates atoms={read.atoms} />
        </>
      )}
    </Card>
  );
}

function MoleculeCanvas({ xyz }: { xyz: string }) {
  const webgl = useWebGLAvailable();
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const element = host.current;
    if (import.meta.env.SSR || !webgl || !element) return;
    let viewer: GLViewer | null = null;
    let gone = false;
    import("3dmol/build/3Dmol.es6-min.js").then(
      ({ createViewer }) => {
        if (gone) return;
        try {
          // The zoom's floor is 5 Å by default, in which a diatomic is a dot.
          viewer = createViewer(element, { backgroundAlpha: 0, minimumZoomToDistance: 1.2 });
          viewer.addModel(xyz, "xyz");
          viewer.setStyle({}, { stick: { radius: 0.12 }, sphere: { scale: 0.3 } });
          // A diatomic is usually given along z, the line of sight: seen from the
          // side, or it looks like one atom.
          viewer.rotate(90, "y");
          viewer.rotate(10, "x");
          viewer.zoomTo();
          viewer.render();
        } catch {
          setFailed(true);
        }
      },
      () => !gone && setFailed(true),
    );
    return () => {
      gone = true;
      viewer?.destroy();
    };
  }, [webgl, xyz]);

  if (webgl === false || failed) {
    return (
      <p className="rounded-md border border-dashed p-3 text-xs" data-testid="molecule-no-3d">
        {failed
          ? "The 3D view could not be started. The coordinates are below."
          : "The 3D view needs WebGL, which this browser has disabled or doesn't support. The coordinates are below."}
      </p>
    );
  }
  return (
    <div
      ref={host}
      role="img"
      aria-label="Molecule in 3D"
      data-testid="molecule-3d"
      className="relative h-64 w-full overflow-hidden rounded-md border bg-muted/30"
    />
  );
}

function Coordinates({ atoms }: { atoms: Atom[] }) {
  return (
    <details open={atoms.length <= 12} className="text-xs">
      <summary className="cursor-pointer text-muted-foreground">
        {atoms.length} atom{atoms.length === 1 ? "" : "s"}
      </summary>
      <table className="mt-1 font-mono">
        <tbody>
          {atoms.map((a, i) => (
            <tr key={i}>
              <th className="pr-4 text-left font-medium">{a.element}</th>
              {[a.x, a.y, a.z].map((c, k) => (
                <td key={k} className="pr-4 text-right tabular-nums">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
