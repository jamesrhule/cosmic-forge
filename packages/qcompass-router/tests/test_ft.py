"""qcompass_router.ft tests (PROMPT 9 v2 §C; P2-05).

The done-when check of P2-05 is ``test_the_plans_reproduce_the_pinned_vectors``
together with the tests that compare the templates with what the papers print.
"""

from __future__ import annotations

import math
from importlib.util import find_spec
from typing import Any

import pytest
from qcompass_core import LogicalCounts, ResourceEstimationError

from qcompass_router.ft import (
    PINNED_TEST_VECTORS,
    FaultTolerantPlan,
    azure_re_pin_for,
    surface_code_compile,
)

PHYSICAL = ("physical_qubits", "wallclock_s", "magic_state_factory", "code_distance")


class _StubCircuit:
    def __init__(self, n: int, ops: dict[str, int]) -> None:
        self.num_qubits = n
        self._ops = ops

    def count_ops(self) -> dict[str, int]:
        return dict(self._ops)


def _as_printed(value: float, printed: str) -> bool:
    """Whether ``value`` rounds to a number as a paper prints it (``3.2e10``, ``2196``)."""
    if "e" not in printed:
        return round(value) == int(printed)
    digits = len(printed.split("e")[0].replace(".", "")) - 1
    return float(f"{value:.{digits}e}") == float(printed)


def _template(name: str) -> Any:
    if name.startswith("femoco"):
        pytest.importorskip("qfull_chem.femoco_ft")
        from qfull_chem.femoco_ft import FemocoQPETemplate
        return FemocoQPETemplate() if name.endswith("152") else FemocoQPETemplate.reiher()
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import Schwinger1DFTTemplate, SchwingerFTTemplate
    return Schwinger1DFTTemplate() if "1plus1d" in name else SchwingerFTTemplate()


def _emit(name: str, tmp_path: Any, engine: str) -> tuple[Any, FaultTolerantPlan]:
    template = _template(name)
    if name.startswith("femoco"):
        from qfull_chem.femoco_ft import emit_femoco_qpe_template
        return emit_femoco_qpe_template(template, qir_dir=tmp_path, engine=engine)
    from qfull_hep.ft import emit_schwinger_ft_qpe_template
    return emit_schwinger_ft_qpe_template(template, qir_dir=tmp_path, engine=engine)


# ── Done when: the plans reproduce PINNED_TEST_VECTORS ───────────────


@pytest.mark.parametrize("engine", ["auto", "closed_form_litinski"])
@pytest.mark.parametrize("name", PINNED_TEST_VECTORS)
def test_the_plans_reproduce_the_pinned_vectors(name: str, engine: str, tmp_path) -> None:
    pin = PINNED_TEST_VECTORS[name]
    # Looked for, not imported: qdk reports to Microsoft when it is imported
    # before the adapter has switched that off.
    if engine == "auto" and pin["provider"] == "microsoft" and find_spec("qdk") is None:
        pytest.skip("needs qcompass-router[ft]")
    qir_path, plan = _emit(name, tmp_path, engine)
    for key in ("logical_qubits", "toffoli_count", "t_count", "physical_error_rate", "error_budget"):
        assert getattr(plan, key) == pin[key], key
    expected = pin if engine == "auto" else pin[engine]
    assert plan.provider == (pin["provider"] if engine == "auto" else engine)
    for key in PHYSICAL:
        want = expected[key]
        assert getattr(plan, key) == (pytest.approx(want, rel=1e-9) if isinstance(want, float) else want), key
    assert plan.logical_error_rate is not None and 0 < plan.logical_error_rate <= plan.error_budget
    assert plan.qir_path == str(qir_path)


