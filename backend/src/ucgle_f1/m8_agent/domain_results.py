"""A stored domain run in the shape the frontend reads (one mapping, R20).

The worker stores each plugin's result as the plugin built it
(``public.run_results``: ``payload.result``). The workbench reads the wire
contract (``qcompass_core.wire.DomainRunResult``). This module is the only
place that maps one to the other, for all seven non-cosmology domains:
observables with units and labels, the energy and its classical reference,
the other computed numbers, ``model_domain`` and the learned-Hamiltonian
flag and warning that the R18 guards read.

Rules:

- Nothing is invented (R7). A number is passed on as the engine computed it,
  or left out; a missing uncertainty stays missing; a gravity result without
  ``is_learned_hamiltonian`` stays without it, and the renderer blocks it.
- Labels say what the kernel computes, also where that is less than the
  problem's name suggests (the Hubbard kernel leaves hopping out).
- ``payload`` stays the stored result, minus server file paths.
"""

from __future__ import annotations

import math
from typing import Any

from qcompass_core import wire

# problem kind -> (label, units, note) of the result's ``classical_energy``.
# None: the field does not hold an energy for that kind.
_ENERGY: dict[tuple[str, str | None], tuple[str, str, str | None] | None] = {
    ("chemistry", None): ("Total energy", "Ha", None),
    ("condmat", "heisenberg"): ("Ground-state energy", "coupling units", None),
    ("condmat", "frustrated"): ("Ground-state energy", "coupling units", None),
    ("condmat", "otoc"): ("Ground-state energy", "coupling units", None),
    ("condmat", "hubbard"): (
        "Energy estimate", "coupling units",
        "On-site minimum minus 2tL: this kernel does not diagonalise the hopping term.",
    ),
    ("hep", "schwinger"): ("Ground-state energy", "lattice units", None),
    ("nuclear", "zero_nu_bb_toy"): ("Ground-state energy", "coupling units", None),
    ("nuclear", "effective_hamiltonian"): ("Ground-state energy", "natural units", None),
    ("nuclear", "ncsm_matrix_element"): (
        "Lowest eigenvalue of the synthetic operator", "arbitrary units",
        "The operator is a seeded random antisymmetric matrix, not a shell-model calculation.",
    ),
    ("amo", "rydberg_ground_state"): ("Ground-state energy", "coupling units", None),
    ("amo", "mis_toy"): ("Cost (minus the size of the best independent set)", "dimensionless", None),
    ("gravity", "syk_dense"): ("Ground-state energy", "coupling units", None),
    ("gravity", "syk_sparse"): ("Ground-state energy", "coupling units", None),
    ("gravity", "jt_matrix"): ("Lowest eigenvalue", "dimensionless", None),
    ("statmech", "metropolis_ising"): ("Mean energy at β", "coupling units", None),
    ("statmech", "tfd"): ("Ground-state energy", "coupling units", None),
    ("statmech", "qae"): None,  # an estimated probability; see _QUANTITIES
}

# Computed scalars in ``metadata.classical`` -> (label, units); units None: an
# energy, in the units of the run's energy. Inputs the kernels echo there (L,
# J, beta, ...) are not results and are not listed.
_QUANTITIES: dict[str, tuple[str, str | None]] = {
    "e_hf": ("Hartree–Fock energy", None),
    "e_ccsd_corr": ("CCSD correlation energy", None),
    "e_t_correction": ("(T) correction", None),
    "energy_per_site": ("Energy per site", None),
    "otoc_magnitude": ("OTOC magnitude at the last step", "dimensionless"),
    "energy_per_atom": ("Energy per atom", None),
    "mis_size": ("Largest independent set", "nodes"),
    "spectrum_max": ("Highest eigenvalue", None),
    "spectral_form_factor": ("Spectral form factor at t = 1", "dimensionless"),
    "edge_density": ("Fraction of eigenvalues beyond |λ| = 1.5", "dimensionless"),
    "Z": ("Partition function Z(β)", "dimensionless"),
    "ground_state": ("Ground-state energy", None),
    "estimate": ("Estimated probability", "dimensionless"),
    "abs_error": ("Distance from the target value", "dimensionless"),
}
_UNCERTAINTY_OF = {"estimate": "sigma"}

# KaTeX labels of the plugins' ``particle_obs`` keys.
_OBSERVABLE_LABELS: dict[str, str] = {
    "chiral_condensate": r"\langle\bar\psi\psi\rangle",
    "string_tension": r"\sigma",
    "anomaly_density": r"\Delta N / L",
    "lnv_signature": r"\mathbb{1}[\,|\langle n\rangle - 1/2| > 10^{-3}\,]",
    "occupancy_imbalance": r"|\langle n\rangle - 1/2|",
    "antisymmetry_residual": r"\max|M + M^T|",
    "mixing_amplitude": r"|\langle\mathrm{active}|\psi_0\rangle|^2",
    "energy_gap": r"E_1 - E_0",
}

