"""The parts of ``m7_infer/posterior.py`` (P1-09); the sampling itself is in
``tests/integration/test_posterior_v2.py`` and ``gpl-runners/dvc/test_dvc_runner.py``."""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from scipy.interpolate import CubicSpline
from scipy.optimize import brentq

from ucgle_f1.m2_scalar.natural import KK_F_A, KK_N_E, kawai_kim_natural_params
from ucgle_f1.m7_infer import posterior
from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
from ucgle_f1.m7_infer.posterior import (
    ForwardModel,
    LogLikelihood,
    benchmark_point,
    engine_observables,
    eta_B_term,
    load_posterior_config,
)

BACKEND = Path(__file__).resolve().parents[2]
CONFIG = BACKEND / "configs" / "posterior_v2.yaml"
CFG, RUN = load_posterior_config(CONFIG)


# ── The data are what the papers print ────────────────────────────────


USES = [
    use for use in json.loads((BACKEND / "tests/data/citations.json").read_text(encoding="utf-8"))["uses"]
    if use["file"] == "backend/configs/posterior_v2.yaml"
]


def test_every_paper_the_configuration_cites_was_read() -> None:
    cited = set(re.findall(r"arXiv:(\d{4}\.\d{5})", CONFIG.read_text(encoding="utf-8")))
    assert cited == {use["id"] for use in USES} == {"1807.06209", "1807.06211", "2110.00483"}


@pytest.mark.parametrize("name", ["ln10As", "n_s"])
def test_planck_s_numbers_are_the_printed_ones(name: str) -> None:
    (use,) = [use for use in USES if use["entry"] == name]
    mean, sigma = use["printed"].split(" ± ")
    data = getattr(CFG.data, name)
    assert (data.mean, data.sigma) == (float(mean), float(sigma))


def test_the_curve_of_r_has_the_numbers_bicep_keck_print() -> None:
    """arXiv:2110.00483: r = 0.014 +0.010 −0.011, below 0.036 at 95 %, L₀/L_peak = 0.46."""
    curve = CFG.data.bicep_keck
    r = np.linspace(0.0, curve.r[-1], 20001)
    L = CubicSpline(curve.r, curve.L)(r)
    share = np.concatenate([[0.0], np.cumsum(0.5 * (L[1:] + L[:-1]) * np.diff(r))])
    share /= share[-1]
    assert curve.L[0] == pytest.approx(0.46, abs=0.005)
    assert r[np.argmax(L)] == pytest.approx(0.014, abs=5e-4)
    assert np.interp(0.95, share, r) == pytest.approx(0.036, abs=1e-3)

    def outside(height: float) -> float:
        inside = np.flatnonzero(height <= L)
        return float(share[inside[-1]] - share[inside[0]]) - 0.6827

    inside = np.flatnonzero(L >= brentq(outside, 0.5, 0.9))
    assert (r[inside[0]], r[inside[-1]]) == pytest.approx((0.014 - 0.011, 0.014 + 0.010), abs=1e-3)


# ── The likelihood ────────────────────────────────────────────────────


def test_the_likelihood_is_the_sum_of_its_three_terms() -> None:
    likelihood = LogLikelihood(CFG.data)
    r = CFG.data.bicep_keck.r[10]
    assert likelihood(3.044 + 0.028, 0.9649 - 0.0042, r) == pytest.approx(
        -2.0 - 0.5 + math.log(CFG.data.bicep_keck.L[10]), abs=1e-9)


def test_the_tail_goes_on_from_the_curve_and_excludes_less_than_its_trend() -> None:
    likelihood = LogLikelihood(CFG.data)
    last = CFG.data.bicep_keck.r[-1]
    r = np.linspace(0.02, 0.2, 2000)
    lnL = likelihood.tensor(r)
    assert np.all(np.diff(lnL) < 0.0)
    assert np.max(np.abs(np.diff(lnL))) < 0.05  # no step at the end of the curve
    # A parabola through the peak and the last point, as a Gaussian would have, lies lower.
    gauss = math.log(CFG.data.bicep_keck.L[-1]) * ((r - 0.014) / (last - 0.014)) ** 2
    beyond = r > last + 0.005
    assert np.all(lnL[beyond] > gauss[beyond])


# ── The forward model ─────────────────────────────────────────────────


@pytest.fixture(scope="module")
def model() -> ForwardModel:
    return ForwardModel(CFG.priors["log10_f_a"], CFG.priors["N_e"])


def test_the_interpolation_is_the_engine_everywhere_in_the_prior(model: ForwardModel) -> None:
    rng = np.random.default_rng(9)
    low, high = np.array([CFG.priors[name] for name in posterior.PARAMETERS]).T
    points = [rng.uniform(low, high) for _ in range(12)] + [low, high]
    error = np.array([np.ravel(model(*x)) - np.ravel(engine_observables(*x)) for x in points])
    # 5 % of Planck's errors, and of σ(r) = 0.009.
    assert np.all(np.abs(error) < 0.05 * np.array([0.014, 0.0042, 0.009]))


