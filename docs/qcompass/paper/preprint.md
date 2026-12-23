# QCompass: a multi-domain quantum + classical research workbench

_arXiv preprint skeleton — PROMPT 10 v2 §E. Sectioning + section
prompts only; numerical claims land when the Phase-3 verdict
flips each domain to DELIVERED._

## Abstract

QCompass is a vendor-neutral protocol layer + router + benchmark
harness + frontend visualizer for quantum + classical research.
The reference cosmology kernel (UCGLE-F1) computes chiral
gravitational-wave modes on a natural-inflation background with
Kawai and Kim's potential [`qcompass-cosmology-kawaikim-2019`],
and the gravitational lepton number with a fourth-order adiabatic
subtraction [`kamada-2020`]. A second route to that number, with its
own mode solver but the same background, quantisation and
counterterm, agrees with the first to 5.4e-7, 1.8e-7 and 1.75e-6 at
the kernel's three precision settings
(`docs/build/evidence/P1-04.md`). The kernel publishes no baryon
asymmetry η_B: the lepton number is not yet converged at the UV end
of the momentum band, so η_B is refused with that reason. The value
it would be compared with, 6.1e-10, is the observed one
[`planck-2018-vi`]; Kawai and Kim give no η_B value. Seven
additional domain plugins (chemistry, condensed matter, high-energy
physics, nuclear, AMO, gravity, statistical mechanics) follow the
same protocol contract, share the cost-aware router and the
bundled-manifest leaderboard, and flow into a single
particle-research-aware visualizer.

## 1. Introduction

- Motivation: today's quantum runs scatter across vendor SDKs
  with incompatible provenance fields; researchers cannot
  reproduce a peer's run without rebuilding the harness.
- Contribution: (1) a single Pydantic protocol every plugin
  satisfies, (2) a cost-aware router with per-tenant budgets,
  (3) a Phase-3 descope-or-commit verdict pipeline that prevents
  silent abandonment.

## 2. Architecture

- 2.1 Protocol layer (`qcompass-core`)
- 2.2 Router + free-tier preference
- 2.3 Bench + bundled manifests
- 2.4 Visualization (`cosmic_forge_viz`) + per-domain frame schemas
- 2.5 Auth + tenancy
- 2.6 Observability + Prometheus metrics

## 3. Domains

For each domain: kinds, classical reference, per-domain audit
contract. Tables of pinned numerical results (chiral condensate for
HEP, etc.) cite the per-domain references in the bibliography. The
cosmology table holds mechanism quantities only, those of
`docs/build/evidence/P1-08.md`, printed by
`backend/scripts/p108_measure.py`; it has no η_B row, because the kernel
refuses η_B.

## 4. Phase-3 verdict pipeline

The four delivery criteria (≥3 reproducible classical*reference*
hash records, quantum advantage at the same wallclock, peer-
reviewed citation, audit green ≥30 days). Failure mode: auto-PR
moves the source tree to `research/packages/` while preserving the
audit trail.

## 5. Reproducibility

- Freeze contract on `backend/audit/physics/`.
- Provenance sidecars per run.
- Per-tenant budget enforcement.

## 6. Limitations & future work

- The fault-tolerant resource estimates come from Microsoft's Quantum
  Resource Estimator, run locally, or from a rough closed form when
  that has no answer. No circuit is compiled for them.
- Live cloud runs require credentials the bench harness does not
  bundle.

## References

See `references.bib`. Peer-reviewed per-domain entries match the
verdict pipeline's `qcompass-<domain>` namespace; preprints and method
references have keys outside it.

---

_Compile: this preprint will be rendered to LaTeX via Pandoc when
the `release-please` workflow ships v1.0.0._
