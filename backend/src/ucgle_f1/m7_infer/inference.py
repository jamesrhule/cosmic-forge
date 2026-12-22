"""Posterior sampling: bilby with dynesty here, Cobaya in a process of its own (P1-09).

Both sample a likelihood of named parameters under independent uniform priors. The seed is
part of the request: the same request gives the same samples, bit for bit, on the same
machine and versions.

* **bilby** (MIT) with dynesty (MIT), the extra ``infer``: nested sampling, so also the
  evidence. Two things in bilby 2.8 stand in the way of a seed, and are set here. It
  draws the first live points and the rejection sampling from a generator of its own that
  ``seed=`` does not touch. It loads a finished run from its output directory when the
  parameters have the same names. Of its samplers, ``rwalk`` keeps state between two runs in
  one process, and the default ``act-walk`` repeats but asks for four times as many values of
  the likelihood in three dimensions as dynesty's own uniform sampler, which is used here.
* **Cobaya** (LGPL-3.0-or-later) requires Py-BOBYQA (GPL-3.0-or-later), so it runs from
  ``gpl-runners/cobaya`` through ``qcompass_core.gpl_runner`` and calls back for each value
  of the likelihood (PLAN R11). Without that runner the call raises ``GplToolMissing``.
"""

from __future__ import annotations

import math
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version

import numpy as np
from numpy.typing import NDArray

LogLikelihood = Callable[..., float]

COBAYA_VERSION = "3.6.2"


@dataclass(frozen=True)
class PosteriorRequest:
    """One posterior: ``log_likelihood(**parameters)`` under uniform priors."""

    log_likelihood: LogLikelihood
    prior_bounds: dict[str, tuple[float, float]]
    seed: int
    backend: str = "bilby"  # "bilby" | "cobaya"
    # bilby: live points, and the remaining evidence at which the run stops.
    nlive: int = 500
    dlogz: float = 0.1
    # Cobaya: where the chain starts, the widths of its first steps, the Gelman–Rubin
    # R − 1 of the means at which it stops, and the longest chain it may need for that.
    start: dict[str, float] | None = None
    step: dict[str, float] | None = None
    Rminus1_stop: float = 0.01
    max_samples: int = 200_000
    timeout: float = 1800.0


@dataclass(frozen=True)
class Posterior:
    """``samples[name][i]`` with ``weights[i]``; bilby's samples all weigh the same."""

    samples: dict[str, NDArray[np.float64]]
    weights: NDArray[np.float64]
    log_likelihood: NDArray[np.float64]
    log_evidence: float | None        # nested sampling only
    log_evidence_error: float | None
    likelihood_calls: int
    seed: int
    computed_by: str
    Rminus1: float | None = None      # of the chain when it stopped; Cobaya only

    def mean(self, name: str) -> float:
        return float(np.average(self.samples[name], weights=self.weights))

    def std(self, name: str) -> float:
        return math.sqrt(float(np.average((self.samples[name] - self.mean(name)) ** 2, weights=self.weights)))

    def quantile(self, name: str, q: float) -> float:
        order = np.argsort(self.samples[name], kind="stable")
        cumulative = np.cumsum(self.weights[order])
        return float(np.interp(q * cumulative[-1], cumulative - 0.5 * self.weights[order], self.samples[name][order]))


def run_posterior(request: PosteriorRequest) -> Posterior:
    for name, (low, high) in request.prior_bounds.items():
        if not (math.isfinite(low) and math.isfinite(high) and low < high):
            raise ValueError(f"the prior of {name!r} is not an interval: [{low!r}, {high!r}]")
    if request.backend == "bilby":
        return _bilby(request)
    if request.backend == "cobaya":
        return _cobaya(request)
    raise ValueError(f"Unknown inference backend: {request.backend}")


class _Counted:
    """The likelihood as plain floats, and how often it was asked."""

    def __init__(self, function: LogLikelihood) -> None:
        self.calls = 0
        self._function = function

    def __call__(self, parameters: dict[str, float]) -> float:
        self.calls += 1
        value = float(self._function(**{name: float(x) for name, x in parameters.items()}))
        if math.isnan(value):
            raise ValueError(f"the likelihood is not a number at {parameters}")
        return value


def _bilby(request: PosteriorRequest) -> Posterior:
    try:
        import bilby
        from bilby.core.utils import random as bilby_random
    except ImportError as exc:
        raise RuntimeError("bilby is not installed: install ucgle_f1[infer]") from exc

    likelihood = _Counted(request.log_likelihood)
    names = list(request.prior_bounds)

    class Likelihood(bilby.Likelihood):  # type: ignore[misc]
        def log_likelihood(self, parameters: dict[str, float]) -> float:
            return likelihood({name: parameters[name] for name in names})

    bilby.core.utils.setup_logger(log_level="WARNING")
    bilby_random.seed(request.seed)
    with tempfile.TemporaryDirectory(prefix="ucgle-bilby-") as outdir:
        result = bilby.run_sampler(
            likelihood=Likelihood(),
            priors=bilby.core.prior.PriorDict({n: bilby.core.prior.Uniform(lo, hi, n)
                                    for n, (lo, hi) in request.prior_bounds.items()}),
            sampler="dynesty", sample="unif", bound="multi", nlive=request.nlive, dlogz=request.dlogz,
            rstate=np.random.default_rng(request.seed), outdir=outdir, label="posterior", use_ratio=False, npool=1,
            clean=True, resume=False, check_point=False, check_point_plot=False, save=False,
            print_method="interval-60", print_progress=False,
        )
    posterior = result.posterior
    return Posterior(
        samples={name: np.array(posterior[name], dtype=np.float64) for name in names},
        weights=np.ones(len(posterior)),
        log_likelihood=np.array(posterior["log_likelihood"], dtype=np.float64),
        log_evidence=float(result.log_evidence), log_evidence_error=float(result.log_evidence_err),
        likelihood_calls=likelihood.calls, seed=request.seed,
        computed_by=f"bilby {version('bilby')}, dynesty {version('dynesty')}",
    )


def _cobaya(request: PosteriorRequest) -> Posterior:
    from qcompass_core.gpl_runner import GplTool, run_gpl_tool  # the ``qcompass`` extra

    likelihood = _Counted(request.log_likelihood)
    answer = run_gpl_tool(
        GplTool("cobaya", {"cobaya": COBAYA_VERSION}), "mcmc",
        {
            "bounds": {name: [float(lo), float(hi)] for name, (lo, hi) in request.prior_bounds.items()},
            "start": request.start, "step": request.step, "seed": request.seed,
            "Rminus1_stop": request.Rminus1_stop, "max_samples": request.max_samples,
        },
        timeout=request.timeout,
        callbacks={"log_likelihood": lambda **parameters: likelihood(parameters)},
    )
    chain = answer.output
    return Posterior(
        samples={name: np.array(chain["samples"][name], dtype=np.float64) for name in request.prior_bounds},
        weights=np.array(chain["weights"], dtype=np.float64),
        log_likelihood=np.array(chain["log_likelihood"], dtype=np.float64),
        log_evidence=None, log_evidence_error=None,
        likelihood_calls=likelihood.calls, seed=request.seed, computed_by=answer.computed_by,
        Rminus1=float(chain["Rminus1"]),
    )


__all__ = ["COBAYA_VERSION", "Posterior", "PosteriorRequest", "run_posterior"]
