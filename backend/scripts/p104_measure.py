"""P1-04 and P1-07 measurements on the Kawai–Kim configuration (docs/build/evidence/P1-04.md, P1-07.md).

Runs the default pipeline on the ``kawai-kim-natural`` fixture's config at the
requested precisions and prints one JSON object per precision: M4's ΔN_L, the
independent V4 route, the diagnostics behind ``eta_B_refusal``, every component of
the uncertainty budget, the S1–S15 verdicts and the time. With ``--mutations`` it also re-runs M4's physical path with one
ingredient perturbed at a time (the mutations of
``tests/unit/test_m4_v4_route.py``) and prints the V4 disagreement of each.

Usage (from ``backend/``):

    uv run --frozen python scripts/p104_measure.py fast standard [high] [--mutations]

Nothing here changes a result; it only measures.
"""

from __future__ import annotations

import json
import math
import sys
import time
import types
from pathlib import Path

import numpy as np

from ucgle_f1.domain import RunConfig
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m4_anomaly import physical
from ucgle_f1.m4_anomaly.v4_route import relative_disagreement, spectral_lepton_number
from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.budget import components
from ucgle_f1.m7_infer.couplings import M3_TAU_START, coupling_profile
from ucgle_f1.m7_infer.pipeline import RunPipeline, _budget_total, eta_B_refusal

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"

# (name, old, new) applied to physical.py's source; each `old` occurs exactly once.
MUTATIONS: list[tuple[str, str, str]] = [
    ("CS coupling normalisation ×2 (g in TensorBackground)",
     "g, gN, gNN = ga / a, (ga1 - ga) / a, (ga2 - 2.0 * ga1 + ga) / a",
     "g, gN, gNN = 2.0 * ga / a, 2.0 * (ga1 - ga) / a, 2.0 * (ga2 - 2.0 * ga1 + ga) / a"),
    ("derivative chain: g′ without the quotient-rule term",
     "g, gN, gNN = ga / a, (ga1 - ga) / a,", "g, gN, gNN = ga / a, ga1 / a,"),
    ("friction z′/z → 2ℋ + … (z″/z of the h-form)",
     "        Z = aH + 0.5 * dT1 / Q\n", "        Z = 2.0 * aH + 0.5 * dT1 / Q\n"),
    ("CS response sign (δZ)",
     "dZ = 0.5 * e1 / Q - 0.5 * dT1 * e0 / Q**2", "dZ = -0.5 * e1 / Q - 0.5 * dT1 * e0 / Q**2"),
    ("counterterm order 4 → 6", "J = AdiabaticJ(order)", "J = AdiabaticJ(order + 2)"),
    ("prefactor N/(24·4π) (V4 Eq. 8 as printed)",
     "ANOMALY_PREFACTOR = N_R_MINUS_L / (24.0 * (4.0 * math.pi) ** 2)",
     "ANOMALY_PREFACTOR = N_R_MINUS_L / (24.0 * 4.0 * math.pi)"),
    ("initial vacuum δh ×5", "dh = (du - dlnz * u) * s", "dh = 5.0 * (du - dlnz * u) * s"),
    ("k-measure k³ → k²", "k**3 * per_mode", "k**2 * per_mode"),
    ("counterterm order 4 → 2 (below the budget: expected not caught)",
     "J = AdiabaticJ(order)", "J = AdiabaticJ(order - 2)"),
    ("counterterm ×3 (below the budget: expected not caught)",
     "Bad_end = J.integrand(kv, bg_end)", "Bad_end = 3.0 * J.integrand(kv, bg_end)"),
]


def config(precision: str) -> RunConfig:
    blob = json.loads(FIXTURE.read_text())
    return RunConfig.model_validate({**blob["config"], "precision": precision, "agent": None})


