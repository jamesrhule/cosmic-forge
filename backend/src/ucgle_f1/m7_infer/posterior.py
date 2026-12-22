"""The three-parameter posterior over the V2 configuration (P1-09).

    ucgle-f1 posterior configs/posterior_v2.yaml --out posterior

The parameters are V2's three benchmark numbers (LEDGER, JAMES DECISION 11): log₁₀ f_a, log₁₀ Λ
and N_e, the e-folds from the horizon exit of k = 0.05/Mpc to the end of inflation. The
likelihood compares A_s, n_s and r with Planck 2018 and BICEP/Keck 2018. The engine computes the
three from the solved trajectory (``m2_scalar/observables.py``).

**η_B is not in it.** The engine refuses η_B on this configuration (``pipeline.eta_B_refusal``),
and a refused number cannot be compared with data. So this posterior says nothing about the
baryon asymmetry. Every run asks the engine again and records the answer (``eta_B_term``).

Λ scales out of the trajectory exactly: A_s ∝ Λ⁴, while n_s and r do not depend on it. So
:class:`ForwardModel` solves the trajectory on a grid of f_a once, reads every N_e off it and
interpolates, and the run compares the interpolation with the engine at points of the posterior
itself (``forward_model`` in the summary).

``--out`` gets ``samples/{bilby,cobaya}.csv`` (large, tracked by DVC) and ``summary.json`` (in
git). Neither holds a time or a path, so equal seeds give equal files.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from omegaconf import OmegaConf
from pydantic import BaseModel, ConfigDict
from scipy.interpolate import RectBivariateSpline

from ..domain import Potential, RunConfig
from ..m2_scalar import compile_potential
from ..m2_scalar.natural import KK_N_E, natural_phi_star
from ..m2_scalar.observables import primordial_observables
from ..m2_scalar.trajectory import solve_trajectory
from .hydra_cfg import load_config
from .inference import Posterior, PosteriorRequest, run_posterior
from .pipeline import RunPipeline, eta_B_refusal

Array = NDArray[np.float64]
PARAMETERS = ("log10_f_a", "log10_Lambda", "N_e")
OBSERVABLES = ("ln10As", "n_s", "r")
SAMPLERS = ("bilby", "cobaya")

WHAT = (
    "Posterior of natural inflation's f_a, Lambda and N_e given the measured A_s and n_s and the "
    "likelihood of r. It says nothing about the baryon asymmetry: eta_B is not in the likelihood."
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Gaussian(_Strict):
    mean: float
    sigma: float


class Curve(_Strict):
    r: list[float]
    L: list[float]


class Data(_Strict):
    ln10As: Gaussian
    n_s: Gaussian
    bicep_keck: Curve


class BilbySettings(_Strict):
    nlive: int
    dlogz: float


class CobayaSettings(_Strict):
    Rminus1_stop: float
    max_samples: int
    step: dict[str, float]


class PosteriorConfig(_Strict):
    configuration: str
    seed: int
    priors: dict[str, tuple[float, float]]
    data: Data
    bilby: BilbySettings
    cobaya: CobayaSettings


def load_posterior_config(path: Path) -> tuple[PosteriorConfig, RunConfig]:
    """The posterior's settings, and the run configuration they name (a file beside them)."""
    cfg = PosteriorConfig.model_validate(OmegaConf.to_container(OmegaConf.load(path), resolve=True))
    if set(cfg.priors) != set(PARAMETERS):
        raise ValueError(f"priors are needed for exactly {PARAMETERS}, got {tuple(cfg.priors)}")
    run = load_config(path.parent / cfg.configuration)
    if run.potential.kind != "natural":
        raise ValueError(f"V2 is natural inflation, {cfg.configuration} has a {run.potential.kind} potential")
    return cfg, run


def engine_observables(log10_f_a: float, log10_Lambda: float, N_e: Any) -> tuple[Array, Array, Array]:
    """(ln 10¹⁰A_s, n_s, r) at each N_e from one trajectory of M2."""
    f_a, scale = 10.0**log10_f_a, 10.0**log10_Lambda
    params = {"f_a": f_a, "Lambda": scale}
    model = compile_potential(Potential(kind="natural", params=params))
    # Eight e-folds before the earliest mode by slow roll, so that the start is forgotten.
    early = float(np.max(N_e)) + 8.0
    phi0 = min(natural_phi_star(f_a, early), math.pi * f_a * (1.0 - 1.0e-6))
    trajectory = solve_trajectory(model, params, phi0, N_max=2.0 * early, N_after_end=0.0)
    out = primordial_observables(model, params, trajectory, N_e)
    return np.log(1.0e10 * out.A_s), out.n_s, out.r


