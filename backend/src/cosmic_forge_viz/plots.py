"""A timeline as one still figure, for a report or a paper (P4-05).

:func:`timeline_figure` takes what the workbench's panels take, a manifest and its
frames (``real.read_baked``), and draws one frame of it. It follows the accuracy
contract as the browser does: a number is placed on an axis as it was served, a missing
one is left out, and a refused one is replaced by the engine's reason.

Two things are on the figure whatever it shows: that the frames are synthetic, when they
are (R7), and the provenance warning of a learned Hamiltonian; without its warning such
a run is not drawn at all (R18).

``cosmic-forge-viz figure <store.zarr.zip> <out.png>`` writes one. It needs matplotlib,
which the ``dev`` group installs and the images don't.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

Frame = dict[str, Any]

# Okabe & Ito's palette: told apart with every common colour vision.
_BLUE, _ORANGE, _GREEN, _PURPLE, _RED, _GREY = "#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#777777"
_PHASE = {"inflation": _BLUE, "gb_window": _RED, "reheating": _ORANGE, "radiation": _GREEN, "sphaleron": _PURPLE}
SIZE = (9.0, 6.0)


class NotDrawn(ValueError):
    """The timeline must not be drawn, and why."""


def _known(frames: Sequence[Frame], field: str) -> tuple[list[float], list[float]]:
    """Place and value of ``field`` where a frame has it."""
    rows = [(f["tau"], f[field]) for f in frames if f.get(field) is not None]
    return [r[0] for r in rows], [r[1] for r in rows]


def _say(ax: Axes, text: str) -> None:
    ax.text(0.5, 0.5, text, transform=ax.transAxes, ha="center", va="center", wrap=True, fontsize=8, color=_GREY)
    ax.set_xticks([])
    ax.set_yticks([])


def _last(frames: Sequence[Frame], field: str, upto: int) -> Any:
    """The snapshot at frame ``upto`` or before it, else the first one there is."""
    have = [(i, f[field]) for i, f in enumerate(frames) if f.get(field)]
    before = [s for i, s in have if i <= upto]
    return before[-1] if before else (have[0][1] if have else None)


def _cosmology(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    couplings, modes, spectrum, anomaly = axes
    label = meta.get("axis", {}).get("label", "τ")
    refusals = meta.get("refusals", {})

    small = meta.get("display", {}).get("coupling_linear_below")
    for field, name, colour, dash in (("A_plus", "A₊", _BLUE, "-"), ("A_minus", "A₋", _PURPLE, "-"),
                                      ("B_plus", "B", _ORANGE, "-"), ("xi_dot_H", "ξ̇H", _GREEN, "--")):
        x, y = _known(frames, field)
        couplings.plot(x, y, color=colour, ls=dash, lw=1.2, label=name)
    if small:
        couplings.set_yscale("symlog", linthresh=small)
    for phase, first, last in meta.get("phase_segments", []):
        couplings.axvspan(frames[first]["tau"], frames[last]["tau"], color=_PHASE.get(phase, _GREY), alpha=0.12, lw=0)
    couplings.axvline(frames[at]["tau"], color="black", lw=0.8)
    couplings.set(title="Couplings in the tensor modes' equation", xlabel=label)
    couplings.legend(fontsize=7, ncol=4)

    shown = frames[at]["modes"]
    if "modes" in refusals:
        _say(modes, f"No modes published:\n{refusals['modes']}")
    elif not shown:
        _say(modes, "No modes at this frame")
    else:
        k = [m["k"] for m in shown]
        modes.plot(k, [m["h_plus_re"] for m in shown], "o-", color=_BLUE, ms=3, lw=0.8, label="h₊")
        modes.plot(k, [m["h_minus_re"] for m in shown], "x--", color=_ORANGE, ms=3, lw=0.8, label="h₋")
        modes.set(xscale="log", xlabel="k")
        modes.legend(fontsize=7)
    modes.set_title(f"Re √(2k) h at {label} = {frames[at]['tau']:.2f}")

    snapshot = _last(frames, "sgwb_snapshot", at)
    if snapshot is None:
        why = refusals.get("sgwb")
        _say(spectrum, f"No spectrum published:\n{why}" if why else "No spectrum published")
    else:
        rows = [(f, o) for f, o in zip(snapshot["f_Hz"], snapshot["Omega_gw"]) if o > 0.0]
        spectrum.loglog([r[0] for r in rows], [r[1] for r in rows], color=_BLUE, lw=1.2)
        physical = snapshot.get("f_Hz_is_placeholder") is False
        spectrum.set_xlabel("f [Hz]" if physical else "f (placeholder, not physical Hz)")
        if physical:
            spectrum.set_ylabel("h²Ω_GW today")
    spectrum.set_title("Gravitational-wave spectrum")

    sample = _last(frames, "anomaly_integrand", at)
    if sample is None:
        _say(anomaly, "No anomaly integrand")
    else:
        anomaly.plot(sample["k"], sample["running_integral"], color=_GREEN, lw=1.2)
        anomaly.set(xscale="log", xlabel="k", ylabel="share of the band's ∫")
    anomaly.set_title("Anomaly integral up to k")
    if "eta_B" in refusals:
        anomaly.annotate(f"η_B not published: {refusals['eta_B']}", (0.0, -0.32), xycoords="axes fraction",
                         fontsize=6, color=_GREY, wrap=True, va="top", annotation_clip=False)


def _chemistry(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    energy, orbitals = axes
    values = frames[at]["energy_convergence"]
    energy.plot(range(1, len(values) + 1), values, "o-", color=_BLUE, ms=3, lw=1.0)
    energy.set(title="Energy", xlabel="step", ylabel="hartree")
    levels = frames[at]["orbitals"]
    orbitals.barh([o["index"] for o in levels], [o["occupation"] for o in levels], color=_ORANGE)
    orbitals.set(title="Orbital occupation", xlabel="electrons", ylabel="orbital")


def _condmat(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    otoc, spectral = axes
    cone, akw = frames[at].get("otoc_butterfly"), frames[at].get("spectral_function_Akw")
    if cone:
        otoc.pcolormesh(cone["distances"], cone["times"], cone["intensity"], cmap="cividis", shading="nearest")
        otoc.set(xlabel="distance", ylabel="time")
    else:
        _say(otoc, "No out-of-time-order correlator")
    otoc.set_title("OTOC")
    if akw:
        rows, k, omega = akw["Akw"], akw["k"], akw["omega"]
        by_omega = rows if len(rows) == len(omega) else [list(c) for c in zip(*rows)]
        spectral.pcolormesh(k, omega, by_omega, cmap="cividis", shading="nearest")
        spectral.set(xlabel="k", ylabel="ω")
    else:
        _say(spectral, "No spectral function")
    spectral.set_title("A(k, ω)")


def _hep(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    for ax, field, title in zip(axes, ("chiral_condensate", "string_tension"), ("Chiral condensate", "String tension")):
        x, y = _known(frames, field)
        ax.plot(x, y, color=_BLUE, lw=1.2) if x else _say(ax, "Not computed")
        ax.axvline(frames[at]["tau"], color="black", lw=0.8)
        ax.set(title=title, xlabel=meta.get("axis", {}).get("label", "τ"))


def _nuclear(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    shells, lnv = axes
    levels = frames[at]["shell_occupation"]
    shells.bar([s["shell"] for s in levels], [s["n"] for s in levels], color=_ORANGE)
    shells.set(title="Shell occupation", ylabel="nucleons")
    rows = [(f["tau"], (f["lnv_tracker"] or {}).get("delta_L")) for f in frames if f.get("lnv_tracker")]
    rows = [r for r in rows if r[1] is not None]
    lnv.plot([r[0] for r in rows], [r[1] for r in rows], color=_BLUE, lw=1.2) if rows else _say(lnv, "Not computed")
    lnv.set_title("ΔL")
    if frames[at].get("model_domain"):
        shells.annotate(f"model: {frames[at]['model_domain']}", (0.02, 0.95), xycoords="axes fraction", fontsize=7, va="top")


def _amo(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    array, pairs = axes
    atoms = frames[at]["atom_positions"]
    excited = [a["occupation"] if a.get("occupation") is not None else float(bool(a.get("rydberg"))) for a in atoms]
    array.scatter([a["x"] for a in atoms], [a["y"] for a in atoms], c=excited, cmap="cividis", vmin=0.0, vmax=1.0,
                  s=40, edgecolors="black", linewidths=0.5)
    array.set(title="Atoms, by Rydberg occupation", xlabel="x", ylabel="y", aspect="equal")
    g2 = (frames[at].get("correlations") or {}).get("g2") or []
    pairs.bar(range(len(g2)), g2, color=_BLUE) if g2 else _say(pairs, "No pair correlations")
    pairs.set_title("g² of the pairs")


def _gravity(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    levels, factor = axes
    levels.hlines(frames[at]["spectrum"], 0.0, 1.0, color=_BLUE, lw=0.8)
    levels.set(title="Spectrum", ylabel="energy", xticks=[])
    sff = [v for v in frames[at]["spectral_form_factor"]]
    factor.semilogy(range(len(sff)), sff, color=_ORANGE, lw=1.0) if sff else _say(factor, "Not computed")
    factor.set(title="Spectral form factor", xlabel="step in time")


def _statmech(axes: Sequence[Axes], frames: Sequence[Frame], at: int, meta: dict[str, Any]) -> None:
    (ax,) = axes
    frame = frames[at]
    ax.plot(range(1, len(frame["history"]) + 1), frame["history"], color=_BLUE, lw=1.0, label="estimate")
    if frame.get("truth") is not None:
        ax.axhline(frame["truth"], color="black", lw=0.8, ls="--", label="exact")
    if frame.get("estimate") is not None and frame.get("sigma") is not None:
        ax.axhspan(frame["estimate"] - frame["sigma"], frame["estimate"] + frame["sigma"], color=_BLUE, alpha=0.15, lw=0)
    ax.set(title="Estimator", xlabel="sample")
    ax.legend(fontsize=7)


_DRAW: dict[str, tuple[tuple[int, int], Callable[..., None]]] = {
    "cosmology": ((2, 2), _cosmology), "chemistry": ((1, 2), _chemistry), "condmat": ((1, 2), _condmat),
    "hep": ((1, 2), _hep), "nuclear": ((1, 2), _nuclear), "amo": ((1, 2), _amo), "gravity": ((1, 2), _gravity),
    "statmech": ((1, 1), _statmech),
}


def _warning(domain: str, frame: Frame) -> str | None:
    """What a gravity frame must say; NotDrawn when it doesn't say what it is (R18)."""
    if domain != "gravity":
        return None
    learned, warning = frame.get("is_learned_hamiltonian"), frame.get("provenance_warning")
    if learned is None:
        raise NotDrawn("the run doesn't say whether its Hamiltonian is learned")
    if learned and not warning:
        raise NotDrawn("a learned Hamiltonian without its provenance warning is not drawn")
    return str(warning) if warning else None