@pytest.mark.parametrize("name", PINNED_TEST_VECTORS)
def test_the_counts_are_computed_and_round_to_what_the_paper_prints(name: str) -> None:
    """The counts come from the formulas, never from the pin: another input gives another count."""
    published = PINNED_TEST_VECTORS[name]["published"]
    counts = _template(name).counts()
    if "logical_qubits" in published:
        assert _as_printed(counts.logical_qubits, published["logical_qubits"])
    if "toffoli_count" in published:
        assert _as_printed(counts.toffoli_count, published["toffoli_count"])
    if name == "schwinger_3plus1d_l10":
        # Recorded, not reproduced to the printed digits: 7.48e17 against 7.35e17.
        assert counts.t_count / float(published["t_count"]) == pytest.approx(1.018, abs=0.001)
    elif "t_count" in published:
        assert _as_printed(counts.t_count, published["t_count"])


# arXiv:2311.17388, Table 2: T gates for w t = 1, 10 and 100.
_SCHWINGER_TABLE_2 = {
    16: (9.11e9, 7.77e10, 8.25e11),
    32: (3.00e10, 3.25e11, 3.83e12),
    64: (1.88e11, 2.19e12, 2.54e13),
    128: (1.60e12, 1.72e13, 1.97e14),
    256: (1.41e13, 1.61e14, 1.82e15),
}


def test_the_schwinger_formulas_give_the_papers_table() -> None:
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import Schwinger1DFTTemplate
    for sites, row in _SCHWINGER_TABLE_2.items():
        for time, printed in zip((1, 10, 100), row, strict=True):
            counts = Schwinger1DFTTemplate(sites=sites, hopping_time=time).counts()
            assert counts.t_count == pytest.approx(printed, rel=0.01), (sites, time)


# arXiv:2311.17388, Fig. 5, w t = 10: physical qubits at p = 1e-3 and 1e-4. Read
# from the drawing commands of the figure's PDF in the arXiv source (v3), whose
# coordinates give four digits.
_SCHWINGER_FIG_5 = {
    1e-3: {
        10: 2.582e5, 16: 2.835e5, 18: 3.686e5, 31: 4.650e5, 32: 4.700e5, 33: 5.250e5, 48: 6.500e5, 49: 7.139e5,
        64: 8.761e5, 71: 1.050e6, 100: 1.388e6, 106: 1.568e6, 128: 1.844e6, 150: 2.301e6, 217: 3.427e6, 257: 4.032e6,
        309: 4.781e6,
    },
    1e-4: {
        10: 5.905e4, 16: 6.486e4, 18: 9.216e4, 32: 1.083e5, 33: 1.210e5, 48: 1.498e5, 49: 1.785e5, 64: 2.190e5,
        105: 3.353e5, 106: 3.920e5, 128: 4.610e5, 195: 6.774e5, 216: 7.432e5, 217: 8.568e5, 256: 9.972e5, 309: 1.195e6,
    },
}


def test_the_closed_form_gives_the_papers_figure_of_physical_qubits() -> None:
    """With the paper's rule (an expected number of logical errors below one)."""
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import Schwinger1DFTTemplate
    for p, points in _SCHWINGER_FIG_5.items():
        for sites, read in points.items():
            plan = surface_code_compile(
                Schwinger1DFTTemplate(sites=sites).counts(), engine="closed_form_litinski",
                physical_error_rate=p, target_logical_error_rate=1.0, t_rate_hz=1e6,
            )
            assert plan.physical_qubits == pytest.approx(read, rel=1e-3), (p, sites)
    # "N = 64 ... is about 9e5 (or 2e5)", the text next to the figure.
    assert _as_printed(_SCHWINGER_FIG_5[1e-3][64], "9e5") and _as_printed(_SCHWINGER_FIG_5[1e-4][64], "2e5")


def test_the_closed_form_gives_the_papers_runtime_and_pinned_qubits() -> None:
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import Schwinger1DFTTemplate
    published = PINNED_TEST_VECTORS["schwinger_1plus1d_n128"]["published"]
    for p in ("1e-3", "1e-4"):
        plan = surface_code_compile(
            Schwinger1DFTTemplate().counts(), physical_error_rate=float(p), target_logical_error_rate=1.0, t_rate_hz=1e6,
        )
        assert plan.provider == "closed_form_litinski"
        assert _as_printed(plan.physical_qubits, published[f"physical_qubits_at_{p}"])
        assert _as_printed(plan.wallclock_s / 86_400, published["runtime_days_at_1_mhz"])
    # What that rate would take is said, not hidden.
    assert "more than this rule leaves for them" in plan.notes


