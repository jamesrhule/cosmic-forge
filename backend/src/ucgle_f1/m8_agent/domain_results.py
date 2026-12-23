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
  problem's name suggests (the Hubbard kernel leaves hopping out, the
  Schwinger kernel the electric field). Such a number is shown with a note
  that says so, and is called an estimate, never a ground-state energy.
- A quantum result needs a quantum kernel that names itself in the path's
  metadata; the plugins' stand-ins don't count.
- ``payload`` stays the stored result, minus server file paths.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from qcompass_core import wire
from qcompass_core.quantum_path import on_quantum_path, quantum_kernel

from .comparisons import compare_energies, compare_with_literature

# A caveat: the text, or a function of the problem's own block (its "syk_sparse",
# "jt_matrix", ...) for one that depends on the input.
_Note = str | Callable[[dict[str, Any]], str | None] | None


def _sparse_syk_note(p: dict[str, Any]) -> str | None:
    if (_num(p.get("sparsity")) or 0.0) >= 1.0:
        return None
    return (
        "The couplings kept are not scaled up by 1/√sparsity, so energies are smaller than in the usual "
        "sparse SYK model."
    )


def _jt_note(p: dict[str, Any]) -> str:
    note = "One finite random matrix drawn with this seed, not an average and not the JT density of states."
    if p.get("ensemble") != "GSE":
        return note
    return (
        "Not a GSE matrix: this kernel draws a complex Hermitian (GUE-type) one, √2 times too wide and without "
        "the GSE's paired levels. " + note
    )


def _oscillation_note(p: dict[str, Any]) -> str | None:
    if not _num(p.get("oscillation_frequency")):
        return None
    return "Of the static two-state Hamiltonian: this kernel does not use oscillation_frequency."


# problem kind -> (label, units, note) of the result's ``classical_energy``.
# None: the field does not hold an energy for that kind. "Energy estimate"
# where the kernel's Hamiltonian is not the problem's. Checked against
# independent calculations in backend/tests/test_domain_result_labels.py,
# which also fails for a kind that is missing here.
_ENERGY: dict[tuple[str, str | None], tuple[str, str, _Note] | None] = {
    ("chemistry", None): ("Total energy", "Ha", None),
    ("condmat", "heisenberg"): ("Ground-state energy", "coupling units", None),
    ("condmat", "frustrated"): (
        "Energy estimate", "coupling units",
        "The ground state of the open J1 chain: this kernel uses neither J2 nor the lattice choice.",
    ),
    ("condmat", "otoc"): ("Ground-state energy", "coupling units", None),
    ("condmat", "hubbard"): (
        "Energy estimate", "coupling units",
        "On-site minimum minus 2tL: this kernel does not diagonalise the hopping term and ignores n_electrons.",
    ),
    ("hep", "schwinger"): (
        "Energy estimate", "lattice units",
        "Hopping and mass terms plus the constant θ²L/2: this kernel leaves the electric-field energy out, "
        "so this is not the Schwinger model's ground-state energy.",
    ),
    ("hep", "zN"): ("Ground-state energy", "lattice units", None),
    ("hep", "su2_toy"): ("Ground-state energy", "lattice units", None),
    ("nuclear", "zero_nu_bb_toy"): (
        "Ground-state energy", "coupling units",
        "The toy is an Ising chain (XX coupling g_GT, Z field g_F); it has no leptons.",
    ),
    ("nuclear", "effective_hamiltonian"): ("Ground-state energy", "natural units", _oscillation_note),
    ("nuclear", "ncsm_matrix_element"): (
        "Lowest eigenvalue of the synthetic operator", "arbitrary units",
        "The operator is a seeded random antisymmetric matrix, not a shell-model calculation.",
    ),
    ("amo", "rydberg_ground_state"): (
        "Energy estimate", "coupling units",
        "Only nearest neighbours repel, with V = 50/R_b⁶, which falls as the blockade radius R_b grows; "
        "a blockade needs V = Ω(R_b/r)⁶, which rises.",
    ),
    ("amo", "mis_toy"): ("Cost (minus the size of the best independent set)", "dimensionless", None),
    ("gravity", "syk_dense"): ("Ground-state energy", "coupling units", None),
    ("gravity", "syk_sparse"): ("Ground-state energy", "coupling units", _sparse_syk_note),
    ("gravity", "jt_matrix"): ("Lowest eigenvalue", "dimensionless", _jt_note),
    ("statmech", "metropolis_ising"): ("Mean energy at β", "coupling units", None),
    ("statmech", "tfd"): (
        "Ground-state energy", "coupling units",
        "Of the Ising chain at field h = 0.5, with its exact Z(β); no thermofield-double state is prepared.",
    ),
    ("statmech", "qae"): None,  # an estimated probability; see _QUANTITIES
}

