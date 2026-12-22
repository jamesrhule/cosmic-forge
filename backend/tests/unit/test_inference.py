"""The samplers behind ``m7_infer/inference.py`` (P1-09). Cobaya's own tests: gpl-runners/cobaya."""

from __future__ import annotations

import math
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from qcompass_core.gpl_runner import RUNNERS_DIR, GplToolMissing

from ucgle_f1.m7_infer.inference import Posterior, PosteriorRequest, run_posterior

REPO = Path(__file__).resolve().parents[3]
RHO = 0.8


def _correlated(x: float, y: float) -> float:
    """A normal density at (1, −2), standard deviations 1 and correlation 0.8; ∫ = 1."""
    u, v = x - 1.0, y + 2.0
    norm = -math.log(2.0 * math.pi * math.sqrt(1.0 - RHO**2))
    return norm - 0.5 * (u * u - 2.0 * RHO * u * v + v * v) / (1.0 - RHO**2)


REQUEST = PosteriorRequest(_correlated, {"x": (-10.0, 10.0), "y": (-10.0, 10.0)}, seed=1, nlive=200)


def _bytes(p: Posterior) -> bytes:
    return b"".join(a.tobytes() for a in (*p.samples.values(), p.weights, p.log_likelihood))


def test_bilby_finds_a_known_posterior_and_its_evidence() -> None:
    p = run_posterior(replace(REQUEST, nlive=500))
    x, y = p.samples["x"], p.samples["y"]
    assert len(x) > 1000
    assert (p.mean("x"), p.mean("y")) == pytest.approx((1.0, -2.0), abs=0.1)
    assert (p.std("x"), p.std("y")) == pytest.approx((1.0, 1.0), rel=0.08)
    assert np.corrcoef(x, y)[0, 1] == pytest.approx(RHO, abs=0.04)
    # The prior is 1/400 over the square, and the likelihood integrates to 1.
    assert p.log_evidence is not None and p.log_evidence_error is not None
    assert p.log_evidence == pytest.approx(-math.log(400.0), abs=4.0 * p.log_evidence_error)
    assert re.fullmatch(r"bilby [\d.]+, dynesty [\d.]+", p.computed_by)


def test_the_seed_decides_every_bit_and_nothing_is_read_from_a_cache() -> None:
    """At a47acfc the second call returned the first one's samples: bilby finds a finished run by
    its parameters' names. A call that samples asks the likelihood; the other run in between
    leaves no state behind."""
    first = run_posterior(REQUEST)
    other = run_posterior(replace(REQUEST, log_likelihood=lambda x, y: _correlated(x + 3.0, y)))
    again = run_posterior(REQUEST)
    assert first.likelihood_calls > 1000
    assert again.likelihood_calls == first.likelihood_calls
    assert _bytes(again) == _bytes(first)
    assert other.mean("x") == pytest.approx(-2.0, abs=0.2)
    assert _bytes(run_posterior(replace(REQUEST, seed=2))) != _bytes(first)


def test_weights_enter_every_statistic() -> None:
    p = Posterior({"x": np.array([0.0, 1.0, 5.0])}, np.array([1.0, 3.0, 0.0]), np.zeros(3), None, None, 3, 0, "")
    assert (p.mean("x"), p.std("x")) == (0.75, pytest.approx(math.sqrt(3.0) / 4.0))
    assert p.quantile("x", 0.99) <= 5.0 and p.quantile("x", 0.5) == pytest.approx(0.75)


@pytest.mark.parametrize("backend", ["bilby", "cobaya"])
@pytest.mark.parametrize("bounds", [(1.0, 1.0), (2.0, 1.0), (0.0, math.inf), (math.nan, 1.0)])
def test_a_prior_is_an_interval(backend: str, bounds: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="the prior of 'x' is not an interval"):
        run_posterior(replace(REQUEST, backend=backend, prior_bounds={"x": bounds}))


def test_a_likelihood_that_is_not_a_number_stops_the_run() -> None:
    with pytest.raises(ValueError, match="not a number"):
        run_posterior(replace(REQUEST, log_likelihood=lambda x, y: math.nan if x > 5.0 else 0.0))


def test_an_unknown_backend_is_an_error() -> None:
    with pytest.raises(ValueError, match="Unknown inference backend: emcee"):
        run_posterior(replace(REQUEST, backend="emcee"))


def test_cobaya_without_its_runner_is_missing_and_nothing_stands_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RUNNERS_DIR, raising=False)
    with pytest.raises(GplToolMissing, match="cobaya runs only as a separate process"):
        run_posterior(replace(REQUEST, backend="cobaya"))


def test_no_module_imports_cobaya_or_dvc() -> None:
    """R11: a soft import would use a copy the operator installed beside the engine."""
    tools = re.compile(r"^\s*(?:import|from)\s+(?:cobaya|pybobyqa|dvc|pygit2|grandalf)\b", re.M)
    assert tools.search("try:\n    from cobaya.run import run")
    sources = [p for top in ("backend/src", "packages", "workers") for p in (REPO / top).rglob("*.py")]
    assert len(sources) > 200
    assert not [str(p) for p in sources if tools.search(p.read_text(encoding="utf-8"))]