def test_the_lattice_qed_formulas_give_the_papers_examples() -> None:
    """arXiv:2107.12769, p. 7: both U(1) examples whose time is given as a number."""
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import SchwingerFTTemplate
    couplings = [(m, g) for m in (0.1, 1.0, 10.0) for g in (0.1, 1.0, 10.0)]
    for side, time, t_gates, qubits in ((10, 1.0, 7.35e17, "7.3e4"), (100, 10.0, 7.19e23, "7.3e7")):
        scan = [
            SchwingerFTTemplate(sites_per_side=side, evolution_time=time, mass=m, coupling=g).counts()
            for m, g in couplings
        ]
        largest = max(scan, key=lambda c: c.t_count)
        assert _as_printed(largest.logical_qubits, qubits)
        assert largest.t_count == pytest.approx(t_gates, rel=0.025)
    # The template's defaults are the largest of the scan.
    assert max(
        SchwingerFTTemplate(mass=m, coupling=g).counts().t_count for m, g in couplings
    ) == SchwingerFTTemplate().counts().t_count


def test_the_papers_floorplan_for_femoco_adds_up() -> None:
    """arXiv:2011.03494, Fig. 10 and text: 1908 tiles at distance 31, four CCZ factories at 25 kHz.

    The published "four million qubits, under four days" is a layout that keeps
    under 700 qubits at a time. It is the source's, not an engine's here.
    """
    published = PINNED_TEST_VECTORS["femoco_thc_active_108"]["published"]
    assert _as_printed(1908 * 2 * 32**2, published["physical_qubits"])
    seconds_per_toffoli = 5 * 31 * 1e-6 / 4
    assert 1 / seconds_per_toffoli == pytest.approx(25_000, rel=0.04)
    assert 3.0 <= 483_000 * 13_880 * seconds_per_toffoli / 86_400 < 4


# ── The vectors themselves ───────────────────────────────────────────


def test_pinned_test_vectors_present() -> None:
    assert "femoco_thc_active_152" in PINNED_TEST_VECTORS
    assert "schwinger_3plus1d_l10" in PINNED_TEST_VECTORS
    assert "schwinger_1plus1d_n128" in PINNED_TEST_VECTORS
    for vec in PINNED_TEST_VECTORS.values():
        for key in (
            "logical_qubits", "physical_qubits", "wallclock_s",
            "toffoli_count", "magic_state_factory", "code_distance",
        ):
            assert key in vec


def test_every_pinned_number_says_where_it_is_from() -> None:
    """Until 2026-12-22 the pins named papers that do not contain them."""
    for name, vec in PINNED_TEST_VECTORS.items():
        assert vec["published"]["source"].startswith("arXiv:"), name
        assert vec["published"]["where"], name
        assert "logical" in vec["computed_by"] and vec["provider"] in vec["computed_by"], name
        assert "closed_form_litinski" in vec["computed_by"], name


def test_azure_re_pin_for_picks_closest_vector() -> None:
    pin = azure_re_pin_for(2196, 4 * 31_938_980_976)
    assert pin is not None
    assert pin["logical_qubits"] == 2196
    small = azure_re_pin_for(300, 10**13)
    assert small is not None
    assert small["logical_qubits"] == 294
    small["published"].clear()
    assert PINNED_TEST_VECTORS["schwinger_1plus1d_n128"]["published"], "the caller got the pin itself, not a copy"


# ── surface_code_compile ─────────────────────────────────────────────