# Kernels whose numbers are generated, not computed from the problem (R7).
_SYNTHETIC_METHODS = frozenset({"ncsm_synth"})
# The quantum paths' stand-in kernels return the classical energy unchanged.
_PLACEHOLDER_KERNEL = "phase1_placeholder"


def _dict(obj: Any) -> dict[str, Any]:
    return obj if isinstance(obj, dict) else {}


def _num(obj: Any) -> float | None:
    """``obj`` as a finite number, else None (stored NaN is the string "NaN")."""
    if isinstance(obj, bool) or not isinstance(obj, int | float) or not math.isfinite(obj):
        return None
    return obj


def _text(obj: Any) -> str | None:
    return obj if isinstance(obj, str) and obj.strip() else None


def _observables(result: dict[str, Any]) -> dict[str, wire.ParticleObservableWire] | None:
    observables = _dict(result.get("particle_obs"))
    if not observables:
        return None
    return {
        name: wire.ParticleObservableWire(
            label=_OBSERVABLE_LABELS.get(name, name),
            value=_num(obs.get("value")),
            uncertainty=_num(obs.get("uncertainty")),
            units=str(obs.get("unit") or ""),
            provider=str(result.get("path_taken") or ""),
            backend=str(result.get("backend_name") or ""),
            status=_text(obs.get("status")),
            notes=_text(obs.get("notes")),
        )
        for name, obs in observables.items()
        if isinstance(obs, dict)
    }


def _energies(short: str, kind: str | None, result: dict[str, Any]) -> wire.EnergiesWire | None:
    metadata = _dict(result.get("metadata"))
    known = _ENERGY.get((short, kind), _ENERGY.get((short, None), ("Energy", "engine units", None)))
    if known is None or "classical_energy" not in result:
        return None
    label, units, note = known
    placeholder = any(
        str(_dict(kernel).get("kernel", "")).startswith(_PLACEHOLDER_KERNEL) for kernel in metadata.values()
    )
    return wire.EnergiesWire(
        label=label,
        units=units,
        classical_energy=_num(result["classical_energy"]),
        classical_method=_text(result.get("classical_method")),
        # The engine's own words first: why it has no reference, or its caveat.
        classical_note=(
            _text(_dict(metadata.get("classical")).get("reason")) or _text(result.get("classical_warning")) or note
        ),
        quantum_energy=None if placeholder else _num(result.get("quantum_energy")),
        quantum_note=(
            "The quantum path is a placeholder that repeats the classical energy; it is not a quantum result."
            if placeholder else None
        ),
    )


def _quantities(
    classical: dict[str, Any], energies: wire.EnergiesWire | None,
) -> list[wire.ResultQuantityWire] | None:
    out = []
    for name, (label, units) in _QUANTITIES.items():
        value = _num(classical.get(name))
        if value is None:
            continue
        if units is None:
            if energies is None or (label, value) == (energies.label, energies.classical_energy):
                continue  # already shown as the run's energy
            units = energies.units
        out.append(wire.ResultQuantityWire(
            name=name, label=label, value=value, units=units,
            uncertainty=_num(classical.get(_UNCERTAINTY_OF.get(name, ""))),
        ))
    return out or None


def result_fields(short: str, payload: dict[str, Any]) -> dict[str, Any]:
    """``DomainRunResult`` fields read from a stored result, and the provenance ones.

    ``provenance`` holds what belongs in ``DomainRunResult.provenance``.
    Empty for a run with no stored result, and for cosmology, whose result is
    the UCGLE-F1 ``RunResult`` the workbench reads from ``payload``.
    """
    result = _dict(payload.get("result"))
    if short == "cosmology" or not result:
        return {"provenance": {}}
    kind = _text(_dict(_dict(result.get("instance")).get("problem")).get("kind"))
    classical = _dict(_dict(result.get("metadata")).get("classical"))
    model_domain = _text(result.get("model_domain")) or _text(classical.get("model_domain"))
    learned = result.get("is_learned_hamiltonian")
    learned = learned if isinstance(learned, bool) else None
    warning = _text(result.get("provenance_warning"))
    if short != "gravity":
        # As the plugins' own sidecars record it. Not for gravity: there the
        # field is the learned-Hamiltonian warning, which nothing else may fill.
        warning = warning or _text(result.get("classical_warning"))
    energies = _energies(short, kind, result)
    return {
        "particle_obs": _observables(result),
        "energies": energies,
        "quantities": _quantities(classical, energies),
        "model_domain": model_domain,
        "is_learned_hamiltonian": learned,
        "synthetic": True if result.get("classical_method") in _SYNTHETIC_METHODS else None,
        "provenance": {
            "model_domain": model_domain,
            "provenance_warning": warning,
            "is_learned_hamiltonian": learned,
        },
    }


def public_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """The stored payload without the worker's sidecar path.

    The worker no longer stores it (r2-capabilities-16); a result stored
    before that still has it.
    """
    result = payload.get("result")
    if not isinstance(result, dict) or "sidecar_path" not in result:
        return payload
    return {**payload, "result": {k: v for k, v in result.items() if k != "sidecar_path"}}


__all__ = ["public_payload", "result_fields"]