class ForwardModel:
    """:func:`engine_observables` on a grid of log₁₀ f_a and N_e, interpolated."""

    def __init__(self, log10_f_a: tuple[float, float], N_e: tuple[float, float],
                 spacing: tuple[float, float] = (0.08, 2.0)) -> None:
        self.grid = [np.linspace(lo, hi, math.ceil((hi - lo) / h - 1e-9) + 1)
                     for (lo, hi), h in zip((log10_f_a, N_e), spacing, strict=True)]
        self.trajectories = len(self.grid[0])
        rows = [engine_observables(x, 0.0, self.grid[1]) for x in self.grid[0]]
        lnA, n_s, r = (np.array([row[i] for row in rows]) for i in range(3))
        # ln r and the others are smooth in log f_a and N_e.
        self._splines = [RectBivariateSpline(*self.grid, z, kx=5, ky=5) for z in (lnA, n_s, np.log(r))]

    def __call__(self, log10_f_a: Any, log10_Lambda: Any, N_e: Any) -> tuple[Any, Any, Any]:
        lnA, n_s, ln_r = (s.ev(log10_f_a, N_e) for s in self._splines)
        return lnA + 4.0 * math.log(10.0) * np.asarray(log10_Lambda), n_s, np.exp(ln_r)


class LogLikelihood:
    """ln L of (ln 10¹⁰A_s, n_s, r), each term 0 at its best value."""

    def __init__(self, data: Data) -> None:
        self._data = data
        self._r = np.array(data.bicep_keck.r)
        self._lnL = np.log(np.array(data.bicep_keck.L))
        # Beyond the last point the straight line through the last tenth of the range.
        tail = self._r >= 0.9 * self._r[-1]
        self._slope = float(np.polyfit(self._r[tail], self._lnL[tail], 1)[0])

    def tensor(self, r: Any) -> Any:
        beyond = np.maximum(np.asarray(r) - self._r[-1], 0.0)
        return np.interp(r, self._r, self._lnL) + self._slope * beyond

    def __call__(self, ln10As: Any, n_s: Any, r: Any) -> Any:
        d = self._data
        return (-0.5 * ((ln10As - d.ln10As.mean) / d.ln10As.sigma) ** 2
                - 0.5 * ((n_s - d.n_s.mean) / d.n_s.sigma) ** 2 + self.tensor(r))


def benchmark_point(run: RunConfig) -> dict[str, float]:
    """V2's own three numbers."""
    params = run.potential.engine().params
    return {"log10_f_a": math.log10(params["f_a"]), "log10_Lambda": math.log10(params["Lambda"]), "N_e": KK_N_E}


def eta_B_term(run: RunConfig, seed: int) -> dict[str, Any]:  # noqa: N802 - named after eta_B
    """Why η_B has no term: the engine's own answer for this configuration, computed now."""
    fast = run.model_copy(update={"precision": "fast"})
    refusal = eta_B_refusal(RunPipeline(seed=seed).run(fast))
    return {
        "included": False,
        "engine_refuses_eta_B": refusal is not None,
        "reason": refusal or "The engine publishes eta_B here, but this likelihood has no term for it.",
    }


def sample(cfg: PosteriorConfig, run: RunConfig, backend: str, model: ForwardModel) -> Posterior:
    likelihood = LogLikelihood(cfg.data)
    return run_posterior(PosteriorRequest(
        log_likelihood=lambda **p: float(likelihood(*model(p["log10_f_a"], p["log10_Lambda"], p["N_e"]))),
        prior_bounds={name: cfg.priors[name] for name in PARAMETERS},
        seed=cfg.seed, backend=backend, nlive=cfg.bilby.nlive, dlogz=cfg.bilby.dlogz,
        start=benchmark_point(run), step=cfg.cobaya.step,
        Rminus1_stop=cfg.cobaya.Rminus1_stop, max_samples=cfg.cobaya.max_samples,
    ))


def write_samples(path: Path, posterior: Posterior, model: ForwardModel) -> None:
    """One row per sample, every number to the last bit."""
    points = [posterior.samples[name] for name in PARAMETERS]
    columns = [posterior.weights, posterior.log_likelihood, *points, *model(*points)]
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savetxt(path, np.column_stack(columns), fmt="%.17g", delimiter=",", comments="",
               header=",".join(("weight", "log_likelihood", *PARAMETERS, *OBSERVABLES)))


def _statistics(p: Posterior, name: str) -> dict[str, float]:
    return {"mean": p.mean(name), "std": p.std(name),
            **{f"q{100 * q:g}": p.quantile(name, q) for q in (0.025, 0.16, 0.5, 0.84, 0.975)}}


def _with_observables(p: Posterior, model: ForwardModel) -> Posterior:
    values = model(*(p.samples[name] for name in PARAMETERS))
    return Posterior(**{**vars(p), "samples": {**p.samples, **dict(zip(OBSERVABLES, values, strict=True))}})