# Computed scalars in ``metadata.classical`` -> (label, units, note); units
# None: an energy, in the units of the run's energy. Inputs the kernels echo
# there (L, J, beta, ...) are not results and are not listed.
_QUANTITIES: dict[str, tuple[str, str | None, str | None]] = {
    "e_hf": ("Hartree–Fock energy", None, None),
    "e_ccsd_corr": ("CCSD correlation energy", None, None),
    "e_t_correction": ("(T) correction", None, None),
    "energy_per_site": ("Energy per site", None, None),
    "otoc_magnitude": (
        "OTOC magnitude at the last step", "dimensionless",
        "Taken in the fully polarised state, an eigenstate of this chain, so it is 1/16 at every time and "
        "says nothing about scrambling.",
    ),
    "energy_per_atom": ("Energy per atom", None, None),
    "mis_size": ("Largest independent set", "nodes", None),
    "spectrum_max": ("Highest eigenvalue", None, None),
    "spectral_form_factor": ("Spectral form factor at t = 1", "dimensionless", None),
    "edge_density": ("Fraction of eigenvalues beyond |λ| = 1.5", "dimensionless", None),
    "Z": ("Partition function Z(β)", "dimensionless", None),
    "ground_state": ("Ground-state energy", None, None),
    "estimate": (
        "Estimated probability", "dimensionless",
        "Classical Monte Carlo draws with the requested probability; no amplitude estimation is run.",
    ),
    "abs_error": ("Distance from the target value", "dimensionless", None),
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

# Added to the plugin's own note on an observable it computed.
_NO_FIELD_ENERGY = "From a Hamiltonian without the electric-field energy, so not the Schwinger model's value."
_OBSERVABLE_NOTES: dict[tuple[str, str], str] = {
    ("schwinger", "chiral_condensate"): _NO_FIELD_ENERGY + " The ± is 1/√L, not an error estimate.",
    ("schwinger", "string_tension"): (
        "Not computed from a state: it is θ²g²/2 of the inputs, 4π² times the energy density of a background "
        "field θ/2π."
    ),
    ("schwinger", "anomaly_density"): _NO_FIELD_ENERGY + " The ± is 1/L, not an error estimate.",
    ("zero_nu_bb_toy", "lnv_signature"): (
        "The toy has no lepton number, so this is not evidence of lepton-number violation."
    ),
    ("zero_nu_bb_toy", "occupancy_imbalance"): "The ± is 1/√L, not an error estimate.",
}

# Kernels whose numbers are generated, not computed from the problem (R7).
_SYNTHETIC_METHODS = frozenset({"ncsm_synth"})


def _dict(obj: Any) -> dict[str, Any]:
    return obj if isinstance(obj, dict) else {}


def _num(obj: Any) -> float | None:
    """``obj`` as a finite number, else None (stored NaN is the string "NaN")."""
    if isinstance(obj, bool) or not isinstance(obj, int | float) or not math.isfinite(obj):
        return None
    return obj


def _text(obj: Any) -> str | None:
    return obj if isinstance(obj, str) and obj.strip() else None


def _joined(*sentences: str | None) -> str | None:
    """The given sentences as one text, each ended with a full stop."""
    return " ".join(s if s.endswith((".", "!", "?")) else f"{s}." for s in sentences if s) or None


def _quantum_path(result: dict[str, Any]) -> tuple[bool, bool]:
    """Whether the run took a quantum path, and whether a quantum kernel ran there."""
    path = result.get("path_taken")
    return on_quantum_path(path), quantum_kernel(path, result.get("metadata")) is not None


def _observables(short: str, kind: str | None, result: dict[str, Any]) -> dict[str, wire.ParticleObservableWire] | None:
    observables = _dict(result.get("particle_obs"))
    if not observables:
        return None
    # A placeholder path ran nothing on its provider: the classical kernel
    # computed these.
    provider = str(result.get("path_taken") or "") if _quantum_path(result)[1] else "classical"
    return {
        name: wire.ParticleObservableWire(
            label=_OBSERVABLE_LABELS.get(name, name),
            value=_num(obs.get("value")),
            uncertainty=_num(obs.get("uncertainty")),
            units=str(obs.get("unit") or ""),
            provider=provider,
            backend=str(result.get("backend_name") or ""),
            status=_text(obs.get("status")),
            notes=_joined(
                _text(obs.get("notes")),
                _OBSERVABLE_NOTES.get((kind or "", name)) if _num(obs.get("value")) is not None else None,
            ),
            comparisons=compare_with_literature(
                short, name, system=kind, value=obs.get("value"), uncertainty=obs.get("uncertainty"),
                units=str(obs.get("unit") or ""),
            ),
        )
        for name, obs in observables.items()
        if isinstance(obs, dict)
    }


def _chemistry_note(problem: dict[str, Any], result: dict[str, Any]) -> str | None:
    """What computed the energy, and where it is not the one for all electrons and orbitals."""
    classical = _dict(_dict(result.get("metadata")).get("classical"))
    computed_by = _text(classical.get("computed_by"))
    if result.get("classical_method") == "DMRG" and computed_by is None:  # a run from before P2-06
        return (
            "Not this molecule's energy: the DMRG path gives the solver atomic-orbital integrals, which are "
            "not orthonormal, as if they were."
        )
    core = _dict(classical.get("core_electrons"))
    left_out = " and ".join(f"{count} core electrons of {element}" for element, count in sorted(core.items()))
    space, used = problem.get("active_space"), [classical.get("n_electron"), classical.get("n_orbital")]
    frozen = isinstance(classical.get("active_space"), list)
    ignored = not core and isinstance(space, list) and None not in used and space != used
    return _joined(
        f"Computed by {computed_by}" if computed_by else None,
        f"The basis set's core potential stands for the {left_out}: this energy cannot be compared with one "
        "for all electrons." if core else None,
        f"{used[0]} electrons in {used[1]} active orbitals; every other orbital stays as Hartree-Fock left it."
        if frozen else None,
        f"The active space {tuple(space or ())} was not applied: this is the energy of all {used[0]} electrons "
        f"in {used[1]} orbitals." if ignored else None,
    )


def _energies(short: str, kind: str | None, result: dict[str, Any]) -> wire.EnergiesWire | None:
    metadata = _dict(result.get("metadata"))
    known = _ENERGY.get((short, kind), _ENERGY.get((short, None), ("Energy", "engine units", None)))
    if known is None or "classical_energy" not in result:
        return None
    label, units, note = known
    energy = _num(result["classical_energy"])
    problem = _dict(_dict(result.get("instance")).get("problem"))
    if callable(note):
        note = note(_dict(problem.get(kind or "")))
    if short == "chemistry":
        note = _chemistry_note(problem, result)
    took_quantum_path, quantum = _quantum_path(result)
    quantum_energy = _num(result.get("quantum_energy")) if quantum else None
    return wire.EnergiesWire(
        label=label,
        units=units,
        classical_energy=energy,
        classical_method=_text(result.get("classical_method")),
        # The engine's own words first (why it has no reference, or its
        # caveat), then what the number it gave stands for.
        classical_note=_joined(
            _text(_dict(metadata.get("classical")).get("reason")) or _text(result.get("classical_warning")),
            note if energy is not None else None,
        ),
        quantum_energy=quantum_energy,
        **compare_energies(quantum_energy, energy, units),
        quantum_note=(
            "The quantum path is a placeholder: nothing ran on a quantum backend, so there is no quantum result."
            if took_quantum_path and not quantum else None
        ),
    )


def _quantities(
    classical: dict[str, Any], energies: wire.EnergiesWire | None,
) -> list[wire.ResultQuantityWire] | None:
    out = []
    for name, (label, units, note) in _QUANTITIES.items():
        value = _num(classical.get(name))
        if value is None:
            continue
        if units is None:
            if energies is None or (label, value) == (energies.label, energies.classical_energy):
                continue  # already shown as the run's energy
            units = energies.units
        out.append(wire.ResultQuantityWire(
            name=name, label=label, value=value, units=units,
            uncertainty=_num(classical.get(_UNCERTAINTY_OF.get(name, ""))), note=note,
        ))
    return out or None


def generated_numbers(method: Any) -> bool | None:
    """True for a kernel whose numbers are generated, not computed (R7); None otherwise."""
    return True if method in _SYNTHETIC_METHODS else None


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
        "particle_obs": _observables(short, kind, result),
        "energies": energies,
        "quantities": _quantities(classical, energies),
        "model_domain": model_domain,
        "is_learned_hamiltonian": learned,
        "synthetic": generated_numbers(result.get("classical_method")),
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


__all__ = ["generated_numbers", "public_payload", "result_fields"]
