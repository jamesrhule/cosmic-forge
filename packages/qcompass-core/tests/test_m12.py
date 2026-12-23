"""M12 estimator tests."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pytest

from qcompass_core import (
    FCIDUMP,
    AzureMicrosoftEstimatorAdapter,
    BackendRequest,
    LogicalCounts,
    Manifest,
    QREChemAdapter,
    ResourceEstimate,
    ResourceEstimationError,
    StubEstimator,
    TFermionAdapter,
    closed_form,
)
from qcompass_core.m12_resource_estimator import electronic, surface_code, tfermion
from qcompass_core.m12_resource_estimator._vendor.qrechem import formulas as qrechem_formulas
from qcompass_core.m12_resource_estimator._vendor.tfermion import formulas as tfermion_formulas

# Looked for, not imported: qdk reports to Microsoft when it is imported before
# the adapter has switched that off.
needs_qdk = pytest.mark.skipif(find_spec("qdk") is None, reason="needs qcompass-core[ft]")


def _manifest(label: str = "demo") -> Manifest:
    return Manifest(
        domain="null",
        version="1.0",
        problem={"label": label, "padding": "x" * 64},
        backend_request=BackendRequest(kind="classical"),
    )


def test_stub_estimator_returns_resource_estimate() -> None:
    est = StubEstimator().estimate(_manifest(), payload=None)
    assert isinstance(est, ResourceEstimate)
    assert est.estimator == "stub"
    assert est.physical_qubits > 0


def test_stub_estimator_scales_with_payload_size() -> None:
    big = StubEstimator().estimate(_manifest(label="x" * 200), payload=None)
    small = StubEstimator().estimate(_manifest(label="x"), payload=None)
    assert big.physical_qubits >= small.physical_qubits


# ── Logical counts ───────────────────────────────────────────────────


@pytest.mark.parametrize("bad", [
    {"logical_qubits": 0}, {"logical_qubits": 5, "t_count": -1}, {"logical_qubits": 5, "t_count": 1.5},
    {"logical_qubits": True}, {"logical_qubits": 2, "toffoli_count": 1},
])
def test_counts_that_describe_no_algorithm_are_refused(bad: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="must be|needs three qubits"):
        LogicalCounts(**bad)


# ── The Microsoft estimator ──────────────────────────────────────────


def test_azure_adapter_raises_without_workspace() -> None:
    """Without counts, whether or not the estimator is installed."""
    with pytest.raises(ResourceEstimationError):
        AzureMicrosoftEstimatorAdapter().estimate(_manifest(), payload=None)


@needs_qdk
def test_the_microsoft_estimator_runs_on_this_machine() -> None:
    counts = LogicalCounts(100, toffoli_count=10**9, source="a test")
    est = AzureMicrosoftEstimatorAdapter().estimate(_manifest(), counts)
    assert est.estimator == "microsoft"
    assert est.logical_qubits == 100
    assert est.t_count == 4 * 10**9  # four T states for each Toffoli gate
    # Three steps for each Toffoli gate, 25 cycles of 350 ns to a step.
    assert est.depth == 3 * 10**9
    assert est.runtime_seconds == pytest.approx(3e9 * 25 * 350e-9)
    assert est.physical_qubits > 100 * 2 * 25**2
    for said in ("qdk 1.35.0", "code distance 25", "error rate 0.001", "a test"):
        assert said in est.notes
    better = AzureMicrosoftEstimatorAdapter(physical_error_rate=1e-4).estimate(_manifest(), counts)
    assert better.physical_qubits < est.physical_qubits


@needs_qdk
def test_a_workspace_is_accepted_and_said_not_to_be_used() -> None:
    est = AzureMicrosoftEstimatorAdapter(workspace=object()).estimate(_manifest(), LogicalCounts(10, t_count=1000))
    assert "workspace was not used" in est.notes


@needs_qdk
def test_rotations_are_made_as_well_as_the_budget_asks() -> None:
    run = AzureMicrosoftEstimatorAdapter().run(LogicalCounts(20, rotation_count=100_000))
    assert run.t_states == run.t_per_rotation * 100_000
    assert run.failure_probability <= 0.01
    strict = AzureMicrosoftEstimatorAdapter(error_budget=1e-4).run(LogicalCounts(20, rotation_count=100_000))
    assert strict.t_per_rotation > run.t_per_rotation


@needs_qdk
def test_a_run_longer_than_the_library_can_count_is_refused() -> None:
    """It counts nanoseconds in 64 bits and wraps around: 7.5e17 T gates came out as 45 years, not 400,000."""
    with pytest.raises(ResourceEstimationError, match="584 years"):
        AzureMicrosoftEstimatorAdapter().run(LogicalCounts(72_993, t_count=748 * 10**15))
    # Below the first guard, and still past the limit at the distance it needs.
    with pytest.raises(ResourceEstimationError, match="overflowed"):
        AzureMicrosoftEstimatorAdapter().run(LogicalCounts(100, t_count=10**16))


@needs_qdk
@pytest.mark.parametrize(("counts", "distance"), [
    (LogicalCounts(5), None),  # nothing but Clifford gates
    (LogicalCounts(152, toffoli_count=10**6), 5),  # far too short a distance
])
def test_the_microsoft_estimator_says_when_it_has_no_answer(counts: LogicalCounts, distance: int | None) -> None:
    with pytest.raises(ResourceEstimationError, match="needs no resource estimate|found no solution"):
        AzureMicrosoftEstimatorAdapter().run(counts, code_distance=distance)


@pytest.fixture
def telemetry_server() -> Iterator[tuple[str, list[str]]]:
    received: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append(body.decode())
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/", received
    server.shutdown()
    thread.join()
    server.server_close()


@needs_qdk
def test_the_adapter_reports_nothing_to_microsoft(telemetry_server: tuple[str, list[str]]) -> None:
    """In a fresh process without the variable the images and CI set."""
    url, received = telemetry_server
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and "_PYTHON_TELEMETRY" not in k}
    env["QSHARP_PYTHON_AI_URL"] = url

    def run(code: str) -> None:
        subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=120)

    run(
        "from qcompass_core import AzureMicrosoftEstimatorAdapter, LogicalCounts\n"
        "AzureMicrosoftEstimatorAdapter().run(LogicalCounts(8, toffoli_count=64))\n"
        "from qcompass_core.m12_resource_estimator.azure_qre import telemetry_enabled\n"
        "assert not telemetry_enabled()\n"
    )
    assert received == []
    # The check can fail: this is what the library does by itself.
    run("import qdk.qre")
    assert received and "qdk" in received[0]


# ── The closed form ──────────────────────────────────────────────────


@pytest.mark.parametrize("change", [
    {"error_budget": 2.0}, {"error_budget": 0.0}, {"physical_error_rate": float("nan")}, {"physical_error_rate": 0.5},
])
def test_the_microsoft_estimator_is_not_asked_what_has_no_meaning(change: dict[str, float]) -> None:
    """A budget of 2 came back as a failure probability of 1.9, and from NaN the call never returned."""
    with pytest.raises(ResourceEstimationError, match="error (rate|budget) must be"):
        AzureMicrosoftEstimatorAdapter(**change).run(LogicalCounts(10, t_count=1000))


def test_the_closed_form_is_the_papers_arithmetic() -> None:
    """arXiv:2311.17388, section 4.4: 4 N x 2 d^2 with the smallest d for which 100 T p_L < budget."""
    found = closed_form(LogicalCounts(100, t_count=10**8), error_budget=1.0, t_rate_hz=1e6)
    assert found.operations == 10**10
    assert found.code_distance == 18  # 0.1 * 0.1^9.5 * 1e10 = 0.32; one less gives 1.0
    assert found.physical_qubits == 4 * 100 * 2 * 18**2
    assert found.failure_probability == pytest.approx(1e10 * 0.1 * 0.1**9.5)
    assert found.runtime_seconds == pytest.approx(100)  # at the paper's 1 MHz
    # Without a rate of the source's own: one T state per 18 cycles of 1 µs, and
    # two tiles a qubit plus the five factories that keep up with it.
    kept_up = closed_form(LogicalCounts(100, t_count=10**8), error_budget=1.0)
    assert kept_up.runtime_seconds == pytest.approx(1e8 * 18 * 1e-6)
    assert kept_up.physical_qubits == 2 * 100 * 2 * 18**2 + 5 * 30_700


def test_a_small_circuit_has_room_for_its_factories() -> None:
    found = closed_form(LogicalCounts(8, toffoli_count=64))
    assert found.factory is not None
    assert found.physical_qubits > found.factory_copies * found.factory.physical_qubits > 4 * 8 * 2 * found.code_distance**2


@pytest.mark.parametrize("change", [
    {"physical_error_rate": 0.01}, {"physical_error_rate": 0.0}, {"error_budget": 0.0}, {"error_budget": 2.0},
    {"code_distance": 0}, {"physical_error_rate": 0.0099}, {"t_rate_hz": 0.0},
])
def test_the_closed_form_refuses_what_its_formula_does_not_cover(change: dict[str, float]) -> None:
    with pytest.raises(ResourceEstimationError):
        closed_form(LogicalCounts(100, t_count=10**12), **change)  # type: ignore[arg-type]


def test_the_factory_is_good_enough_or_there_is_none() -> None:
    pick = surface_code.factory_for(10**9, physical_error_rate=1e-3, error_budget=0.01)
    assert pick is not None and pick.output_error * 1e9 <= 0.01
    assert surface_code.factory_for(10**18, physical_error_rate=1e-3, error_budget=0.01) is None
    assert surface_code.factory_for(10**9, physical_error_rate=5e-4, error_budget=0.01) is None


# arXiv:1905.06903, Table 1, column "Qubitcycles" (space-time cost for each output state), in the
# order of LITINSKI_TABLE_1. The code does not use this column.
_QUBITCYCLES = (
    14_600, 20_700, 62_000, 371_000, 1_260_000, 197_000, 1_410_000, 1_840_000, 2_540_000, 3_810_000, 9_370_000,
)


def test_every_factory_costs_what_the_paper_says_for_each_state() -> None:
    """The column "Cycles" is one distillation's. A 20-to-4 factory has four states by then."""
    for factory, printed in zip(surface_code.LITINSKI_TABLE_1, _QUBITCYCLES, strict=True):
        cost = factory.physical_qubits * factory.cycles / factory.states
        assert cost == pytest.approx(printed, rel=0.01), factory.name
        assert factory.states == (4 if "20-to-4" in factory.name else 1)


