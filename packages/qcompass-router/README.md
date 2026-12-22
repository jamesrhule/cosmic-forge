# `qcompass-router`

Cost-aware backend router for the QCompass workspace. Module:
`qcompass_router`. Promoted from skeleton in PROMPT 6A; PROMPT 6B
adds live pricing fetchers, the calibration drift cache, transform
adapters, and the full A-router-1..6 audit.

## Surface (PROMPT 6A)

```python
from qcompass_router import (
    Router, RouterRequest, RoutingDecision,
    pricing_stub, list_providers,
)

router = Router()                    # auto-discovers every adapter
decision = router.decide(RouterRequest(
    circuit_qasm="...",
    shots=4096,
    budget_usd=0.0,                  # → local_aer
))
print(decision.provider, decision.backend, decision.cost_estimate_usd)
```

`RouterRequest` is the router's own request envelope. It is
INTENTIONALLY a separate type from `qcompass_core.BackendRequest`
(the existing manifest envelope) — the qcompass-core type stays
byte-stable so every qfull-* plugin keeps working unchanged. The
router consumes `RouterRequest` directly; downstream calls into
qcompass-core's M14 router still use `BackendRequest`.

## Boundary

This package MUST NOT import from `ucgle_f1` or any `qfull_*`. The
parametric CI step in `.github/workflows/ci.yml` (with empty
`boundary_module` for `qcompass-*` rows) enforces it, plus
`tests/test_boundary.py` walks the source tree on every run.

## Provider adapters

Nine adapters under `src/qcompass_router/providers/`. Importing them needs no
SDK; `is_available()` says whether a provider can be quoted (its SDK is there),
`can_submit()` whether a job could be sent now (its keys are too).

| Adapter | Runs | SDK (extra) | Keys (environment) |
|---|---|---|---|
| `local_aer` | gate circuits here | qiskit-aer (`[ibm]`) | none |
| `local_lightning` | gate circuits here | pennylane-lightning (`[lightning]`) | none |
| `ibm` | `SamplerV2`, `EstimatorV2` | qiskit-ibm-runtime (`[ibm]`) | `IBM_QUANTUM_TOKEN`, `IBM_QUANTUM_INSTANCE` |
| `braket` | gate circuits | amazon-braket-sdk (`[braket]`) | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` |
| `quera` | analog programs, through Braket | the same (`[quera]`) | the same |
| `azure` | IonQ and Quantinuum targets | azure-quantum (`[azure]`) | the four `AZURE_QUANTUM_*`, `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_CLIENT_SECRET` |
| `ionq` | gate circuits, REST v0.4 | ionq-core (`[ionq]`) | `IONQ_API_KEY` |
| `iqm` | gate circuits on Resonance | iqm-client (`[iqm]`) | `IQM_TOKEN`, `IQM_SERVER_URL` (`https://resonance.iqm.tech`) |
| `pasqal` | analog programs | pulser, pasqal-cloud (`[pasqal]`) | `PASQAL_PROJECT_ID`, `PASQAL_USERNAME`, `PASQAL_PASSWORD` |

```python
from qcompass_router.providers import IonQAdapter

adapter = IonQAdapter()
handle = adapter.submit(openqasm_text, shots=100, backend="simulator")
handle.to_dict()                 # JSON: keep it, any process can go on from it
adapter.status(handle).state     # one request, never waits
adapter.result(handle).counts    # or .probabilities, .expectation_values, .raw
adapter.cancel(handle)
```

- **Programs.** Gate circuits are OpenQASM 2 or 3 text or a Qiskit circuit, with
  measurements at the end. Analog programs are `AnalogProgram` (atom positions
  and one global drive) or its JSON. Each adapter writes them in its provider's
  language; a user's text reaches no provider's parser.
- **Counts** are what the provider counted. Their keys are Qiskit's (the last
  classical bit first), or atom by atom for analog programs. IonQ's ideal
  simulator returns probabilities only, and then `counts` is `None`.
- **Errors.** `SubmitRejected`: the provider created nothing. `SubmitUnknown`:
  it may have; use `find()` with the same `client_token`, and submit again with it
  only if `adapter.idempotent`. A repetition that is refused is `SubmitUnknown` too.
