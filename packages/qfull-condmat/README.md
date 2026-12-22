# `qfull-condmat`

Condensed-matter domain plugin for QCompass. Module: `qfull_cm`.

## Domains

- Hubbard model (1D / 2D, exact diag for small systems; DMRG via
  tenpy for chains; quimb for tensor-network ansatz).
- Heisenberg model (XXZ, frustrated; tenpy; netket NQS planned as a separate
  process, P2-11).
- Out-of-time-order correlator (OTOC) — **Quantum-Echoes / Willow
  pattern** (Google Quantum AI and collaborators, "Observation of
  constructive interference at the edge of quantum ergodicity",
  *Nature* 2025, doi:10.1038/s41586-025-09526-6, arXiv:2506.10191). Classical
  reference: scipy time-evolution for short chains; netket NQS
  for >20 sites (planned as a separate process, P2-11).

## Backends

| Path | Backend | Module | Extra |
|---|---|---|---|
| Classical | quimb / tenpy / scipy | `classical.py` | `[classical]` |
| Classical NQS | netket — requires igraph (GPL), so no extra installs it; planned as a separate process (P2-11); not imported today | `classical.py` | none |
| Digital QPU | IBM Heron via qiskit-ibm-runtime | `quantum_ibm.py` | `[ibm]` |
| Analog QPU | QuEra Aquila via bloqade-analog | `quantum_analog.py` | `[analog]` |

## Boundary

This package MUST NOT import from `ucgle_f1` or any other `qfull_*`
sibling. CI enforces with both a grep guard and
`tests/test_boundary.py`.

## Audit

| Check | Description |
|---|---|
| S-cm-1 | Hubbard 4×4 (U=4) DMRG ground-state energy within 1 mHa of exact diag |
| S-cm-2 | Heisenberg chain L=10 (open) ED ground-state energy per site lies in [-0.50, -0.40]; the infinite chain has 1/4 - ln 2 = -0.4431 (cond-mat/9809163, Eq. 13) |
| S-cm-3 | OTOC fidelity vs classical reference within 5% on the L=8 short-chain reference |
| S-cm-4 | OTOC chain-length feasibility flag set when L > 24 (memory bound) |
| S-cm-5 | ProvenanceRecord present + classical_reference_hash recorded |

## Tests

```bash
uv run --package qfull-condmat pytest -q
mypy --strict src/qfull_cm
```