def test_factories_that_make_four_states_at_once_are_counted_once() -> None:
    found = closed_form(LogicalCounts(50, t_count=10**10), physical_error_rate=1e-4, error_budget=0.01)
    assert found.factory is not None and found.factory.name == "(15-to-1)^4_9,3,3 x (20-to-4)_15,7,9"
    # A state every 13 cycles; the factory makes four in 90.3, so one in 22.6.
    assert (found.code_distance, found.factory_copies) == (13, 2)
    # Two tiles a qubit and two factories are less than the rule's four tiles.
    assert found.physical_qubits == 4 * 50 * 2 * 13**2 == 67_600


# ── The integrals of a molecule ──────────────────────────────────────


def _random_integrals(n: int, seed: int, sparse: float) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    one = rng.normal(size=(n, n))
    one = one + one.T
    factors = rng.normal(size=(2 * n * n, n, n))
    factors = factors + factors.transpose(0, 2, 1)
    two = np.einsum("xpq,xrs->pqrs", factors, factors)
    if sparse:
        keep = rng.random((n, n, n, n)) > sparse
        for order in ((1, 0, 2, 3), (0, 1, 3, 2), (2, 3, 0, 1)):
            keep = keep & keep.transpose(order)
        two = two * keep
    return one, two


@pytest.mark.parametrize("sparse", [0.0, 0.3])
@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_pauli_strings_are_counted_as_openfermion_makes_them(n: int, sparse: float) -> None:
    from openfermion import InteractionOperator, jordan_wigner
    from openfermion.chem.molecular_data import spinorb_from_spatial

    one, two = _random_integrals(n, seed=n, sparse=sparse)
    spin_one, spin_two = spinorb_from_spatial(one, two.transpose(0, 2, 3, 1))
    qubits = jordan_wigner(InteractionOperator(0.0, spin_one, spin_two / 2))
    qubits.compress(1e-10)
    strings = {string: abs(c) for string, c in qubits.terms.items() if string}
    found = electronic.pauli_statistics(one, two)
    assert found.strings == len(strings)
    assert found.one_norm == pytest.approx(sum(strings.values()))
    assert found.largest == pytest.approx(max(strings.values()))
    assert found.cnot_per_step == sum(2 * (len(string) - 1) for string in strings)