def timeline_figure(
    run_id: str, domain: str, frames: Sequence[Frame], metadata: dict[str, Any], *, frame: int | None = None,
) -> Figure:
    """One frame (default: the last) of a timeline as a matplotlib figure (module docstring)."""
    from matplotlib.figure import Figure

    if not frames:
        raise NotDrawn("the timeline has no frames")
    at = len(frames) - 1 if frame is None else frame
    if not 0 <= at < len(frames):
        raise NotDrawn(f"frame {at} of a timeline of {len(frames)}")
    (rows, columns), draw = _DRAW[domain]
    warning = _warning(domain, frames[at])
    fig = Figure(figsize=SIZE if rows > 1 else (SIZE[0], SIZE[1] / 1.6), layout="constrained")
    axes = fig.subplots(rows, columns, squeeze=False).ravel()
    draw(list(axes), frames, at, metadata)
    # Unknown is not "computed": only a manifest that says so goes without the label.
    synthetic = metadata.get("synthetic") is not False
    title = f"{run_id} · {domain} · frame {at} of {len(frames)}, {frames[at]['phase']}"
    fig.suptitle(title + ("\nSYNTHETIC: no engine computed these frames" if synthetic else ""), fontsize=10,
                 color=_RED if synthetic else "black")
    if warning:
        fig.text(0.5, 0.0, warning, ha="center", va="bottom", fontsize=7, color=_RED, wrap=True)
    return fig


__all__ = ["SIZE", "NotDrawn", "timeline_figure"]
