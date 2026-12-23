"""The condensed-matter visualizer's arrays (P4-04).

* A chain's ground state: the energy of each bond and ⟨S^z⟩ of each site. The
  kernel diagonalises for eigenvalues only (its matrix would not fit twice), so the
  state comes from the same terms as a sparse matrix. Its energy must be the run's.
* The OTOC kernel's quantity for every distance, at every step or at
  :data:`MAX_STEPS` of them; the run keeps the last step at the last distance.

The work has a bound that no input of the run moves: the kernel raises its
propagator to a power, so a run of a million steps takes it no longer than one of ten.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import scipy.linalg
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from qcompass_core.viz import NothingToDraw, same
from scipy.sparse.csgraph import connected_components

from .classical import bond_terms
from .manifest import CondMatProblem, HeisenbergParams

_DENSE_MAX = 10          # sites: a dense solver gives every degenerate state
_LOWEST = 6              # states asked of the sparse solver
_DEGENERATE = 1e-8
_MAX_RESTARTS = 500      # of the sparse solver, about 10 s at L = 14; its default is 10 per basis state
MAX_STEPS = 128          # times of an OTOC run that are drawn


def _site(op: np.ndarray, site: int, L: int) -> sp.csr_array:
    left, right = sp.identity(1 << site), sp.identity(1 << (L - site - 1))
    return sp.csr_array(sp.kron(sp.kron(left, sp.csr_array(op)), right))


def _ground_states(H: sp.csr_array, L: int) -> tuple[float, np.ndarray]:
    """E₀ and an orthonormal basis of the ground states, as columns."""
    if L <= _DENSE_MAX:
        w, v = scipy.linalg.eigh(H.toarray())
    else:
        try:
            w, v = spla.eigsh(H, k=_LOWEST, which="SA", v0=np.ones(H.shape[0]), maxiter=_MAX_RESTARTS)
        except spla.ArpackNoConvergence as exc:
            raise NothingToDraw("The lowest states lie too close together to tell the ground state apart, "
                                "so none is drawn.") from exc
        order = np.argsort(w)
        w, v = w[order], v[:, order]
        if w[-1] - w[0] < _DEGENERATE:
            raise NothingToDraw("The ground state is more than five-fold degenerate, so no single state is drawn.")
    return float(w[0]), v[:, w - w[0] < _DEGENERATE]


def _mean(op: sp.csr_array, states: np.ndarray) -> float:
    return float(np.mean(np.sum(states.conj() * (op @ states), axis=0).real))


def _chain(p: HeisenbergParams, energy: float, notes: list[str]) -> dict[str, Any]:
    bonds = []
    for i, j, terms in bond_terms(p):
        h = sp.csr_array((1 << p.L, 1 << p.L))
        for coef, a, b in terms:
            h = h + coef * (_site(a, i, p.L) @ _site(b, j, p.L))
        bonds.append((i, j, h))
    H = sum((h for _, _, h in bonds[1:]), bonds[0][2])
    e0, states = _ground_states(H, p.L)
    same(e0, energy, "the ground-state energy")
    sz = np.array([[0.5, 0.0], [0.0, -0.5]])
    if states.shape[1] > 1:
        notes.append(f"The ground state is {states.shape[1]}-fold degenerate; the values are the mean over it.")
    # A ring is drawn as one; a chain on a line. The layout carries no length.
    if p.boundary == "periodic":
        angle = 2.0 * np.pi * np.arange(p.L) / p.L
        x, y = p.L / (2.0 * np.pi) * np.cos(angle), p.L / (2.0 * np.pi) * np.sin(angle)
    else:
        x, y = np.arange(p.L, dtype=float), np.zeros(p.L)
    spin = np.array([_mean(_site(sz, n, p.L), states) for n in range(p.L)])
    return {
        # Zero to the solver's rounding is zero: the drawing colours by sign.
        "sites": {"x": x, "y": y, "sz": np.where(np.abs(spin) < 1e-10, 0.0, spin)},
        "bonds": {"a": np.array([b[0] for b in bonds]), "b": np.array([b[1] for b in bonds]),
                  "energy": np.array([_mean(h, states) for _, _, h in bonds])},
    }


def _evolved(H: sp.csr_array, psi: np.ndarray, times: np.ndarray) -> np.ndarray:
    """``exp(iHt) psi`` for each time, a row each; real symmetric ``H``.

    ``H`` is diagonalised once, inside the blocks ``psi`` lies in (it conserves the total
    S^z), and every time is reached directly. So neither the number of steps nor their
    length adds work, which stays below that of the kernel's own diagonalisation.
    """
    _, block = connected_components(H, directed=False)
    inside = np.flatnonzero(np.isin(block, block[psi != 0]))
    w, v = scipy.linalg.eigh(H[inside][:, inside].toarray())
    out = np.zeros((len(times), len(psi)), dtype=complex)
    out[:, inside] = (np.exp(1j * np.outer(times, w)) * (v.T @ psi[inside])) @ v.T
    return out


def _otoc(problem: CondMatProblem, stored: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """|⟨V W_d(t)W_d(t) V⟩| in the kernel's state |0…0⟩, W on the site at distance d from V."""
    p = problem.otoc
    assert p is not None
    chain = HeisenbergParams(L=p.L, J=1.0, Jz=1.0, boundary="open")
    H = sp.csr_array((1 << p.L, 1 << p.L))
    for i, j, terms in bond_terms(chain):
        for coef, a, b in terms:
            H = H + coef * (_site(a, i, p.L) @ _site(b, j, p.L))
    sz = np.array([[0.5, 0.0], [0.0, -0.5]])
    distances = sorted({abs(n - p.operator_site) for n in range(p.L)})
    # W at distance d: the site on the side of the kernel's own W (the last one).
    site = {d: p.operator_site + d if p.operator_site + d < p.L else p.operator_site - d for d in distances}
    W = {d: _site(sz, site[d], p.L) for d in distances}
    psi = np.zeros(1 << p.L)
    psi[0] = 1.0
    psi = _site(sz, p.operator_site, p.L) @ psi
    steps = np.linspace(0.0, p.n_steps, min(p.n_steps, MAX_STEPS - 1) + 1).round()
    times = p.dt * steps
    if len(steps) <= p.n_steps:
        notes.append(f"Drawn at {len(steps)} of the run's {p.n_steps + 1:,} times, evenly spaced, with the first "
                     "and the last.")
    # W(t) = U W U† with U = e^{−iHt}, as in the kernel: the state goes back in time.
    values = np.array([[float(np.linalg.norm(W[d] @ state) ** 2) for d in distances]
                       for state in _evolved(H, psi, times)])
    last = distances.index(abs(p.L - 1 - p.operator_site))
    same(float(values[-1, last]), stored.get("otoc_magnitude"), "the OTOC magnitude at the last step")
    return {"otoc": {"times": times, "distances": np.array(distances, dtype=float), "intensity": values}}