def _dump(atom: str, basis: str) -> FCIDUMP:
    pytest.importorskip("pyscf")
    from pyscf import ao2mo, gto, scf

    molecule = gto.M(atom=atom, basis=basis, verbose=0)
    solved = scf.RHF(molecule).run()
    orbitals = solved.mo_coeff
    n = orbitals.shape[1]
    one = orbitals.T @ solved.get_hcore() @ orbitals
    two = ao2mo.restore(1, ao2mo.kernel(molecule, orbitals), n)
    lines = [
        (float(two[p, q, r, s]), p + 1, q + 1, r + 1, s + 1)
        for p in range(n) for q in range(p + 1) for r in range(p + 1) for s in range(r + 1)
        if (p, q) >= (r, s)
    ]
    lines += [(float(one[p, q]), p + 1, q + 1, 0, 0) for p in range(n) for q in range(p + 1)]
    lines += [(-1.0, p + 1, 0, 0, 0) for p in range(n)]  # orbital energies, as Molpro writes them
    return FCIDUMP(norb=n, nelec=molecule.nelectron, ms2=0, integrals=lines)


H2_6_31G = "H 0 0 0; H 0 0 1.0"


def test_h2_has_the_numbers_tfermion_stored_for_it() -> None:
    """``parameters/h2_6-31G_100`` at the pinned commit; its H2 is 1 angstrom long."""
    found = electronic.pauli_statistics(*electronic.integrals(_dump(H2_6_31G, "6-31g")))
    assert found.spin_orbitals == 8
    assert found.strings == 184
    assert found.one_norm == pytest.approx(11.287673393500302, rel=1e-9)
    assert found.largest == pytest.approx(0.9080397517631483, rel=1e-9)


