/**
 * QCompass — a chemistry problem's geometry text as atoms to draw.
 *
 * The text is a user's. It is read here into element symbols and finite
 * numbers, and only those go on to the molecule viewer; anything else (a
 * Z-matrix, a ghost atom, an expression) is reported as not drawn. The rules
 * are the Cartesian half of `qcompass_core.m13_classical_reference.molecule`,
 * which reads the same text for the engine.
 */

export interface Atom {
  element: string;
  x: number;
  y: number;
  z: number;
}

export type Geometry = { atoms: Atom[] } | { reason: string };

const MAX_ATOMS = 500; // as the engine accepts
const NUMBER = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
/** An element symbol, with PySCF's optional number after it ("H1"). */
const SYMBOL = /^([A-Za-z]{1,2})\d{0,3}$/;

const ELEMENTS = new Set(
  (
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se " +
    "Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy " +
    "Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf " +
    "Es Fm Md No Lr"
  ).split(" "),
);

function elementOf(token: string): string | null {
  const letters = SYMBOL.exec(token)?.[1];
  if (!letters) return null;
  const symbol = letters[0].toUpperCase() + letters.slice(1).toLowerCase();
  return ELEMENTS.has(symbol) ? symbol : null;
}

export function readGeometry(text: string | null): Geometry {
  const rows = (text ?? "")
    .split(/[;\n]/)
    .map((line) =>
      line
        .split("#")[0]
        .trim()
        .split(/[\s,]+/)
        .filter(Boolean),
    )
    .filter((row) => row.length > 0);
  if (rows.length === 0) return { reason: "This problem has no geometry to draw." };
  if (rows.length > MAX_ATOMS) return { reason: `${rows.length} atoms are too many to draw.` };
  if (rows[0].length < 4) return { reason: "This geometry is a Z-matrix, which is not drawn." };
  const atoms: Atom[] = [];
  for (const [symbol, ...coordinates] of rows) {
    const element = elementOf(symbol);
    const numbers = coordinates.map((c) => (NUMBER.test(c) ? Number(c) : NaN));
    if (!element || numbers.length !== 3 || !numbers.every(Number.isFinite)) {
      return { reason: "This geometry has an atom that is not an element at three coordinates." };
    }
    atoms.push({ element, x: numbers[0], y: numbers[1], z: numbers[2] });
  }
  return { atoms };
}

/** The atoms as an XYZ file, written from the numbers, never from the text. */
export function toXyz(atoms: Atom[]): string {
  const lines = atoms.map((a) => [a.element, a.x, a.y, a.z].join(" "));
  return [atoms.length, "", ...lines].join("\n");
}
