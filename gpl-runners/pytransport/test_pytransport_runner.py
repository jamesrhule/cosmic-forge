"""PyTransport through the shared client, against M2 and against a two-field solution."""

from __future__ import annotations

import numpy as np
import pytest
from qcompass_core.gpl_runner import GplTool, GplToolError, run_gpl_tool
from scipy.integrate import solve_ivp
from ucgle_f1.domain import Potential
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m2_scalar.trajectory import solve_trajectory, solve_trajectory_pytransport

PYTRANSPORT = GplTool("pytransport", {"pytransport": "3.0.0"})


@pytest.mark.parametrize(("pot", "phi0"), [
    (Potential(kind="natural", params={"f_a": 8.7, "Lambda": 7.1154e-3}), 14.0),
    (Potential(kind="starobinsky", params={"M": 1.0e-5}), 5.5),
    (Potential(kind="hilltop", params={"V0": 1.0e-12, "mu": 10.0 * M_PL_GEV}), 5.0),  # mu in GeV
], ids=lambda v: getattr(v, "kind", ""))
def test_m2s_trajectory_is_pytransports(pot: Potential, phi0: float) -> None:
    engine = pot.engine()
    ours = solve_trajectory(compile_potential(engine), dict(engine.params), phi0, N_after_end=0.0, n_out=200)
    assert ours.N_end_inflation is not None and ours.N_end_inflation > 10.0
    theirs = solve_trajectory_pytransport(pot, phi0, ours.N[:-1])
    for name in ("phi", "dphi_dN", "d2phi_dN2", "H", "epsilon"):
        a, b = getattr(ours, name)[:-1], getattr(theirs, name)
        np.testing.assert_allclose(b, a, rtol=1e-7, atol=1e-9 * np.max(np.abs(a)), err_msg=name)


def test_two_fields() -> None:
    """V = m₁²φ²/2 + m₂²χ²/2, PyTransport's own example, solved again with scipy."""
    m = np.array([9.0e-5, 1.0e-5])
    start = np.array([12.0, 12.0, 0.0, 0.0])

    def hubble(y: np.ndarray) -> float:
        return float(np.sqrt((0.5 * np.sum(y[2:] ** 2) + 0.5 * np.sum(m**2 * y[:2] ** 2)) / 3.0))

    def rhs(_: float, y: np.ndarray) -> np.ndarray:
        H = hubble(y)
        return np.concatenate([y[2:] / H, -3.0 * y[2:] - m**2 * y[:2] / H])

    N = np.linspace(0.0, 60.0, 61)
    ours = solve_ivp(rhs, (0.0, 60.0), start, method="DOP853", rtol=1e-11, atol=1e-18, t_eval=N)
    answer = run_gpl_tool(PYTRANSPORT, "background", {
        "potential": "double_quadratic", "parameters": m.tolist(), "fields": start[:2].tolist(),
        "velocities": start[2:].tolist(), "N": N.tolist(), "rtol": 1e-10}, timeout=300)
    assert answer.computed_by == "pytransport 3.0.0 (separate process)"
    np.testing.assert_allclose(answer.output["fields"], ours.y[:2].T, rtol=1e-6, atol=1e-7)
    np.testing.assert_allclose(answer.output["H"], [hubble(y) for y in ours.y.T], rtol=1e-6)


def test_an_expression_is_not_a_potential() -> None:
    with pytest.raises(GplToolError, match="KeyError"):
        run_gpl_tool(PYTRANSPORT, "background", {
            "potential": "f_0**2; system(\"id\")", "parameters": [], "fields": [1.0], "velocities": [0.0], "N": [0.0, 1.0],
            "rtol": 1e-8}, timeout=300)