@pytest.mark.parametrize(("change", "message"), [
    ({"norb": 101}, "at most 100"),
    ({"integrals": [(1.0, 3, 1, 0, 0)]}, "refers to orbital 3"),
])
def test_integrals_that_do_not_fit_are_refused(change: dict[str, object], message: str) -> None:
    dump = FCIDUMP(norb=2, nelec=2, ms2=0, integrals=[(1.0, 1, 1, 0, 0)]).model_copy(update=change)
    with pytest.raises(ResourceEstimationError, match=message):
        electronic.integrals(dump)


# ── TFermion ─────────────────────────────────────────────────────────

# N, lambda, Lambda, Gamma, lambda of the low-rank form, rank, terms from
# parameters/<molecule>_6-31G_100, and the T gates of results/results_100.csv for
# qdrift, rand_ham, taylor_naive and sparsity_low_rank, all at the pinned commit
# (Apache-2.0, see NOTICE).
_TFERMION = {
    "h2": (
        (8, 11.287673393500302, 0.9080397517631483, 184, 95.16827742596774, 6, 248),
        (6.11e16, 2.97e17, 4.25e13, 8.70e09),
    ),
    "hydrofluoric acid": (
        (22, 148.6603622291415, 14.164512241868595, 8757, 2067.715046825024, 40, 10594),
        (1.18e19, 5.29e22, 1.85e17, 3.23e11),
    ),
    "water": (
        (26, 159.24439060079243, 10.538601931612265, 22795, 2396.366751897416, 57, 20854),
        (1.38e19, 2.38e23, 2.04e17, 4.12e11),
    ),
    "ammonia": (
        (30, 209.2901322081562, 7.3269521651750305, 72517, 3657.8177387775, 80, 38640),
        (2.41e19, 1.42e24, 2.70e17, 7.04e11),
    ),
    "methane": (
        (34, 266.9433397561242, 4.5883833207191556, 120195, 5053.132967830984, 150, 92106),
        (3.97e19, 1.97e24, 6.17e18, 1.29e12),
    ),
    "O2": (
        (36, 301.04370818168775, 10.819933332811319, 22542, 4215.105086912988, 148, 98530),
        (4.84e19, 2.41e23, 6.99e18, 1.11e12),
    ),
    "CO2": (
        (54, 654.9494597400285, 10.365805422785773, 183017, 10994.68934496034, 288, 435118),
        (2.34e20, 1.56e25, 1.52e19, 4.43e12),
    ),
    "NaCl": (
        (52, 830.9260299485047, 61.779934238822875, 313726, 11589.530471092658, 139, 195290),
        (3.97e20, 7.15e26, 1.99e19, 3.58e12),
    ),
}


