import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Format a byte count as e.g. "3.21 GB". */
export function formatBytes(bytes: number, fractionDigits = 2): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(units.length - 1, Math.floor(Math.log10(bytes) / 3));
  const value = bytes / 10 ** (i * 3);
  return `${value.toFixed(fractionDigits)} ${units[i]}`;
}

/** Format a number in scientific notation with a fixed number of sig figs. */
export function formatSci(value: number, sig = 3): string {
  if (!Number.isFinite(value)) return String(value);
  if (value === 0) return "0";
  const exp = Math.floor(Math.log10(Math.abs(value)));
  const mantissa = value / 10 ** exp;
  return `${mantissa.toFixed(sig - 1)}\u00d710${superscript(exp)}`;
}

const SUP_DIGITS: Record<string, string> = {
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
  "-": "⁻",
};

function superscript(n: number): string {
  return String(n)
    .split("")
    .map((c) => SUP_DIGITS[c] ?? c)
    .join("");
}

/**
 * Ticks of a logarithmic axis over `values`: powers of ten inside their range,
 * every one or every n-th so that at most `most` are drawn. Without two of them
 * in range, `undefined`: the chart's own ticks, labelled by `formatLogTick`.
 */
export function logTicks(values: number[], most = 8): number[] | undefined {
  const logs = values.filter((v) => v > 0 && Number.isFinite(v)).map(Math.log10);
  const low = Math.ceil(Math.min(...logs) - 1e-9);
  const high = Math.floor(Math.max(...logs) + 1e-9);
  if (logs.length === 0 || high - low < 1) return undefined;
  const step = Math.ceil((high - low + 1) / most);
  const count = Math.floor((high - low) / step) + 1;
  // Number("1e-3"), not 10 ** -3, which is not exactly the power of ten.
  return Array.from({ length: count }, (_, i) => Number(`1e${low + i * step}`));
}

/**
 * Label of a tick on a logarithmic axis: "10^-3", or "3×10^-3" between powers
 * of ten. Two ticks at different places never read the same.
 */
export function formatLogTick(value: number): string {
  if (!(value > 0) || !Number.isFinite(value)) return "";
  const [mantissa, exponent] = value.toExponential(1).split("e");
  const power = `10^${Number(exponent)}`;
  return Number(mantissa) === 1 ? power : `${Number(mantissa)}×${power}`;
}

export function shortId(id: string, len = 8): string {
  return id.length > len ? id.slice(0, len) : id;
}
