# UCGLE-F1 — Python backend

Scalar–Gauss-Bonnet–Chern-Simons (sGB-CS) gravitational leptogenesis
simulator with a co-located agent orchestrator (M8).

The companion TypeScript frontend lives in the repository root (`/src`).
This package lives under `/backend` and follows a Python **src layout**
(`backend/src/ucgle_f1/...`). The two are kept in separate directories
so that `pyproject.toml` / `src/ucgle_f1/` does not collide with the
React project.

## Modules

| ID | Package                    | Purpose                                           |
|----|----------------------------|---------------------------------------------------|
| M1 | `ucgle_f1.m1_background`   | Friedmann background (astropy + scipy)            |
| M2 | `ucgle_f1.m2_scalar`       | Scalar EOM (sympy → JAX / numpy)                  |
| M3 | `ucgle_f1.m3_modes`        | Chiral tensor modes + F_GB (diffrax, Bogoliubov)  |
| M4 | `ucgle_f1.m4_anomaly`      | ⟨RR̃⟩ → ΔN_L (adiabatic subtraction)              |
| M5 | `ucgle_f1.m5_boltzmann`    | ΔN_L → η_B with ULYSSES (extra `boltzmann`)       |
| M6 | `ucgle_f1.m6_gw`           | h²Ω_gw(f), χ(f), detectors, tensor CMB (CAMB)     |
| M7 | `ucgle_f1.m7_infer`        | Hydra/OmegaConf configs + Cobaya/bilby inference  |
| M8 | `ucgle_f1.m8_agent`        | Agent orchestrator (FastAPI + MCP tools)          |

## Validation benchmarks

Physics references are keyed by arXiv ID in
`src/ucgle_f1/m8_agent/bibliography.json`:

- **V2** Kawai & Kim, [1702.07689](https://arxiv.org/abs/1702.07689)
- **V3** Kamada et al., [2007.08029](https://arxiv.org/abs/2007.08029)
- **V4** [2412.09490](https://arxiv.org/abs/2412.09490)
- **V5** [2403.09373](https://arxiv.org/abs/2403.09373)

## Inference

`ucgle-f1 posterior backend/configs/posterior_v2.yaml --out <directory>` samples the posterior
of V2's f_a, Λ and N_e with bilby and Cobaya. A fixed seed reproduces it. The likelihood is that of
the measured A_s, n_s and r; η_B is refused, so it is not in it. The result, how to run it and where
the samples are stored: `backend/posterior/README.md` and `docs/book/posterior.md`.

## Install

```bash
pip install -e "backend[dev,jax,cosmo]"
```

With the extra `jax` M3 solves its modes at `high` with diffrax's Kvaerno5, on the
GPU if JAX finds one, and with scipy otherwise; `timing.m3_solver` and
`timing.m3_device` of a result say which. `ucgle-f1 gpu-check` times a `high` run
and compares the two (`docs/architecture/gpu-scaling.md`).

Heavy optional backends (`ulysses`, `camb`, …) are pulled in by extras — see
`pyproject.toml`. Some backends are not installed by any extra (PLAN R11; see
`docs/qcompass/optional-backends.md`):

- CosmoGW (GPL), PTAfast and GWBird (both need GPL healpy) and PyTransport
  (GPL source files) run as separate processes under `gpl-runners/`; the
  engine computes with the table they produced and never imports them.
- Cobaya requires GPL py-bobyqa. `m7_infer/inference.py` runs it as a separate
  process from `gpl-runners/cobaya` and never imports it.
- classy (CLASS): LGPL since 3.4.5.0, without a Linux wheel. Nothing imports
  it; CAMB gives the tensor CMB spectra.
- The vLLM server runs as its own process; the `vllm` provider reaches it over
  HTTP at `$VLLM_URL`.

## Audit invariants

- **S1–S15** are computed by `src/ucgle_f1/m7_infer/audit.py` for every run.
  Each compares the run with something it was not computed from, and can
  fail (`tests/unit/test_strict_checks.py`). On the shipped configuration
  S6, S8, S9, S11 and S14 fail, each with its reason in the notes.
  `backend/audit/physics/` runs them through the full M1–M7 pipeline and
  is frozen (`golden.lock`). A `FAIL` verdict tells the agent
  that its run does not meet that check — it is
  part of normal operation, not a bug.
- **A1–A9** live under `backend/audit/agent/` — agent-orchestrator
  invariants (schema validity, citation integrity, sandbox
  containment, determinism, audit preservation under patches,
  run traceability, the HTTP routes, auth and tenancy, metrics).

Run the full audit with

```bash
pytest backend/audit -q -m "not slow"       # ~3 min on a laptop CPU
pytest backend/audit -q                     # includes hypothesis stress tests
```

The book in `docs/book` shows what the engine computes for V2, with the values
of these checks and η_B's budget. Its first page says how to build it.

### Precision ladder

| precision    | n_k | k-range       | rtol / atol   | unitarity escalation |
|--------------|----|---------------|---------------|----------------------|
| `fast`       | 8  | [1e-1, 1e+1] | 1e-8 / 1e-10  | 1e-4 (skip mpmath)   |
| `standard`   | 16 | [1e-2, 1e+2] | 1e-8 / 1e-10  | 1e-4 (skip mpmath)   |
| `high`       | 64 | [1e-3, 1e+3] | 1e-10 / 1e-12 | 1e-12 (mpmath dps=50)|

η_B is not published today. The pipeline refuses it and gives the reason in
`RunResult.eta_B.refusal`: at every precision, n_L is not converged at the UV
end of the k band (P1-04). The value it is compared with, 6.1×10⁻¹⁰, is the observed
baryon asymmetry (Planck 2018, [1807.06209](https://arxiv.org/abs/1807.06209)),
not a Kawai–Kim prediction: V2 gives no η_B value. The smoke-test
configurations in `backend/configs/` use `precision='fast'` so tests
complete in CI budget; use `high` for the widest k band.

### Uncertainty budget

`RunResult.eta_B.budget` is computed in every run, relative to η_B, and η_B is
refused above 0.5 %. `eta_B.budget_components` lists what it adds up from: the
k grid and the background halved, tolerances ten times looser, V3's minimal
against its adiabatic subtraction, the washout, and the inputs. A component
that could not be computed is `null`, and so is the total. On the shipped
configuration the total is 9.7×10⁵ at `fast`, 886 at `standard` and 3.0 at
`high` (`docs/build/evidence/P1-07.md`).

An input counts as exact unless the configuration states its uncertainty, one
standard deviation in the input's own unit:

```json
"inputUncertainties": {"reheating.T_reh_GeV": 1e7, "potential.params.f": 1e17}
```

The run then draws those inputs 16 times. `couplings.{xi,theta_grav,f_a,M1}`,
`reheating.T_reh_GeV` and the potential's own parameters are accepted. A stated
parameter of the potential, or ξ, costs 16 more solutions of M4's band.

## Agent orchestrator (M8)

```bash
ucgle-f1-agent --host 127.0.0.1 --port 8787
```

Exposes:

- `GET  /openapi.json`                   – HTTP schema
- `GET  /mcp/tools`                      – MCP tool spec
- `POST /v1/chat`                        – streaming chat (SSE)
- All tools at `/tools/{family}/{name}`  – one-shot invocations

`backend/docs/agent_demo.ipynb` is the walkthrough of these tools: a question, a
plan, an approved run on a worker, its checks, and a patch for review. It calls
no language model. It runs from its first cell to its last with a throwaway
database, and `docs/book` shows it with its output.