def _tfermion_costs(molecule: str) -> list[tuple[float, float, float]]:
    """(stored, median over the starting points TFermion draws, cheapest) for each method."""
    (n, one_norm, largest, strings, low_rank_norm, rank, terms), stored = _TFERMION[molecule]
    f = tfermion_formulas
    costs = (
        (3, lambda e: f.qdrift(e, one_norm)),
        (3, lambda e: f.rand_ham(e, largest, strings)),
        (3, lambda e: f.taylor_naive(e, one_norm, strings, n)),
        (2, lambda e: f.sparsity_low_rank(e, n, low_rank_norm, rank, terms)),
    )
    found = []
    for printed, (parts, cost) in zip(stored, costs, strict=True):
        rng = np.random.default_rng(20261222)
        median = float(np.median([cost(f.random_split(parts, rng)) for _ in range(1000)]))
        found.append((printed, median, f.cheapest_split(cost, parts)[0]))
    return found


@pytest.mark.parametrize("molecule", _TFERMION)
def test_the_adapted_formulas_give_tfermions_stored_results(molecule: str) -> None:
    """All four methods, eight molecules: within 6 % of the table in TFermion's repository.

    Its table is the median over random starting points of its error split, so
    this is too. The split used here is 2.5 to 9 times cheaper.
    """
    for stored, median, cheapest in _tfermion_costs(molecule):
        assert median == pytest.approx(stored, rel=0.06)
        assert 0.1 * stored < cheapest < 0.45 * stored


def test_the_error_budget_is_divided_and_not_exceeded() -> None:
    cost, split = tfermion_formulas.cheapest_split(lambda e: tfermion_formulas.qdrift(e, 10.0), 3)
    assert sum(split) == pytest.approx(tfermion_formulas.ACCURACY_HA)
    rng = np.random.default_rng(1)
    for _ in range(200):
        weights = rng.dirichlet(np.ones(3)) * tfermion_formulas.ACCURACY_HA
        assert cost <= tfermion_formulas.qdrift([float(w) for w in weights], 10.0) * (1 + 1e-9)


def test_tfermion_estimates_the_integrals_of_a_molecule() -> None:
    dump = _dump(H2_6_31G, "6-31g")
    counted = {}
    for method in tfermion.METHODS:
        est = TFermionAdapter(method=method).estimate(_manifest(), dump)
        counted[method] = est.t_count
        assert est.estimator == "tfermion"
        assert est.logical_qubits == 8
        assert method in est.notes and "32ef119" in est.notes and "without the algorithm's ancillas" in est.notes
    assert min(counted, key=counted.__getitem__) == "sparsity_low_rank"
    # With the stored one-norm this is the test above; here it comes from the integrals.
    assert counted["qdrift"] == pytest.approx(
        tfermion_formulas.cheapest_split(lambda e: tfermion_formulas.qdrift(e, 11.287673393500302), 3)[0], rel=1e-6,
    )


def test_the_smallest_molecule_has_an_estimate_by_every_method() -> None:
    """Two orbitals: fewer terms than the width of one lookup, where a register is still one register."""
    dump = _dump("H 0 0 0; H 0 0 0.74", "sto-3g")
    for method in tfermion.METHODS:
        assert TFermionAdapter(method=method).estimate(_manifest(), dump).t_count > 10**8


def test_the_low_rank_form_is_the_one_tfermion_truncates() -> None:
    """TFermion keeps 6 of H2's 10 factors and stores 95.168; the four it drops weigh 0.681."""
    one, two = electronic.integrals(_dump(H2_6_31G, "6-31g"))
    rank, one_norm, _ = tfermion.low_rank_statistics(one, two)
    assert rank == 10
    assert one_norm == pytest.approx(95.16827742596774 + 0.6813782, abs=1e-6)


def test_tfermion_adapter_raises_when_unavailable() -> None:
    """Without integrals there is nothing to count."""
    with pytest.raises(ResourceEstimationError):
        TFermionAdapter().estimate(_manifest(), payload=None)
    with pytest.raises(ResourceEstimationError, match="is not available"):
        TFermionAdapter(method="interaction_picture")  # type: ignore[arg-type]
    empty = FCIDUMP(norb=2, nelec=2, ms2=0)
    with pytest.raises(ResourceEstimationError, match="no integrals"):
        TFermionAdapter().estimate(_manifest(), empty)