def test_surface_code_compile_returns_plan_for_femoco_shape() -> None:
    plan = surface_code_compile(
        _StubCircuit(152, {"ccx": 900_000, "t": 1_500_000}),
        code_distance=17,
    )
    assert isinstance(plan, FaultTolerantPlan)
    assert plan.logical_qubits == 152
    assert plan.physical_qubits >= plan.logical_qubits
    assert plan.toffoli_count == 900_000
    assert plan.t_count == 1_500_000
    assert plan.code_distance == 17
    # Distance 17 is too short for a 1 % budget here, so the Microsoft estimator
    # finds nothing and the closed form says how likely the run is to fail.
    assert plan.provider == "closed_form_litinski"
    assert plan.logical_error_rate == pytest.approx(0.051)
    assert plan.magic_state_factory.startswith("(15-to-1)")
    assert plan.wallclock_s > 0.0


def test_surface_code_compile_rejects_zero_qubit_circuit() -> None:
    with pytest.raises(ValueError, match="num_qubits"):
        surface_code_compile(_StubCircuit(0, {}))


def test_the_plan_says_why_the_microsoft_estimator_did_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def absent() -> None:
        raise ResourceEstimationError("The Microsoft Quantum Resource Estimator is not installed.")

    monkeypatch.setattr("qcompass_core.m12_resource_estimator.azure_qre._load", absent)
    circuit = _StubCircuit(100, {"ccx": 10**6})
    plan = surface_code_compile(circuit)
    assert plan.provider == "closed_form_litinski"
    assert "is not installed" in plan.notes
    with pytest.raises(ResourceEstimationError, match="not installed"):
        surface_code_compile(circuit, engine="microsoft")


def test_the_code_distance_follows_from_the_error_budget() -> None:
    circuit = _StubCircuit(100, {"t": 10**8})
    plans = [
        surface_code_compile(circuit, engine="closed_form_litinski", target_logical_error_rate=budget)
        for budget in (1.0, 1e-2, 1e-6)
    ]
    distances = [p.code_distance or 0 for p in plans]
    assert distances == sorted(set(distances))
    for plan, budget in zip(plans, (1.0, 1e-2, 1e-6), strict=True):
        assert plan.logical_error_rate is not None and plan.logical_error_rate < budget
        # One step shorter would not do.
        shorter = surface_code_compile(circuit, plan.code_distance - 1, engine="closed_form_litinski")
        assert shorter.logical_error_rate is not None and shorter.logical_error_rate >= budget


def test_a_label_of_the_caller_never_replaces_the_engine() -> None:
    plan = surface_code_compile(_StubCircuit(8, {"t": 64}), provider_hint="azure_re", engine="closed_form_litinski")
    assert plan.provider == "closed_form_litinski"
    assert plan.breakdown["provider_hint"] == "azure_re"


def test_rotations_cost_t_gates_and_unknown_gates_are_named() -> None:
    plain = surface_code_compile(_StubCircuit(10, {"t": 1000, "cx": 5000}), engine="closed_form_litinski")
    rotated = surface_code_compile(
        _StubCircuit(10, {"t": 1000, "cx": 5000, "rz": 1000, "cp": 10, "mystery": 3}), engine="closed_form_litinski",
    )
    assert rotated.breakdown["rotation_count"] == 1030
    assert rotated.breakdown["t_states"] > 10 * plain.breakdown["t_states"]
    assert rotated.breakdown["uncounted_ops"] == ["mystery"] and "mystery" in rotated.notes
    assert "uncounted_ops" not in plain.breakdown


def test_a_circuit_that_lists_no_gates_is_not_passed_off_as_counted() -> None:
    class Opaque:
        num_qubits = 5

    plan = surface_code_compile(Opaque())
    assert "does not list its gates" in plan.notes
    assert plan.magic_state_factory == "none needed"


def test_a_count_brought_by_the_caller_is_labelled() -> None:
    pytest.importorskip("qfull_chem.femoco_ft")
    from qfull_chem.femoco_ft import FemocoQPETemplate
    assert "not computed" in FemocoQPETemplate(logical_qubits=100, toffoli_count=10**9).counts().source
    half = FemocoQPETemplate(toffoli_count=10**9).counts()
    assert half == LogicalCounts(2196, toffoli_count=10**9, source=half.source)
    assert "toffoli_count given by the caller" in half.source