def _beyond_the_curve(p: Posterior, r_last: float) -> dict[str, Any]:
    """What rests on the straight tail of ln L(r), and the means if nothing lay there."""
    beyond = p.samples["r"] > r_last
    inside = Posterior(**{**vars(p), "weights": np.where(beyond, 0.0, p.weights)})
    return {"r_from": r_last, "share_of_posterior": float(np.sum(p.weights[beyond]) / np.sum(p.weights)),
            "means_without_it": {name: inside.mean(name) for name in (*PARAMETERS, *OBSERVABLES)}}


def _interpolation_error(p: Posterior, model: ForwardModel, points: int = 12) -> dict[str, float]:
    """The largest difference from the engine at evenly spaced samples of the posterior."""
    rows = np.linspace(0, len(p.weights) - 1, points).astype(int)
    at = np.array([[p.samples[name][i] for name in PARAMETERS] for i in rows])
    exact = np.array([np.ravel(engine_observables(*row)) for row in at])
    return {name: float(np.max(np.abs(got - exact[:, i])))
            for i, (name, got) in enumerate(zip(OBSERVABLES, model(*at.T), strict=True))}


def run(config: Path, out: Path, *, backends: tuple[str, ...] = SAMPLERS, seed: int | None = None) -> dict[str, Any]:
    """Sample with each backend, write the samples and return the summary, which is written too."""
    cfg, configuration = load_posterior_config(config)
    if seed is not None:
        cfg = cfg.model_copy(update={"seed": seed})
    model = ForwardModel(cfg.priors["log10_f_a"], cfg.priors["N_e"])
    likelihood = LogLikelihood(cfg.data)
    v2 = benchmark_point(configuration)
    v2_values = [float(np.ravel(v)[0]) for v in engine_observables(v2["log10_f_a"], v2["log10_Lambda"], v2["N_e"])]

    summary: dict[str, Any] = {
        "what": WHAT,
        "configuration": cfg.configuration,
        "seed": cfg.seed,
        "priors": {name: list(cfg.priors[name]) for name in PARAMETERS},
        "eta_B_term": eta_B_term(configuration, cfg.seed),
        "v2_benchmark": {**v2, **dict(zip(OBSERVABLES, v2_values, strict=True)),
                         "log_likelihood": float(likelihood(*v2_values))},
        "samplers": {},
    }
    drawn: dict[str, Posterior] = {}
    for backend in backends:
        drawn[backend] = p = _with_observables(sample(cfg, configuration, backend, model), model)
        write_samples(out / "samples" / f"{backend}.csv", p, model)
        best = int(np.argmax(p.log_likelihood))
        summary["samplers"][backend] = {
            "computed_by": p.computed_by,
            "settings": getattr(cfg, backend).model_dump(),
            "likelihood_calls": p.likelihood_calls,
            "samples": len(p.weights),
            # Of a likelihood whose three terms are 1 at their best values.
            "log_evidence": p.log_evidence,
            "log_evidence_error": p.log_evidence_error,
            "Rminus1": p.Rminus1,
            "best": {**{name: float(p.samples[name][best]) for name in (*PARAMETERS, *OBSERVABLES)},
                     "log_likelihood": float(p.log_likelihood[best])},
            "posterior": {name: _statistics(p, name) for name in (*PARAMETERS, *OBSERVABLES)},
            "beyond_the_curve_of_r": _beyond_the_curve(p, cfg.data.bicep_keck.r[-1]),
            "interpolation_error": _interpolation_error(p, model),
        }
    if len(drawn) == 2:
        a, b = drawn["bilby"], drawn["cobaya"]
        summary["agreement"] = {
            name: {"difference_of_means_in_std": (b.mean(name) - a.mean(name)) / a.std(name),
                   "ratio_of_std": b.std(name) / a.std(name)}
            for name in (*PARAMETERS, *OBSERVABLES)
        }
    summary["forward_model"] = {"trajectories": model.trajectories,
                                "nodes": [len(g) for g in model.grid]}
    summary["versions"] = {"python": platform.python_version(),
                           **{name: version(name) for name in ("numpy", "scipy", "ucgle_f1")}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("config_path", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="directory for samples/ and summary.json")
    parser.add_argument("--only", choices=SAMPLERS, help="one sampler instead of both")
    parser.add_argument("--seed", type=int, help="instead of the configuration's")


def main(args: argparse.Namespace) -> None:
    summary = run(args.config_path, args.out, backends=(args.only,) if args.only else SAMPLERS, seed=args.seed)
    for name, result in summary["samplers"].items():
        print(f"{name}: {result['samples']} samples, {result['likelihood_calls']} likelihood calls")


__all__ = [
    "ForwardModel",
    "LogLikelihood",
    "PosteriorConfig",
    "benchmark_point",
    "engine_observables",
    "eta_B_term",
    "load_posterior_config",
    "run",
]