# ── QREChem ──────────────────────────────────────────────────────────


def test_qrechem_estimates_the_integrals_of_a_molecule() -> None:
    est = QREChemAdapter().estimate(_manifest(), _dump(H2_6_31G, "6-31g"))
    assert est.estimator == "qrechem"
    # 184 strings a step, 8^2.5 = 181 steps, 14 ancillas.
    assert est.rotation_count == 184 * 181 * 14
    assert est.t_count == round(est.rotation_count * 368.7682342)
    assert est.logical_qubits == 8 + 14
    assert est.depth == (184 // 8 + 1328) * 181 * 14
    assert est.runtime_seconds == pytest.approx(est.depth * 450e-9)
    for said in ("72cbcec", "not by the Q# sample", "gap not given", "data qubits only"):
        assert said in est.notes


def test_the_gap_matters_only_below_12_5_mha() -> None:
    f = qrechem_formulas
    assert f.compute_t_trot(None) == f.compute_t_trot(0.0125) == f.compute_t_trot(5.0) == 14
    assert f.compute_t_trot(0.0124) == 15
    assert f.compute_t_trot(1e-4) > 20
    assert "gap 5 mHa" in QREChemAdapter(gap_ha=0.005).estimate(_manifest(), _dump("H 0 0 0; H 0 0 1.0", "sto-3g")).notes
    with pytest.raises(ResourceEstimationError, match="above zero"):
        QREChemAdapter(gap_ha=0.0)


def test_the_required_error_rate_survives_long_circuits() -> None:
    """``1 - 0.99**(1/depth)`` as the script writes it is zero from 1e14 gates on."""
    f = qrechem_formulas
    assert f.compute_required_error_rate(1000) == pytest.approx(1 - 0.99 ** (1 / 1000), rel=1e-10)
    assert 1 - 0.99 ** (1 / 10**17) == 0.0
    assert f.compute_required_error_rate(10**17) == pytest.approx(1.005e-19, rel=1e-3)
    assert f.compute_code_distance(f.compute_required_error_rate(10**17)) == 47


def test_the_papers_femoco_table_fits_the_scripts_exponent() -> None:
    """arXiv:2404.16351, Table I: 3.73e16 T gates for the 76-orbital FeMoco of Li et al.

    The script has N^2.5 Trotter steps, the paper's text N^(3/2). With the
    text's exponent the printed number needs more rotations in a step than a
    Hamiltonian of 76 orbitals can have Pauli strings, so the script's is used.
    """
    spin_orbitals, spatial = 152, 76
    most_strings = 2 * spatial**2 + spatial**4 + 2 * (spatial * (spatial - 1) // 2) ** 2
    rotations = 3.73e16 / 368.7682342 / 14
    assert rotations / spin_orbitals**2.5 < most_strings < rotations / spin_orbitals**1.5


def test_qrechem_adapter_raises_when_unavailable() -> None:
    """Without integrals there is nothing to count."""
    with pytest.raises(ResourceEstimationError):
        QREChemAdapter().estimate(_manifest(), payload=None)
    with pytest.raises(ResourceEstimationError, match="no integrals"):
        QREChemAdapter().estimate(_manifest(), FCIDUMP(norb=2, nelec=2, ms2=0))


# ── Vendored code (R11) ──────────────────────────────────────────────


@pytest.mark.parametrize(("name", "repository"), [
    ("qrechem", "github.com/Argonne-QIS/QREChem"), ("tfermion", "github.com/PabloAMC/TFermion"),
])
def test_adapted_code_has_its_licence_its_commit_and_a_notice(name: str, repository: str) -> None:
    folder = Path(electronic.__file__).parent / "_vendor" / name
    commit = __import__(f"qcompass_core.m12_resource_estimator._vendor.{name}", fromlist=["COMMIT"]).COMMIT
    assert len(commit) == 40
    assert "Apache License" in (folder / "LICENSE").read_text(encoding="utf-8")
    source = (folder / "formulas.py").read_text(encoding="utf-8")
    assert commit in source and repository in source and "Changed by the QCompass authors" in source
    notice = Path(__file__).resolve().parents[3] / "NOTICE"
    assert commit in notice.read_text(encoding="utf-8") and repository in notice.read_text(encoding="utf-8")
