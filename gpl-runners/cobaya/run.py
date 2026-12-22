"""Cobaya's MCMC in its own process (it requires Py-BOBYQA, GPL-3.0-or-later).

The likelihood stays with the client: every value comes back over the pipe.
"""

from __future__ import annotations

import sys
from pathlib import Path

from cobaya.run import run

sys.path.append(str(Path(__file__).resolve().parents[1]))
from runner_io import call, serve

# The first part of a chain, before it has converged, is left out.
BURN_IN = 0.3


def mcmc(
    bounds: dict[str, list[float]],
    start: dict[str, float] | None,
    step: dict[str, float] | None,
    seed: int,
    Rminus1_stop: float,  # noqa: N803 - Cobaya's name
    max_samples: int,
) -> dict[str, object]:
    """One chain under uniform priors, run until it has converged."""
    names = list(bounds)
    params: dict[str, dict[str, object]] = {}
    for name, (low, high) in bounds.items():
        # Cobaya evaluates text it finds where a number or a function may stand.
        if not name.isidentifier():
            raise ValueError(f"not a parameter's name: {name!r}")
        params[name] = {"prior": {"min": float(low), "max": float(high)}}
        if start:
            params[name]["ref"] = float(start[name])
        if step:
            params[name]["proposal"] = float(step[name])
    info = {
        "likelihood": {
            "client": {
                "external": lambda **values: call("log_likelihood", **{n: float(values[n]) for n in names}),
                "input_params": names,
            }
        },
        "params": params,
        "sampler": {
            "mcmc": {
                "seed": seed,
                "Rminus1_stop": Rminus1_stop,
                "max_samples": max_samples,
                # Timings would decide the order of the steps.
                "measure_speeds": False,
            }
        },
    }
    _, sampler = run(info, output=False, no_mpi=True)
    if not sampler.converged:
        raise RuntimeError(f"no convergence to R - 1 < {Rminus1_stop:g} in {max_samples} samples")
    chain = sampler.products(skip_samples=BURN_IN)["sample"].data
    return {
        "samples": {name: chain[name].tolist() for name in names},
        "weights": [float(w) for w in chain["weight"]],
        "log_likelihood": (-0.5 * chain["chi2"]).tolist(),
        "Rminus1": float(sampler.progress["Rminus1"].iloc[-1]),
    }


serve({"mcmc": mcmc}, packages=["cobaya"])
