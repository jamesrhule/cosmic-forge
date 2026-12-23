"""Gate 0 review: 6A/6B router APIs restored on the unified router."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

import qcompass_router
from qcompass_router import PricingEngine, ProjectBudget, Router, UserBudget
from qcompass_router.transforms import aqc_tensor, cutting, mpf, obp, tket


def test_project_budget_accepts_6b_member_user_ids_and_defaults() -> None:
    b = ProjectBudget(project_id="p", member_user_ids=["u1", "u2"], spent_usd=3.0, monthly_cap_usd=10.0)
    assert b.members == ["u1", "u2"]
    assert b.member_user_ids == ["u1", "u2"]
    assert b.remaining_usd == 7.0
    assert ProjectBudget(project_id="p").monthly_cap_usd == 0.0
    assert ProjectBudget(project_id="p", members=["a"]).member_user_ids == ["a"]
    with pytest.raises(ValueError):
        ProjectBudget(project_id="p", unknown_field=1)


def test_user_budget_6a_defaults() -> None:
    u = UserBudget(user_id="u")
    assert u.monthly_cap_usd == 0.0
    assert u.remaining_usd == 0.0
    assert UserBudget(user_id="u", period_start=None).period_start is None


def test_router_default_pricing_engine_and_property(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_PRICING_CACHE", str(tmp_path))
    r = Router(providers=[])
    assert isinstance(r.pricing, PricingEngine)
    assert r.free_tier_ledger is r.pricing.ledger
    engine = PricingEngine(cache_dir=tmp_path)
    assert Router(providers=[], pricing=engine).pricing is engine


def test_router_seed_path_accepts_only_package_seed(tmp_path: Path) -> None:
    from importlib import resources

    seed = Path(str(resources.files("qcompass_router.fixtures").joinpath("pricing_seed.yaml")))
    Router(providers=[], seed_path=seed)
    other = tmp_path / "seed.yaml"
    other.write_text("providers: {}\n")
    with pytest.raises(ValueError, match="package pricing seed"):
        Router(providers=[], seed_path=other)


def test_top_level_apply_transforms_export() -> None:
    assert "apply_transforms" in qcompass_router.__all__
    assert qcompass_router.apply_transforms is qcompass_router.transforms.apply_transforms


def _spied(monkeypatch: pytest.MonkeyPatch, target: str) -> dict[str, Any]:
    """The keywords the add-on's own function gets; it still runs."""
    seen: dict[str, Any] = {}
    module, name = target.rsplit(".", 1)
    real = getattr(importlib.import_module(module), name)

    def _spy(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(target, _spy)
    return seen


def _trotter(steps: int) -> Any:
    """Three qubits; every angle is a step's share of the whole."""
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(3)
    circuit.h(range(3))
    for _ in range(steps):
        circuit.rx(0.4 / steps, range(3))
        circuit.rzz(0.8 / steps, 0, 1)
        circuit.rzz(0.8 / steps, 1, 2)
        circuit.rx(0.4 / steps, range(3))
    return circuit


@pytest.mark.parametrize(("mod", "target", "own", "given", "arrives"), [
    (cutting, "qiskit_addon_cutting.automated_cut_finding.OptimizationParameters",
     {"max_subcircuit_width": 2}, {"max_backjumps": 77, "seed": 5}, {"max_backjumps": 77, "seed": 5}),
    (cutting, "qiskit_addon_cutting.automated_cut_finding.OptimizationParameters",
     {"max_subcircuit_width": 2}, {"max_sampling_overhead": 400.0}, {"max_gamma": 20.0}),
    (obp, "qiskit_addon_obp.backpropagate", {}, {"max_seconds": 30}, {"max_seconds": 30}),
    (mpf, "qiskit_addon_mpf.static.setup_static_lse",
     {"family": _trotter, "steps": 6}, {"order": 4, "symmetric": False}, {"order": 4, "symmetric": False}),
    (mpf, "qiskit_addon_mpf.costs.setup_sum_of_squares_problem",
     {"family": _trotter, "steps": 6}, {"max_l1_norm": 3.0}, {"max_l1_norm": 3.0}),
    (tket, "pytket.passes.FullPeepholeOptimise", {}, {"allow_swaps": True}, {"allow_swaps": True}),
])
def test_module_apply_forwards_kwargs_to_addon(
    monkeypatch: pytest.MonkeyPatch, mod: Any, target: str, own: dict[str, Any], given: dict[str, Any],
    arrives: dict[str, Any],
) -> None:
    """6B: what a caller passes reaches the add-on, and the record says what it was."""
    seen = _spied(monkeypatch, target)
    _, record = mod.apply(_trotter(6 if mod is mpf else 1), observables=["IZZ"], **own, **given)
    assert seen.items() >= arrives.items(), record.notes
    assert record.parameters.items() >= given.items()
    assert "failed" not in record.notes


@pytest.mark.parametrize(("mod", "option"), [
    (cutting, "max_subcircuit_width"), (obp, "threshold"), (mpf, "trotter_steps"), (aqc_tensor, "target_fidelity"),
])
def test_module_apply_forwards_named_parameters_like_6b(mod: Any, option: str) -> None:
    """A named parameter changes what the add-on does, not only what the record says."""
    from qcompass_router.transforms import Program

    values = {
        "max_subcircuit_width": (2, 3), "threshold": (1e-9, 0.2), "trotter_steps": ((1, 2), (1, 2, 3)),
        "target_fidelity": (0.9, 0.99999),
    }[option]
    own = {
        cutting: {}, obp: {"max_qwc_groups": 3}, mpf: {"family": _trotter, "steps": 6},
        aqc_tensor: {"ansatz": _trotter(1)},
    }[mod]
    got = []
    for value in values:
        out, record = mod.apply(_trotter(1 if mod is cutting else 6), observables=["IZZ"], **own, **{option: value})
        expected = ",".join(map(str, value)) if isinstance(value, tuple) else value
        assert record.parameters[option] == expected
        got.append((record.applied, len(out.parts) if isinstance(out, Program) else 0, record.error_bound,
                    record.fidelity_loss))
    assert got[0] != got[1]


def test_aqc_tensor_apply_forwards_kwargs_to_optimise(monkeypatch: pytest.MonkeyPatch) -> None:
    """The optimiser is SciPy's; the add-on has the objective and none of its own."""
    seen = _spied(monkeypatch, "scipy.optimize.minimize")
    options = {"maxiter": 5, "ftol": 1e-15}
    _, record = aqc_tensor.apply(_trotter(6), ansatz=_trotter(1), target_fidelity=0.9999999999, **options)
    assert seen["method"] == "L-BFGS-B" and seen["options"] == options
    assert record.parameters.items() >= {**options, "target_fidelity": 0.9999999999}.items()
