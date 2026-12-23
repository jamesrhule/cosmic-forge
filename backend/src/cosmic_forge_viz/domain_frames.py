"""Frames of a computed domain run, from its plugin's arrays (P4-04).

One function per domain turns the tree a plugin's ``viz_arrays`` returned
(``qcompass_core.viz``) into frames. Numbers are copied, never combined; a
quantity the plugin did not compute stays out of the frame. A solver with
iterations, times or samples gives a frame for each, a single state gives one.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .schema import (
    AmoFrame,
    BaseFrame,
    ChemistryFrame,
    CondmatFrame,
    GravityFrame,
    HepFrame,
    NuclearFrame,
    StatmechFrame,
)

Tree = dict[str, Any]


def _opt(value: Any) -> float | None:
    x = float(value)
    return x if math.isfinite(x) else None


def _ket(alpha: list[int], beta: list[int]) -> str:
    """|2 2 u d 0⟩: doubly occupied, spin up, spin down, empty."""
    return "|" + "".join("0ud2"[a + 2 * b] for a, b in zip(alpha, beta, strict=True)) + "⟩"


def _chemistry(t: Tree) -> list[BaseFrame]:
    scf, attrs = t["scf"], t["attrs"]
    energies = [float(e) for e in scf["energy"]]

    def orbitals(i: int) -> list[dict[str, Any]]:
        return [{"index": n, "energy_hartree": float(e), "occupation": float(o)}
                for n, (e, o) in enumerate(zip(scf["mo_energy"][i], scf["mo_occ"][i], strict=True))]

    frames: list[BaseFrame] = [
        ChemistryFrame(tau=float(i), phase="scf", iteration=i, orbitals=orbitals(i),
                       energy_convergence=energies[: i + 1])
        for i in range(len(energies))
    ]
    dets = t.get("determinants")
    frames.append(ChemistryFrame(
        tau=float(len(energies)), phase="post_scf", iteration=len(energies), orbitals=orbitals(-1),
        energy_convergence=[*energies, float(attrs["energy"])],
        slater_determinants=[] if dets is None else [
            {"label": _ket(list(map(int, a)), list(map(int, b))), "weight": float(w),
             "occupations": [int(u) + int(d) for u, d in zip(a, b, strict=True)]}
            for w, a, b in zip(dets["weight"], dets["alpha"], dets["beta"], strict=True)
        ],
    ))
    return frames


def _condmat(t: Tree) -> list[BaseFrame]:
    if (otoc := t.get("otoc")) is not None:
        times = [float(v) for v in otoc["times"]]
        return [
            CondmatFrame(tau=time, phase="quench", otoc_butterfly={  # type: ignore[arg-type]
                "times": times[: i + 1], "distances": [float(d) for d in otoc["distances"]],
                "intensity": [[float(v) for v in row] for row in otoc["intensity"][: i + 1]],
            })
            for i, time in enumerate(times)
        ]
    sites, bonds = t["sites"], t["bonds"]
    return [CondmatFrame(
        tau=0.0, phase="equilibrium",
        lattice_sites=[{"index": n, "x": float(x), "y": float(y), "spin": float(s)}
                       for n, (x, y, s) in enumerate(zip(sites["x"], sites["y"], sites["sz"], strict=True))],
        bond_strengths=[{"a": int(a), "b": int(b), "strength": float(e)}
                        for a, b, e in zip(bonds["a"], bonds["b"], bonds["energy"], strict=True)],
    )]


def _hep(t: Tree) -> list[BaseFrame]:
    obs = t["attrs"]["observables"]

    def value(name: str) -> float | None:
        v = (obs.get(name) or {}).get("value")
        return None if v is None else float(v)

    return [HepFrame(tau=0.0, phase="vacuum", chiral_condensate=value("chiral_condensate"),
                     string_tension=value("string_tension"), particle_obs=obs)]


def _nuclear(t: Tree) -> list[BaseFrame]:
    attrs = t["attrs"]
    return [NuclearFrame(
        tau=0.0, phase="ground", model_domain=attrs["model_domain"],
        shell_occupation=[{"shell": s, "n": float(n)}
                          for s, n in zip(attrs["shells"], t["occupation"]["n"], strict=True)],
    )]


def _amo(t: Tree) -> list[BaseFrame]:
    atoms, pairs, radius = t["atoms"], t.get("pairs"), t["attrs"].get("r_blockade")
    chosen, occupation = atoms.get("chosen"), atoms.get("occupation")
    return [AmoFrame(
        tau=0.0, phase="rydberg",
        atom_positions=[
            {"index": i, "x": float(x), "y": float(y),
             "rydberg": None if chosen is None else bool(chosen[i]),
             "occupation": None if occupation is None else float(occupation[i])}
            for i, (x, y) in enumerate(zip(atoms["x"], atoms["y"], strict=True))
        ],
        blockade_radii=[] if radius is None else [{"atom": i, "r_blockade": radius} for i in range(len(atoms["x"]))],
        correlations=None if pairs is None else {  # type: ignore[arg-type]
            "pairs": [[int(i), int(j)] for i, j in zip(pairs["i"], pairs["j"], strict=True)],
            "g2": [float(g) for g in pairs["g2"]],
        },
    )]


def _gravity(t: Tree) -> list[BaseFrame]:
    a, ff = t["attrs"], t["form_factor"]
    levels, g = [float(v) for v in t["spectrum"]], [float(v) for v in ff["g"]]
    return [
        GravityFrame(tau=float(time), phase="measure", spectrum=levels, spectral_form_factor=g[: i + 1],
                     is_learned_hamiltonian=a["is_learned_hamiltonian"], provenance_warning=a["provenance_warning"],
                     model_domain=a["model_domain"])
        for i, time in enumerate(ff["t"])
    ]


def _statmech(t: Tree) -> list[BaseFrame]:
    h, truth = t["history"], t["attrs"]["truth"]
    estimates = [float(v) for v in h["estimate"]]
    return [
        StatmechFrame(tau=float(n), phase="measure", estimate=estimates[i], sigma=_opt(h["sigma"][i]),
                      truth=truth, history=estimates[: i + 1])
        for i, n in enumerate(h["samples"])
    ]


_BUILDERS: dict[str, Callable[[Tree], list[BaseFrame]]] = {
    "chemistry": _chemistry, "condmat": _condmat, "hep": _hep, "nuclear": _nuclear, "amo": _amo,
    "gravity": _gravity, "statmech": _statmech,
}


def domain_frames(tree: Tree) -> list[BaseFrame]:
    """The frames of one plugin tree (module docstring)."""
    return _BUILDERS[str(tree["attrs"]["domain"])](tree)


__all__ = ["domain_frames"]