- **A Braket simulator is billed for the time it runs**, and Braket has no time limit for
  one. `handle.metadata["max_runtime_s"]` says when to `cancel()` it: one minute is
  reserved. The QCompass worker does that; code that calls `submit()` itself has to.
- **Which backends.** A retired device (`BraketAdapter.retired`,
  `IonQAdapter.retired`, `AzureAdapter.retired`) keeps its seed price for
  comparison and refuses jobs. `ibm_heron` and `ibm_eagle` are processor families;
  a job goes to the family's least busy device.

### What a job may cost

`QCOMPASS_MAX_LIVE_SPEND_USD` (default 0) caps the price of all live jobs ever
sent. `submit()` reserves a job's price in `public.qpu_spend_ledger` before it
calls the provider, so no path goes around it. A target is free only if its
provider says so (`spend.FREE_TARGETS`, or the plan IBM reports for the
instance), or if the operator states a free plan in
`QCOMPASS_FREE_PLAN_PROVIDERS` (IQM Starter, which its API does not report). A
price counts only if the seed names its source. Anything else is refused.

### Tests and recordings

`tests/cassettes` holds four kinds of recordings, each labelled in its sidecar:
`live` (our runs, written by `.github/workflows/live-providers.yml` only; none
yet), `upstream` (published by Microsoft and Qiskit; `NOTICE`), `published` (an
excerpt of AWS's public price list, read without an account) and `replica`
(our adapters against `tests/providers/replica.py`: **synthetic**, no provider
involved). `QCOMPASS_PROVIDER_REPLICA_URL` points the adapters at a running
replica for local development; their results then say `origin="replica"`, and
production refuses the variable.

## Prices, bills and free tiers

- `fixtures/pricing_seed.yaml` is the package's price table. An entry with
  `price_source` was read from the document it names; every other rate is a planning
  estimate and authorises no spending. `pricing_stub.estimate(provider, backend, shots)`
  gives the dollar figure.
- `price_lists.py` reads what a provider publishes for machines. That is Amazon's price
  list and no other. `PricingEngine.refresh_live(...)` caches it, with
  `QCOMPASS_PRICING_LIVE=1` only. `Cost.source` is `"live"` only for a backend whose own
  price was read from it; `Cost.notes` says what an estimate had to assume.
- `reconcile.py` compares an estimate with what the provider says the job cost
  (`CloudAdapter.bill`). `python -m qcompass_router.reconcile report` prints it.
- `free_tier.py` keeps each account's allowances, with the day each use comes back.
- `python -m qcompass_router.seed_review --fetch` is the quarterly review.

`docs/qcompass/quantum-hardware.md` has the operator's side.

## Calibration

- `calibration_pull.pull(cache)` reads every provider's own calibration
  (`CloudAdapter.read_calibration`) into Postgres, one snapshot a day per device. The
  worker's daily job `calibration.pull` runs it.
- `calibration_sources.py` has one parser per format. A figure that is not published, or
  has no stated unit, is None.
- `calibration.assert_no_drift(cache, provider, backend)` is the gate, and the text of
  `calibration.py` states its rule. `Router(calibration=cache)` leaves a drifting backend
  out and takes the next best; an adapter with `calibration=cache` refuses to send.
- `fixtures/calibration_seed` holds typed-in examples. They are stored with
  `origin="seed"` and never count.
- `tests/test_calibration_recorded.py` replays 1027 recorded days of four IBM processors.

## Audit (PROMPT 6A)

Five tests under `tests/`:

- `test_provider_soft_import.py` — every adapter importable
  without its SDK; `is_available()` returns False without it.
- `test_router_local_aer.py` — `budget=0` resolves to
  `local_aer`.
- `test_router_real_hw_no_budget.py` — `budget=0,
  require_real_hardware=True` raises `BudgetExceeded`.
- `test_router_paid_cheapest.py` — mocked pricing where IBM Heron
  is cheaper than IonQ Forte; `budget=$50` selects Heron.
- `test_router_preferred_filter.py` — `preferred_providers=["braket"]`
  excludes IBM even when it would otherwise win.

Plus `test_boundary.py` for the import guard.

## PROMPT 6B preview

- Live pricing (AWS's list) behind an SSL-pinned
  httpx client. Cached in Postgres (`public.router_pricing_cache`) when
  an engine is injected (`PricingEngine(engine=…)`, as the API and
  worker do); the standalone library falls back to
  `~/.cache/qcompass/pricing/`.
- Free-tier ledger: in memory, or persisted per provider account in
  `public.router_free_tier_ledger` via `FreeTierLedger.persisted(engine)`.
- Calibration drift cache in Postgres
  (`public.router_calibration_daily` / `router_calibration_devices`;
  `CalibrationCache(engine)`, or `DATABASE_URL`); 7-day median + 3σ
  rejection, `CALIBRATION_DRIFT` when nothing else meets the request.
- Transform stack: see "Circuit transforms".
- Audit suite `A-router-1..6` enforcing the full contract.

## Circuit transforms

`apply_transforms(circuit, names, parameters=..., observables=...)` makes a circuit
shallower or narrower before it is sent. The extra `transforms` installs what it
needs, and the API and worker images have it.

| Name | Library | Needs | Gives | Costs |
|---|---|---|---|---|
| `pytket` | pytket | | the same circuit with fewer gates | nothing |
| `aqc_tensor` | qiskit-addon-aqc-tensor | better with an `ansatz`, a shallower circuit to start from | a circuit for almost the same state | the fidelity it records; minutes from about ten qubits |
| `obp` | qiskit-addon-obp | `observables` | a shorter circuit, larger observables | at most `threshold` of error; more bases to measure |
| `mpf` | qiskit-addon-mpf | `observables`, `family` (the circuit for any number of steps) and `steps` | several shallow circuits with weights | shots; no error bound |
| `cutting` | qiskit-addon-cutting | `observables` | many narrow circuits | shots, exponentially in the number of cuts; some circuits measure before the end, which only the local simulator runs |

`mpf` has to be the first and `cutting` the last. The result is a circuit where that
is the whole answer, and otherwise a `Program`: run each of its `circuits()` and give
the counts to `expectation_values()`. `Router.plan` returns the decision and this
program; `Router.decide` returns the decision only.

Every call returns one `TransformRecord` per transform.

- `applied` is false when nothing changed, and `notes` says why: no observables, a
  result that is not shallower, a fidelity that was not reached, cuts that are too
  expensive. The circuit then comes back as it was given.
- `depth_*` counts layers in the gates the adapters send, `compiled_*` after Qiskit's
  own compiler at its default level. A gain in the first only is one a compiler makes
  anyway. On the bench circuits that is all pytket gives.
- `error_bound` is how far an expectation value can move, `sampling_overhead` the
  factor on the shots, `fidelity_loss` what was measured, not what was asked for.

`error_mitigation_config(decision)` puts the records into
`ProvenanceRecord.error_mitigation_config`; `ucgle_f1.qpu_jobs.enqueue_qpu_job` takes
it beside the transformed circuit, and the run's provenance keeps it.

`docs/build/evidence/P2-04.md` has the measured depths; `scripts/transform_depths.py`
measures them again.

mpf, obp, cutting and qiskit-addon-utils are archived upstream at the beginning of
2027, and aqc-tensor 0.3.2 is the last release under that name (it goes on as
`qiskit-aqc`). They need Qiskit 2. The versions are pinned.

## Fault-tolerant plans

```python
from qcompass_core import LogicalCounts
from qcompass_router import surface_code_compile

plan = surface_code_compile(LogicalCounts(100, toffoli_count=10**9))
print(plan.provider, plan.physical_qubits, plan.wallclock_s, plan.logical_error_rate)
```

`surface_code_compile` also takes a Qiskit-style circuit. The physical
numbers come from Microsoft's Quantum Resource Estimator, run on your
machine (`qcompass-router[ft]`, no Azure account), and from a closed form
when that has no answer: it is not installed, no code distance meets the
error budget, or the run is longer than it can count. `provider` names the
one that ran, `notes` says why the other did not and what was assumed.

`qfull_chem.femoco_ft` and `qfull_hep.ft` compute the logical counts of
FeMoco and of lattice QED (1+1D and 3+1D) from the formulas of the papers
they cite. `ft.PINNED_TEST_VECTORS` holds what those papers print next to
what is computed here, labelled.
