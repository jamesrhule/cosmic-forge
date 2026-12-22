/**
 * The display transforms of the accuracy contract, and the only place where one is
 * applied to a served quantity: each is monotone, and none makes a new number to
 * read. Positions and colours come out, not values.
 */

/** log₁₀ for a logarithmic axis; `null` where a value has no logarithm (it is not drawn). */
export function onLogAxis(value: number | null | undefined): number | null {
  return typeof value === "number" && value > 0 && Number.isFinite(value) ? value : null;
}

/**
 * Sign and logarithm: linear within ±`linearBelow`, one unit per decade outside.
 * The axis is labelled with {@link signedLogTicks}, never with the result.
 */
export function signedLog10(value: number | null | undefined, linearBelow: number): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const decades = Math.log10(1 + Math.abs(value) / linearBelow);
  return value < 0 ? -decades : decades;
}

/** Powers of ten (and 0) in the range of `values`, at most nine, with their place on the axis. */
export function signedLogTicks(
  values: ReadonlyArray<number | null | undefined>,
  linearBelow: number,
): Array<{ at: number; label: string }> {
  const known = values.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  const top = Math.max(0, ...known);
  const bottom = Math.max(0, ...known.map((v) => -v));
  const low = Math.round(Math.log10(linearBelow)) + 1;
  const powers = (peak: number) => {
    const last = peak > 0 ? Math.floor(Math.log10(peak)) : low - 1;
    const all = Array.from({ length: Math.max(0, last - low + 1) }, (_, i) => low + i);
    const every = Math.max(1, Math.ceil(all.length / 4));
    return all.filter((_, i) => (all.length - 1 - i) % every === 0);
  };
  const tick = (sign: 1 | -1) => (p: number) => ({
    at: signedLog10(sign * 10 ** p, linearBelow)!,
    label: `${sign < 0 ? "−" : ""}1e${p}`,
  });
  return [
    ...powers(bottom).reverse().map(tick(-1)),
    { at: 0, label: "0" },
    ...powers(top).map(tick(1)),
  ];
}

/** Place on a colour scale from −`end` to +`end`, as 0…1. */
export function onColourScale(value: number, end: number): number {
  return Math.max(0, Math.min(1, (value / end + 1) / 2));
}

/** Linear scale: where `value` lies between `from` (0) and `to` (1). */
export function onLinearScale(value: number, from: number, to: number): number {
  return to === from ? 0 : (value - from) / (to - from);
}

/** Both ends of the error bar drawn around `value`. */
export function errorBar(value: number, uncertainty: number | null | undefined): [number, number] {
  const half = uncertainty ?? 0;
  return [value - half, value + half];
}

/** Radius of a sphere whose surface shows `value`; at least a dot. */
export function areaRadius(value: number): number {
  return Math.sqrt(Math.max(0.05, value));
}
