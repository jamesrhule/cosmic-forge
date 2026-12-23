"""Gate 1, lane G1-RESULTS further round: no number is shown as something it is not (R6, R7).

``m8_agent/domain_results.py`` labels what the seven plugins' kernels compute.
Here every problem kind a plugin accepts is run and its energy is compared
with an independent calculation of the problem as its name defines it. Where
the two differ (the Schwinger kernel has no electric field, the GSE is not a
GSE, ...) the API must say so next to the number. A new kind, or a new
``backend_preference``, fails here until it is declared.

The quantum paths run on stand-ins for their SDKs: whatever is installed, a
placeholder kernel must never come back as a quantum result.
"""

from __future__ import annotations

import importlib
import math
import types
from functools import reduce
from itertools import combinations
from typing import Any, get_args

import numpy as np
import pytest

from ucgle_f1.m8_agent.domain_results import result_fields
from ucgle_f1.worker import _jsonable

PLUGINS = {
    "chemistry": ("qfull_chem", "ChemistrySimulation"),
    "condmat": ("qfull_cm", "CondMatSimulation"),
    "hep": ("qfull_hep", "HEPSimulation"),
    "nuclear": ("qfull_nuc", "NuclearSimulation"),
    "amo": ("qfull_amo", "AMOSimulation"),
    "gravity": ("qfull_grav", "GravitySimulation"),
    "statmech": ("qfull_stat", "StatmechSimulation"),
}


