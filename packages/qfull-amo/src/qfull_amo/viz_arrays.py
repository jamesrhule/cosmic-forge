"""The AMO visualizer's arrays (P4-04).

* Rydberg array: each atom's Rydberg occupation ⟨n_i⟩ and the pair correlations
  ⟨n_i n_j⟩/(⟨n_i⟩⟨n_j⟩) in the ground state. The kernel diagonalises for
  eigenvalues only, so the state comes from the same terms as a sparse matrix;
  its energy must be the run's.
* Independent set: the set the kernel found.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import scipy.linalg
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from qcompass_core.viz import NothingToDraw, same

from .classical import rydberg_terms
from .manifest import AMOProblem, RydbergParams

_DENSE_MAX = 10       # atoms
_MAX_RESTARTS = 500   # of the sparse solver, about 10 s with 14 atoms; its default is 10 per basis state


def _positions(n: int, ring: bool) -> tuple[np.ndarray, np.ndarray]:
    """Unit spacing on a line or around a ring, the kernel's two geometries."""
    if not ring:
        return np.arange(n, dtype=float), np.zeros(n)
    angle, radius = 2.0 * np.pi * np.arange(n) / n, 0.5 / np.sin(np.pi / n)
    return radius * np.cos(angle), radius * np.sin(angle)


def _ground_state(p: RydbergParams, energy: float) -> np.ndarray:
    dim = 1 << p.L
    H = sp.csr_array((dim, dim))
    for coef, ops in rydberg_terms(p):
        term = sp.coo_array(ops[0])
        for m in ops[1:]:
            term = sp.kron(term, m, format="coo")
        H = H + coef * sp.csr_array(term)
    if p.L <= _DENSE_MAX:
        w, v = scipy.linalg.eigh(H.toarray())
    else:
        try:
            w, v = spla.eigsh(H, k=2, which="SA", v0=np.ones(dim), maxiter=_MAX_RESTARTS)
        except spla.ArpackNoConvergence as exc:
            raise NothingToDraw("The two lowest states lie too close together to tell the ground state apart, "
                                "so none is drawn.") from exc
        order = np.argsort(w)
        w, v = w[order], v[:, order]
    same(float(w[0]), energy, "the ground-state energy")
    if w[1] - w[0] < 1e-9:
        raise NothingToDraw("The ground state is degenerate, so no single state is drawn.")
    return np.asarray(v[:, 0])


def viz_arrays(problem: AMOProblem, result: Any) -> dict[str, Any]:
    classical = (result.metadata or {}).get("classical") or {}
    if problem.kind == "rydberg_ground_state":
        p = problem.rydberg_ground_state
        assert p is not None
        weight = np.abs(_ground_state(p, float(result.classical_energy))) ** 2
        # Atom i is excited in the basis states whose bit i, from the left, is 1.
        excited = np.array([(np.arange(1 << p.L) >> (p.L - 1 - i)) & 1 for i in range(p.L)], dtype=bool)
        n = np.array([float(weight[e].sum()) for e in excited])
        i, j = np.triu_indices(p.L, k=1)
        both = np.array([float(weight[excited[a] & excited[b]].sum()) for a, b in zip(i, j, strict=True)])
        x, y = _positions(p.L, p.geometry == "ring")
        return {
            "atoms": {"x": x, "y": y, "occupation": n},
            "pairs": {"i": i, "j": j, "g2": both / (n[i] * n[j])},
            "attrs": {
                "domain": "amo", "by": "qfull_amo.viz_arrays.viz_arrays",
                "detail": "The kernel's own Hamiltonian, solved again for the state behind the run's energy.",
                "axis": {"label": "ground state", "unit": ""}, "r_blockade": float(p.blockade_radius),
                "labels": {"positions": "lattice spacings"},
                "notes": [("Positions in units of the spacing. The blockade radius is the run's input; its repulsion "
                          "falls as the radius grows (see the result's note).")],
            },
        }
    p_mis = problem.mis_toy
    assert p_mis is not None
    chosen = np.zeros(p_mis.n_nodes, "uint8")
    chosen[list(classical["mis_set"])] = 1
    x, y = _positions(p_mis.n_nodes, ring=True)
    return {"atoms": {"x": x, "y": y, "chosen": chosen}, "attrs": {
        "domain": "amo", "by": "qfull_amo.viz_arrays.viz_arrays", "detail": "The set the run stored.",
        "axis": {"label": "solution", "unit": ""}, "labels": {"positions": "a drawing, no lengths"},
        "notes": ["Nodes of the graph on a circle: the problem has no positions. Highlighted: the independent set found."],
    }}