def viz_arrays(problem: CondMatProblem, result: Any) -> dict[str, Any]:
    classical = (result.metadata or {}).get("classical") or {}
    notes: list[str] = []
    axis = {"label": "ground state", "unit": ""}
    if problem.kind == "heisenberg":
        assert problem.heisenberg is not None
        tree = _chain(problem.heisenberg, float(result.classical_energy), notes)
    elif problem.kind == "frustrated":
        f = problem.frustrated
        assert f is not None
        tree = _chain(HeisenbergParams(L=f.L, J=f.J1, Jz=f.J1, boundary="open"), float(result.classical_energy), notes)
        notes.insert(0, "The kernel solves the open J1 chain, without J2, and that is what is drawn.")
    elif problem.kind == "otoc":
        tree = _otoc(problem, classical, notes)
        axis = {"label": "t", "unit": "1/J"}
        notes.append("Taken in the fully polarised state: 1/16 at every time and distance, which says nothing "
                     "about scrambling.")
    else:
        raise NothingToDraw("This kernel computes one number, no state, so there is nothing to draw.")
    return {**tree, "attrs": {
        "domain": "condmat", "by": "qfull_cm.viz_arrays.viz_arrays",
        "detail": "The kernel's own Hamiltonian, solved again for the state behind the run's number.",
        "axis": axis, "notes": notes, "labels": {"bond_strengths": "energy of the bond, coupling units"},
    }}
