# `qcompass` — meta-package

PROMPT 10 v2 §E. `pip install qcompass` pulls the seven qfull-*
domain plugins plus the qcompass-core / qcompass-router /
qcompass-bench layer. Use this when you want them in one
install. Per-domain installs (`pip install
qfull-chemistry`) remain available for slimmer footprints.

## Quick start

```python
from qcompass import (
    Manifest, BackendRequest,
    get_simulation, list_domains,
    run_benchmark_suite,
    run_verdict,
)

print(list_domains())            # the seven domains below, and "null"

sim_cls = get_simulation("chemistry")
manifest = Manifest(
    domain="chemistry", version="1.0",
    problem={"molecule": "H2", "basis": "sto-3g"},
    backend_request=BackendRequest(kind="classical"),
)
result = sim_cls().run(sim_cls().prepare(manifest), backend=None)

# Particle-suite benchmark across hep + nuclear bundled fixtures.
report = run_benchmark_suite("particle", providers=["local_aer"])

# Phase-3 descope-or-commit verdict.
verdict = run_verdict(cutoff_days=90)
```

## Optional extras

- `qcompass[ibm]` — qiskit + qiskit-aer + qiskit-ibm-runtime
- `qcompass[azure]` — azure-quantum
- `qcompass[tn]` — quimb + tensornetwork
- `qcompass[chem]` — pyscf
- `qcompass[ft]` — Microsoft's Quantum Resource Estimator, run on
  your machine (`qdk`, MIT; no Azure account, telemetry switched
  off). Fault-tolerant plans work without it, from a rough closed
  form that they name.

## Included domains

Each is pending its Phase-3 verdict. The `phase3-verdict` workflow
evaluates them every month; none has met all four of its criteria
yet, so none is described as delivered.

- `chemistry` (`qfull-chemistry`): verdict pending
- `condmat` (`qfull-condmat`): verdict pending
- `amo` (`qfull-amo`): verdict pending
- `hep` (`qfull-hep`): verdict pending
- `nuclear` (`qfull-nuclear`): verdict pending
- `gravity` (`qfull-gravity`): verdict pending
- `statmech` (`qfull-statmech`): verdict pending

The cosmology domain (`cosmology.ucglef1`, frozen at
`ucglef1-v1.0.0`) is not part of this package. It runs from the
repository's `backend/`, and its verdict is pending too.