def _run(short: str, problem: dict[str, Any], artifacts: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The plugin's own result as the worker stores it, and the API fields read from it."""
    module, cls = PLUGINS[short]
    sim = getattr(importlib.import_module(module), cls)(artifacts_root=artifacts)
    instance = sim.prepare({
        "domain": short, "version": "1.0", "problem": problem, "backend_request": {"kind": "classical"},
    })
    stored = _jsonable(sim.run(instance, backend=None))
    return stored, result_fields(short, {"result": stored})


# ── independent calculations ─────────────────────────────────────────

X = np.array([[0, 1], [1, 0]], dtype=complex)
Y = np.array([[0, -1j], [1j, 0]])
Z = np.diag([1.0, -1.0]).astype(complex)


def _at(op: np.ndarray, site: int, n: int) -> np.ndarray:
    return reduce(np.kron, [op if k == site else np.eye(2) for k in range(n)])


def _levels(h: np.ndarray) -> np.ndarray:
    return np.linalg.eigvalsh(h)


def _spin_chain(n: int, bonds: list[tuple[int, int, float]], jz: float = 1.0) -> float:
    """Ground state of Σ J (SxSx + SySy + jz SzSz) over ``bonds`` (i, j, J)."""
    h = sum(j * (_at(X, a, n) @ _at(X, b, n) + _at(Y, a, n) @ _at(Y, b, n) + jz * _at(Z, a, n) @ _at(Z, b, n)) / 4
            for a, b, j in bonds)
    return float(_levels(h)[0])


def _ising(n: int, j: float, field: float) -> np.ndarray:
    """Levels of -J Σ ZZ - h Σ X on an open chain."""
    return _levels(-j * sum(_at(Z, i, n) @ _at(Z, i + 1, n) for i in range(n - 1))
                   - field * sum(_at(X, i, n) for i in range(n)))


def _schwinger(n: int, m: float, g: float, theta: float) -> float:
    """The kernel's own hopping and mass, with the electric field it leaves out:
    (g²/2) Σ L_n², L_n = θ/2π + Σ_{k≤n} (occupation_k - (1-(-1)^k)/2)."""
    one = np.eye(2**n)
    occupation = [(one + _at(Z, i, n)) / 2 for i in range(n)]
    h = sum(m * (-1) ** i * occupation[i] for i in range(n))
    field = theta / (2 * math.pi) * one
    for i in range(n - 1):
        h = h - (_at(X, i, n) @ _at(X, i + 1, n) + _at(Y, i, n) @ _at(Y, i + 1, n)) / (2 * g)
        field = field + occupation[i] - (1 - (-1) ** i) / 2 * one
        h = h + g**2 / 2 * field @ field
    return float(_levels(h)[0])


def _rydberg(n: int, radius: float, detuning: float, rabi: float) -> float:
    """-(Ω/2) Σ X - Δ Σ n + Σ_{i<j} Ω (R_b/r)^6 n_i n_j: at the blockade radius, V = Ω."""
    up = [(np.eye(2**n) - _at(Z, i, n)) / 2 for i in range(n)]
    h = sum(-rabi / 2 * _at(X, i, n) - detuning * up[i] for i in range(n))
    h = h + sum(rabi * (radius / (j - i)) ** 6 * up[i] @ up[j] for i, j in combinations(range(n), 2))
    return float(_levels(h)[0])


def _syk(n: int, q: int, seed: int, kept: float) -> float:
    """Majoranas with {χ_i, χ_j} = δ_ij, couplings of variance (q-1)!/(kept·N^(q-1))."""
    from qfull_grav.classical import _syk_couplings  # the draw itself, not the Hamiltonian

    sites = n // 2
    chi = []
    for i in range(sites):
        string = reduce(np.matmul, [_at(Z, k, sites) for k in range(i)], np.eye(2**sites))
        chi += [string @ _at(X, i, sites) / math.sqrt(2), string @ _at(Y, i, sites) / math.sqrt(2)]
    h = sum(c * reduce(np.matmul, [chi[i] for i in idx])
            for idx, c in _syk_couplings(n, q, 1.0, seed, kept).items())
    assert np.allclose(h, h.conj().T)
    return float(_levels(h)[0]) / math.sqrt(kept)


BETA = 0.7
ISING = _ising(4, 1.0, 0.8)

# (domain, problem, the energy as the problem's name defines it). None: no
# independent value is possible, so the run must be marked another way.
KINDS: dict[str, tuple[str, dict[str, Any], float | None]] = {
    # H2 / STO-3G at 0.74 Å, computed from the basis set without PySCF in
    # packages/qfull-chemistry/tests/test_h2_reference.py.
    "chemistry.FCI": ("chemistry", {"molecule": "H2"}, -1.137283834),
    # Two electrons: CCSD is already exact and (T) is zero.
    "chemistry.CCSD(T)": ("chemistry", {"molecule": "H2", "reference": "CCSD(T)"}, -1.137283834),
    "condmat.heisenberg": (
        "condmat", {"kind": "heisenberg", "heisenberg": {"L": 6, "J": 1.3, "Jz": 0.7 * 1.3, "boundary": "periodic"}},
        _spin_chain(6, [(i, (i + 1) % 6, 1.3) for i in range(6)], jz=0.7),
    ),
    "condmat.frustrated": (
        "condmat", {"kind": "frustrated", "frustrated": {"L": 6, "J1": 1.0, "J2": 0.5}},
        _spin_chain(6, [(i, i + 1, 1.0) for i in range(5)] + [(i, i + 2, 0.5) for i in range(4)]),
    ),
    "condmat.otoc": ("condmat", {"kind": "otoc", "otoc": {"L": 4}}, _spin_chain(4, [(i, i + 1, 1.0) for i in range(3)])),
    # Two sites, two electrons: (U - √(U² + 16t²))/2.
    "condmat.hubbard": (
        "condmat", {"kind": "hubbard", "hubbard": {"L": [2, 1], "U": 4.0, "t": 1.0}}, (4 - math.sqrt(16 + 16)) / 2,
    ),
    "hep.schwinger": (
        "hep", {"kind": "schwinger", "schwinger": {"L": 6, "m": 0.1, "g": 1.0, "theta": math.pi}},
        _schwinger(6, 0.1, 1.0, math.pi),
    ),
    "hep.zN": ("hep", {"kind": "zN", "zN": {"N": 3, "Lx": 2, "Ly": 2}}, None),
    "hep.su2_toy": ("hep", {"kind": "su2_toy", "su2_toy": {"L": 4}}, None),
    # An Ising chain: the same levels with X and Z exchanged.
    "nuclear.zero_nu_bb_toy": (
        "nuclear", {"kind": "zero_nu_bb_toy", "zero_nu_bb_toy": {"L": 4, "g_GT": 1.0, "g_F": 0.8}}, float(ISING[0]),
    ),
    "nuclear.effective_hamiltonian": (
        "nuclear",
        {"kind": "effective_hamiltonian",
         "effective_hamiltonian": {"search": "heavy_neutrino_mixing", "mixing_angle": 0.3, "mass_splitting": 2.0}},
        1.0 - math.sqrt(1.0 + 0.09),
    ),
    "nuclear.ncsm_matrix_element": (
        "nuclear", {"kind": "ncsm_matrix_element", "ncsm_matrix_element": {"N_max": 4}}, None,
    ),
    "amo.rydberg_ground_state": (
        "amo", {"kind": "rydberg_ground_state",
                "rydberg_ground_state": {"L": 4, "blockade_radius": 1.5, "detuning": 1.0}},
        _rydberg(4, 1.5, 1.0, 1.0),
    ),
    # A path of five nodes: three of them are independent.
    "amo.mis_toy": ("amo", {"kind": "mis_toy", "mis_toy": {"n_nodes": 5, "edges": [[0, 1], [1, 2], [2, 3], [3, 4]]}}, -3.0),
    "gravity.syk_dense": ("gravity", {"kind": "syk_dense", "syk_dense": {"N": 8, "seed": 3}}, _syk(8, 4, 3, 1.0)),
    "gravity.syk_sparse": (
        "gravity", {"kind": "syk_sparse", "syk_sparse": {"N": 8, "sparsity": 0.5, "seed": 3}}, _syk(8, 4, 3, 0.5),
    ),
    # One random matrix: its spectrum is checked below.
    "gravity.jt_matrix": ("gravity", {"kind": "jt_matrix", "jt_matrix": {"matrix_size": 16}}, None),
    "statmech.metropolis_ising": (
        "statmech", {"kind": "metropolis_ising", "metropolis_ising": {"L": 4, "J": 1.0, "h": 0.8, "beta": BETA}},
        float(np.sum(ISING * np.exp(-BETA * ISING)) / np.sum(np.exp(-BETA * ISING))),
    ),
    "statmech.tfd": ("statmech", {"kind": "tfd", "tfd": {"L": 4, "beta": BETA}}, float(_ising(4, 1.0, 0.5)[0])),
    "statmech.qae": ("statmech", {"kind": "qae", "qae": {"n_samples": 4096}}, None),
}
# The kernel's Hamiltonian is not the problem's: the number is an estimate.
NOT_THE_PROBLEM = {"condmat.hubbard", "condmat.frustrated", "hep.schwinger", "amo.rydberg_ground_state"}
# The same Hamiltonian in another normalisation.
OTHER_SCALE = {"gravity.syk_sparse"}


def test_every_kind_a_plugin_accepts_is_checked_here() -> None:
    kinds = {
        f"{short}.{kind}"
        for short, (module, _) in PLUGINS.items() if short != "chemistry"
        for kind in get_args(importlib.import_module(f"{module}.manifest").ProblemKind)
    }
    assert {k for k in KINDS if not k.startswith("chemistry.")} == kinds


@pytest.mark.parametrize("name", list(KINDS))
def test_an_energy_that_is_not_the_problem_s_says_so(name: str, tmp_path: Any) -> None:
    short, problem, expected = KINDS[name]
    stored, fields = _run(short, {**problem, "backend_preference": "classical"}, tmp_path)
    energies = fields["energies"]
    if expected is None:
        assert (
            fields["synthetic"]  # generated numbers
            or energies is None  # not an energy at all
            or energies.classical_energy is None  # the engine has none
            or energies.classical_note  # what it is instead
        ), name
        return
    assert energies.classical_energy == stored["classical_energy"], "shown as computed (R6)"
    tolerance = 1e-6 if short == "chemistry" else 1e-9
    differs = energies.classical_energy != pytest.approx(expected, abs=tolerance)
    if differs:
        assert energies.classical_note, f"{name}: {energies.classical_energy}, expected {expected}, and no note"
    assert differs is (name in NOT_THE_PROBLEM | OTHER_SCALE), (
        f"{name}: {energies.classical_energy}, expected {expected}; a repaired kernel drops its caveat here and in "
        "domain_results.py"
    )
    assert (energies.label == "Energy estimate") is (name in NOT_THE_PROBLEM), energies.label


def test_the_schwinger_numbers_name_what_the_kernel_leaves_out(tmp_path: Any) -> None:
    """The verifier's case: +34.69 was shown as the ground-state energy; with the field it is -3.31."""
    _, fields = _run("hep", {
        "kind": "schwinger", "backend_preference": "classical",
        "schwinger": {"L": 8, "m": 0.1, "g": 1.0, "theta": 3.14159},
    }, tmp_path)
    assert fields["energies"].classical_energy == pytest.approx(34.6946, abs=1e-3)
    assert _schwinger(8, 0.1, 1.0, 3.14159) == pytest.approx(-3.3142, abs=1e-3)
    assert "electric-field energy" in fields["energies"].classical_note
    observables = fields["particle_obs"]
    for name in ("chiral_condensate", "anomaly_density"):
        assert "without the electric-field energy" in observables[name].notes, name
    assert "Not computed from a state" in observables["string_tension"].notes


@pytest.mark.parametrize(("ensemble", "edge"), [("GUE", 2.0), ("GOE", 2.0), ("GSE", 2.0)])
def test_a_random_matrix_of_another_ensemble_says_so(ensemble: str, edge: float, tmp_path: Any) -> None:
    """Each ensemble's semicircle ends at ±2 in this normalisation, and GSE levels come in pairs."""
    from qfull_grav.classical import _jt_matrix
    from qfull_grav.manifest import JTParams

    lowest = [
        _jt_matrix(JTParams(matrix_size=64, ensemble=ensemble, seed=s), "")["energy"]  # type: ignore[arg-type]
        for s in range(20)
    ]
    _, fields = _run("gravity", {
        "kind": "jt_matrix", "jt_matrix": {"matrix_size": 16, "ensemble": ensemble},
    }, tmp_path)
    note = fields["energies"].classical_note
    assert "random matrix" in note
    assert ("Not a GSE matrix" in note) is (abs(float(np.mean(lowest)) + edge) > 0.3), np.mean(lowest)


def test_an_active_space_or_solver_that_was_not_honoured_is_named(tmp_path: Any) -> None:
    whole = _run("chemistry", {"molecule": "H2", "backend_preference": "classical"}, tmp_path)[1]["energies"]
    assert whole.classical_note is None, "H2's default active space is all of it"
    problem = {"molecule": "H2", "basis": "6-31g", "active_space": [2, 2], "backend_preference": "classical"}
    stored, fields = _run("chemistry", problem, tmp_path)
    assert fields["energies"].classical_note == (
        "2 electrons in 2 active orbitals; every other orbital stays as Hartree-Fock left it."
    )
    # A run from before P2-06, whose kernels took no active space and gave DMRG the wrong integrals.
    stored["metadata"]["classical"] = {"n_electron": 2, "n_orbital": 4}
    note = result_fields("chemistry", {"result": stored})["energies"].classical_note
    assert "(2, 2) was not applied" in note
    stored["classical_method"] = "DMRG"
    note = result_fields("chemistry", {"result": stored})["energies"].classical_note
    assert "Not this molecule's energy" in note


def test_a_dmrg_energy_is_the_molecule_s_and_names_what_computed_it(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QCOMPASS_GPL_RUNNERS_DIR", raising=False)
    fci, dmrg = (
        _run("chemistry", {
            "molecule": "LiH", "basis": "sto-3g", "reference": reference, "backend_preference": "classical",
        }, tmp_path)[1]["energies"]
        for reference in ("FCI", "DMRG")
    )
    assert dmrg.classical_method == "DMRG"
    assert dmrg.classical_energy == pytest.approx(fci.classical_energy, abs=1e-6)
    assert dmrg.classical_note.startswith("Computed by quimb 1.")
    assert "without block2" in dmrg.classical_note


def test_a_quantity_that_carries_no_information_says_so(tmp_path: Any) -> None:
    """The OTOC kernel starts from an eigenstate, so its value is 1/16 for every input."""
    for block in ({"L": 4}, {"L": 6, "n_steps": 7, "dt": 0.3, "operator_site": 3}):
        _, fields = _run("condmat", {"kind": "otoc", "otoc": block, "backend_preference": "classical"}, tmp_path)
        otoc = next(q for q in fields["quantities"] if q.name == "otoc_magnitude")
        assert otoc.value == pytest.approx(1 / 16)
        assert "1/16 at every time" in otoc.note


# ── the quantum paths, with their SDKs importable ────────────────────

SDKS = (
    "qiskit", "qiskit_aer", "qiskit_addon_sqd", "qiskit_addon_dice_solver", "braket", "bloqade",
    "bloqade_analog", "pulser",
)
# Paths that refuse to run rather than return anything.
REFUSES = {("hep", "scadapt_vqe")}
QUANTUM_PATHS = [
    (short, preference)
    for short, (module, _) in PLUGINS.items()
    for preference in get_args(importlib.import_module(f"{module}.manifest").BackendPreference)
    if preference != "classical"
]


@pytest.fixture
def quantum_sdks(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SDKS:
        module = types.ModuleType(name)
        module.AerSimulator = object  # type: ignore[attr-defined]
        monkeypatch.setitem(__import__("sys").modules, name, module)


@pytest.mark.parametrize(("short", "preference"), QUANTUM_PATHS)
def test_a_placeholder_quantum_path_never_reports_a_quantum_result(
    quantum_sdks: None, short: str, preference: str, tmp_path: Any,
) -> None:
    problem = {
        "chemistry": {"molecule": "H2"},
        "condmat": {"kind": "heisenberg", "heisenberg": {"L": 4}},
        "hep": {"kind": "schwinger", "schwinger": {"L": 4}},
        "nuclear": {"kind": "zero_nu_bb_toy", "zero_nu_bb_toy": {"L": 4}},
        "amo": {"kind": "rydberg_ground_state", "rydberg_ground_state": {"L": 4}},
        "gravity": {"kind": "syk_dense", "syk_dense": {"N": 8}},
        "statmech": {"kind": "tfd", "tfd": {"L": 4}},
    }[short] | {"backend_preference": preference}
    if (short, preference) in REFUSES:
        with pytest.raises(NotImplementedError):
            _run(short, problem, tmp_path)
        return
    stored, fields = _run(short, problem, tmp_path)
    energies = fields["energies"]
    assert energies.classical_energy == stored["classical_energy"]
    assert energies.quantum_energy is None, "no circuit ran"
    assert stored["quantum_energy"] is None, "nor in the plugin's own result"
    if stored["path_taken"] == "classical":
        # P2-04: "auto" takes no path that computes nothing; the other two have none yet.
        assert preference == "auto" or short in {"gravity", "statmech"}
    else:
        assert "placeholder" in energies.quantum_note
        # Nor may the stored metadata claim a sampler that was never called.
        assert "sampler" not in str(stored["metadata"])
    for name, obs in (fields["particle_obs"] or {}).items():
        assert obs.provider == "classical", f"{name}: computed by the classical kernel"


def test_a_quantum_path_that_names_no_kernel_is_not_believed() -> None:
    """Fail closed: a new or older quantum path must say what ran (R7)."""
    def quantum(metadata: dict[str, Any]) -> Any:
        return result_fields("chemistry", {"result": {
            "path_taken": "sqd", "classical_energy": -1.1, "classical_method": "FCI", "quantum_energy": -1.1,
            "metadata": {"classical": {}, **metadata},
        }})["energies"]

    for metadata in ({}, {"sqd": {"sampler": "aer_noise_free", "shots": 10_000}}, {"sqd": {"kernel": ""}}):
        assert quantum(metadata).quantum_energy is None, metadata
        assert "placeholder" in quantum(metadata).quantum_note, metadata
    real = quantum({"sqd": {"kernel": "qiskit-addon-sqd", "shots": 10_000}})
    assert (real.quantum_energy, real.quantum_note) == (-1.1, None)


def test_a_core_potential_is_named_beside_the_energy() -> None:
    """g2-ecp: with one, the "total energy" leaves out the core electrons."""
    result = {
        "classical_energy": -297.23, "classical_method": "CCSD(T)",
        "instance": {"problem": {"molecule": "HI"}},
        "metadata": {"classical": {"n_electron": 26, "n_orbital": 40, "core_electrons": {"I": 28}}},
    }
    energies = result_fields("chemistry", {"result": result})["energies"]
    note = energies["classical_note"] if isinstance(energies, dict) else energies.classical_note
    assert note is not None and "28 core electrons of I" in note