def mutant(old: str, new: str) -> types.ModuleType:
    """physical.py with one textual change, loaded as a sibling module."""
    src = Path(physical.__file__).read_text()
    if src.count(old) != 1:
        msg = f"mutation anchor occurs {src.count(old)} times: {old!r}"
        raise ValueError(msg)
    mod = types.ModuleType("ucgle_f1.m4_anomaly._mutant_physical")
    mod.__package__ = "ucgle_f1.m4_anomaly"
    sys.modules[mod.__name__] = mod
    try:
        exec(compile(src.replace(old, new), physical.__file__, "exec"), mod.__dict__)  # noqa: S102
    finally:
        del sys.modules[mod.__name__]
    return mod


def _f(x: float | None) -> float | None:
    return None if x is None or not math.isfinite(x) else float(x)


def measure(precision: str) -> dict[str, object]:
    cfg = config(precision)
    t0, c0 = time.perf_counter(), time.process_time()
    pr = RunPipeline(seed=0).run(cfg)
    wall, cpu = time.perf_counter() - t0, time.process_time() - c0
    an = pr.anomaly
    checks = {c.id: (c.verdict, c.value) for c in run_audit(pr)}
    return {
        "precision": precision,
        "n_modes": len(pr.modes.k),  # type: ignore[attr-defined]
        "k_band": [float(pr.modes.k[0]), float(pr.modes.k[-1])],  # type: ignore[attr-defined]
        "delta_N_L": an.delta_N_L,
        "delta_N_L_V4_route": an.delta_Q_A_V4,
        "v4_rel_disagreement": an.v4_rel_disagreement,
        "budget": _budget_total(pr).model_dump(),
        "budget_components": {c.id: c.value for c in components(pr)},
        "eq7_self_consistency": an.eq7_self_consistency,
        "normalisation_residual": an.normalisation_residual,
        "start_sensitivity": an.start_sensitivity,
        "quad_rel_disagreement": an.quad_rel_disagreement,
        "quad_flag": an.quad_flag,
        "uv_band_sensitivity": an.uv_band_sensitivity,
        "n_L_end": an.n_L_end,
        "raw_eta_B": pr.eta_B,
        "eta_B_refusal": eta_B_refusal(pr),
        "audit": {k: [v, _f(x)] for k, (v, x) in checks.items()},
        "audit_passed": sum(1 for v, _ in checks.values() if v.startswith("PASS")),
        "module_seconds": pr.module_seconds,
        "wall_seconds": wall,
        "cpu_seconds": cpu,
    }


def mutations(precision: str = "fast") -> list[dict[str, object]]:
    cfg = config(precision)
    T = cfg.reheating.T_reh_GeV / M_PL_GEV
    prof = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START)
    k = np.logspace(-1.0, 1.0, 8) if precision == "fast" else np.logspace(-2.0, 2.0, 16)
    ref = spectral_lepton_number(chiral_tensor_spectrum(prof.arrays, k), T).Y_L  # type: ignore[arg-type]
    base = physical.lepton_number(physical.TensorBackground(prof.arrays), k, T, uv_probe=False)  # type: ignore[arg-type]
    out = [{"mutation": "none", "Y_L": base.Y_L, "v4_rel": relative_disagreement(base.Y_L, ref),
            "eq7_self_consistency": base.eq7_self_consistency}]
    for name, old, new in MUTATIONS:
        mod = mutant(old, new)
        r = mod.lepton_number(mod.TensorBackground(prof.arrays), k, T, uv_probe=False)
        out.append({"mutation": name, "Y_L": r.Y_L, "v4_rel": relative_disagreement(r.Y_L, ref),
                    "eq7_self_consistency": r.eq7_self_consistency})
    return out


def main(argv: list[str]) -> None:
    precs = [a for a in argv if not a.startswith("--")] or ["fast"]
    for p in precs:
        print(json.dumps(measure(p), default=str))
    if "--mutations" in argv:
        print(json.dumps({"mutations_fast": mutations("fast")}, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