def test_the_committed_result_is_the_posterior_integrated_without_a_sampler(model: ForwardModel) -> None:
    """The same posterior on a grid of f_a and N_e; Λ, which moves ln A_s alone, integrates in closed form."""
    grids = [np.linspace(*CFG.priors[name], n) for name, n in (("log10_f_a", 2001), ("N_e", 401))]
    f_a, N_e = np.meshgrid(*grids, indexing="ij")
    lnA_at_1, n_s, r = (np.reshape(z, f_a.shape) for z in model(f_a.ravel(), 0.0, N_e.ravel()))
    planck, slope = CFG.data.ln10As, 4.0 * math.log(10.0)
    weight = np.exp(LogLikelihood(CFG.data)(planck.mean, n_s, r))
    for edge in (0, -1):
        weight[edge] /= 2.0
        weight[:, edge] /= 2.0
    total = weight.sum()
    width = planck.sigma / slope
    exact = {"log10_f_a": (f_a, 0.0), "log10_Lambda": ((planck.mean - lnA_at_1) / slope, width), "N_e": (N_e, 0.0),
             "ln10As": (np.full_like(r, planck.mean), planck.sigma), "n_s": (n_s, 0.0), "r": (r, 0.0)}
    cell = math.prod(g[1] - g[0] for g in grids)
    prior = math.prod(high - low for low, high in CFG.priors.values())
    evidence = math.log(total * cell * math.sqrt(2.0 * math.pi) * width / prior)

    result = json.loads((BACKEND / "posterior/summary.json").read_text(encoding="utf-8"))
    assert result["priors"] == {name: list(bounds) for name, bounds in CFG.priors.items()}
    assert set(result["samplers"]) == {"bilby", "cobaya"}
    for name, sampler in result["samplers"].items():
        for parameter, (value, spread) in exact.items():
            mean = float((weight * value).sum() / total)
            std = math.sqrt(float((weight * (value - mean) ** 2).sum() / total) + spread**2)
            found = sampler["posterior"][parameter]
            # Measured: at most 0.05 of the width, and 3 %.
            assert abs(found["mean"] - mean) < 0.1 * std, (name, parameter)
            assert found["std"] == pytest.approx(std, rel=0.06), (name, parameter)
        beyond = float(weight[r > CFG.data.bicep_keck.r[-1]].sum() / total)
        assert sampler["beyond_the_curve_of_r"]["share_of_posterior"] == pytest.approx(beyond, abs=0.02)
    bilby = result["samplers"]["bilby"]
    assert abs(bilby["log_evidence"] - evidence) < 3.0 * bilby["log_evidence_error"] < 0.5


def test_v2_s_own_numbers_are_the_starting_point(model: ForwardModel) -> None:
    v2 = benchmark_point(RUN)
    params = kawai_kim_natural_params()
    assert v2 == {"log10_f_a": pytest.approx(math.log10(KK_F_A)), "N_e": KK_N_E,
                  "log10_Lambda": pytest.approx(math.log10(params["Lambda"]), abs=1e-12)}
    # What our computation gives there: r above the range of the curve.
    ln10As, n_s, r = (float(v) for v in model(*v2.values()))
    assert (ln10As, n_s, r) == pytest.approx((3.0797, 0.96481, 0.08645), abs=1e-4)


# ── η_B is not in the likelihood ──────────────────────────────────────


def test_the_result_records_that_eta_b_is_refused_and_left_out() -> None:
    term = eta_B_term(RUN, seed=0)
    fast = RUN.model_copy(update={"precision": "fast"})
    eta_B = build_run_result("p109", fast, RunPipeline(seed=0).run(fast)).eta_B
    assert math.isnan(eta_B.value) and eta_B.refusal
    assert term == {"included": False, "engine_refuses_eta_B": True, "reason": eta_B.refusal}
    assert "says nothing about the baryon asymmetry" in posterior.WHAT


def test_a_published_eta_b_would_not_be_called_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(posterior, "eta_B_refusal", lambda _run: None)
    monkeypatch.setattr(posterior.RunPipeline, "run", lambda _self, _cfg: None)
    term = eta_B_term(RUN, seed=0)
    assert term["included"] is False and term["engine_refuses_eta_B"] is False
    assert "no term for it" in term["reason"]


def test_the_page_runs_on_the_committed_result_and_says_so() -> None:
    """``docs/book/posterior.md``: every number on it is printed by its cells (P1-11 builds the book)."""
    page = (BACKEND.parent / "docs/book/posterior.md").read_text(encoding="utf-8")
    assert "**It says nothing about the baryon asymmetry.**" in page
    cells = re.findall(r"```\{code-cell\} ipython3\n(.*?)```", page, re.DOTALL)
    assert len(cells) >= 7
    shown = subprocess.run([sys.executable, "-I", "-W", "error", "-c", "\n".join(cells)], capture_output=True,
                           text=True, check=True, cwd=BACKEND.parent / "docs/book").stdout
    result = json.loads((BACKEND / "posterior/summary.json").read_text(encoding="utf-8"))
    assert "eta_B in the likelihood: False" in shown and result["eta_B_term"]["reason"] in shown
    for sampler in result["samplers"].values():
        assert sampler["computed_by"] in shown and f"{sampler['posterior']['r']['mean']:.4f}" in shown


# ── The configuration file ────────────────────────────────────────────


@pytest.mark.parametrize(("change", "message"), [
    ({"priors": {"log10_f_a": [0.3, 2.5]}}, "priors are needed for exactly"),
    ({"extra": 1}, "extra"),
    ({"configuration": "hilltop.yaml"}, "has a hilltop potential"),
])
def test_a_configuration_that_is_not_v2_s_is_refused(tmp_path: Path, change: dict[str, Any], message: str) -> None:
    text = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) | change
    run = yaml.safe_load((BACKEND / "configs/kawai_kim_baseline.yaml").read_text(encoding="utf-8"))
    (tmp_path / "kawai_kim_baseline.yaml").write_text(yaml.safe_dump(run))
    run["potential"] = {"kind": "hilltop", "params": {"V0": 1e-14, "mu": 2.4e19}}
    (tmp_path / "hilltop.yaml").write_text(yaml.safe_dump(run))
    path = tmp_path / "posterior.yaml"
    path.write_text(yaml.safe_dump(text))
    with pytest.raises(ValueError, match=message):
        load_posterior_config(path)
