"""Cobaya through ``ucgle_f1.m7_infer.inference``, against posteriors known in closed form."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
from qcompass_core.gpl_runner import GplToolError
from ucgle_f1.m7_infer.inference import PosteriorRequest, run_posterior

RHO = 0.8


def _correlated(x: float, y: float) -> float:
    """Normal at (1, -2), standard deviations 1 and 0.01, correlation 0.8."""
    u, v = x - 1.0, (y + 2.0) / 0.01
    return -0.5 * (u * u - 2.0 * RHO * u * v + v * v) / (1.0 - RHO**2)


# The chain starts 9 standard deviations away in both directions.
REQUEST = PosteriorRequest(
    _correlated,
    {"x": (-20.0, 20.0), "y": (-5.0, 5.0)},
    seed=3,
    backend="cobaya",
    start={"x": 10.0, "y": -1.91},
    step={"x": 1.0, "y": 0.01},
    timeout=600.0,
)


def test_it_finds_a_known_posterior_and_leaves_out_the_way_there() -> None:
    p = run_posterior(REQUEST)
    assert p.computed_by == "cobaya 3.6.2 (separate process)"
    assert p.log_evidence is None
    assert p.Rminus1 is not None and p.Rminus1 < 0.01
    assert p.mean("x") == pytest.approx(1.0, abs=0.15)
    assert p.mean("y") == pytest.approx(-2.0, abs=0.0015)
    assert (p.std("x"), p.std("y")) == pytest.approx((1.0, 0.01), rel=0.1)
    covariance = np.cov(p.samples["x"], p.samples["y"], aweights=p.weights)
    assert covariance[0, 1] / (p.std("x") * p.std("y")) == pytest.approx(RHO, abs=0.05)
    assert p.log_likelihood == pytest.approx(
        [_correlated(x, y) for x, y in zip(p.samples["x"], p.samples["y"], strict=True)], rel=1e-12
    )
    assert np.max(np.abs(p.samples["x"] - 1.0)) < 6.0


def test_the_prior_cuts_the_posterior() -> None:
    """Half a normal: mean sqrt(2/pi), standard deviation sqrt(1 - 2/pi)."""
    half = PosteriorRequest(
        lambda x: -0.5 * x * x, {"x": (0.0, 30.0)}, seed=1, backend="cobaya", start={"x": 1.0}, step={"x": 1.0}
    )
    p = run_posterior(half)
    assert np.min(p.samples["x"]) >= 0.0
    assert p.mean("x") == pytest.approx(math.sqrt(2.0 / math.pi), abs=0.06)
    assert p.std("x") == pytest.approx(math.sqrt(1.0 - 2.0 / math.pi), rel=0.1)


def test_the_seed_decides_every_bit() -> None:
    """Each call is a process of its own."""
    first, again, other = (run_posterior(replace(REQUEST, seed=seed)) for seed in (3, 3, 4))
    assert first.likelihood_calls == again.likelihood_calls > 1000
    for name in ("x", "y"):
        assert first.samples[name].tobytes() == again.samples[name].tobytes()
    assert first.weights.tobytes() == again.weights.tobytes()
    assert first.samples["x"].tobytes() != other.samples["x"].tobytes()


def test_a_chain_that_does_not_converge_is_an_error() -> None:
    with pytest.raises(GplToolError, match="no convergence to R - 1 < 0.01 in 60 samples"):
        run_posterior(replace(REQUEST, max_samples=60))


@pytest.mark.parametrize(
    "change",
    [
        {"start": {"x": "lambda: __import__('os').system('true')", "y": -2.0}},
        {"step": {"x": "1.0*2", "y": 0.01}},
        {"prior_bounds": {"x y": (0.0, 1.0)}, "start": None, "step": None},
    ],
)
def test_text_never_reaches_cobaya(change: dict[str, object]) -> None:
    """It evaluates a string where a number or a function may stand."""
    with pytest.raises(GplToolError, match="could not convert string to float|not a parameter's name"):
        run_posterior(replace(REQUEST, **change))


def test_a_likelihood_that_is_not_a_number_stops_the_run() -> None:
    with pytest.raises(ValueError, match="not a number"):
        run_posterior(replace(REQUEST, log_likelihood=lambda x, y: math.nan))