def test_a_rank_the_formula_does_not_cover_does_not_end_the_process() -> None:
    """OpenFermion calls ``sys.exit`` there."""
    pytest.importorskip("qfull_chem.femoco_ft")
    from qfull_chem.femoco_ft import FemocoQPETemplate
    with pytest.raises(ValueError, match="does not hold"):
        FemocoQPETemplate(active_orbitals=4, thc_rank=2).counts()
    with pytest.raises(ValueError, match="positive inputs"):
        FemocoQPETemplate(lambda_ha=0.0).counts()


def test_plan_envelope_round_trip() -> None:
    plan = surface_code_compile(_StubCircuit(8, {"ccx": 64}))
    env = plan.to_envelope()
    for key in (
        "logical_qubits", "physical_qubits", "wallclock_s",
        "toffoli_count", "magic_state_factory", "provider",
    ):
        assert key in env
    assert env["physical_error_rate"] == 1e-3 and env["error_budget"] == 0.01


def test_a_plan_made_by_hand_claims_no_engine_and_no_error_rate() -> None:
    plan = FaultTolerantPlan(1, 1, 1.0, 1, "none")
    assert plan.provider == "unspecified"
    assert plan.logical_error_rate is None and plan.code_distance is None


# ── The templates ────────────────────────────────────────────────────


def test_femoco_template_emits_qir_and_plan(tmp_path) -> None:
    pytest.importorskip("qfull_chem.femoco_ft")
    from qfull_chem.femoco_ft import emit_femoco_qpe_template
    qir_path, plan = emit_femoco_qpe_template(qir_dir=tmp_path)
    assert qir_path.exists()
    text = qir_path.read_text()
    assert "FeMoco" in text
    assert text.startswith("; PLACEHOLDER, not a circuit")
    assert plan.toffoli_count == 31_938_980_976
    assert plan.qir_path == str(qir_path)
    pin = PINNED_TEST_VECTORS["femoco_thc_active_152"]
    assert plan.logical_qubits == pin["logical_qubits"]
    assert plan.toffoli_count == pin["toffoli_count"]
    # 1,887,312 steps of the walk: ceil(pi * 1201.5 / 0.002).
    assert plan.breakdown["qpe_steps"] == math.ceil(math.pi * 1201.5 / 0.002) == 1_887_312
    assert plan.breakdown["qpe_bits"] == 21


def test_schwinger_template_emits_qir_and_plan(tmp_path) -> None:
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import emit_schwinger_ft_qpe_template
    qir_path, plan = emit_schwinger_ft_qpe_template(qir_dir=tmp_path)
    assert qir_path.exists()
    assert qir_path.read_text().startswith("; PLACEHOLDER, not a circuit")
    assert plan.t_count == 748_278_180_330_138_086
    assert plan.code_distance == 41
    assert plan.breakdown["scaling_dim"] == "3+1D"
    pin = PINNED_TEST_VECTORS["schwinger_3plus1d_l10"]
    assert plan.logical_qubits == pin["logical_qubits"]
    assert plan.t_count == pin["t_count"]
    assert "whether they can be made" in plan.notes


def test_femoco_template_execute_raises() -> None:
    pytest.importorskip("qfull_chem.femoco_ft")
    from qfull_chem.femoco_ft import FemocoQPETemplate
    with pytest.raises(NotImplementedError, match="dormant"):
        FemocoQPETemplate().execute()


def test_schwinger_template_execute_raises() -> None:
    pytest.importorskip("qfull_hep.ft")
    from qfull_hep.ft import Schwinger1DFTTemplate, SchwingerFTTemplate
    for template in (SchwingerFTTemplate(), Schwinger1DFTTemplate()):
        with pytest.raises(NotImplementedError, match="dormant"):
            template.execute()
