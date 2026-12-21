<!--
PROMPT 10 v2 §C — physics-reviewed PR template.

This template MUST be used for any PR that touches
`backend/audit/golden.lock`. The drift-alarm workflow refuses to
merge such a PR unless the `physics-reviewed` label is present;
this template captures the audit trail the reviewer needs.

Pick this template when opening the PR by appending
`?template=physics-reviewed.md` to the PR URL.
-->

## Why this PR moves the freeze

<!-- One paragraph: which calibration / measurement / numerical
fix is the bump anchored to? Cite the benchmark evidence + commit
SHA + reproduction command. -->

## Benchmark evidence (V1-V8) and the observed η_B

V1-V8 are benchmark papers. The observed η_B (Planck 2018) is an
observation, not a prediction of any of them, so it has its own row (OBS).
Say "not computed" where the engine computes nothing for a row, and give
the committed script behind each number.

| Row | Previous | This PR | Δ   | Notes                                                                                 |
| --- | -------- | ------- | --- | ------------------------------------------------------------------------------------- |
| V1  |          |         |     |                                                                                       |
| V2  |          |         |     | mechanism quantities only (n_s, m, onset, Ξ); no η_B value in the paper               |
| V3  |          |         |     |                                                                                       |
| V4  |          |         |     |                                                                                       |
| V5  |          |         |     |                                                                                       |
| V6  |          |         |     |                                                                                       |
| V7  |          |         |     |                                                                                       |
| V8  |          |         |     |                                                                                       |
| OBS |          |         |     | observed η_B (Planck 2018, 6.1e-10) against the run's η_B, or refused with the reason |

Reproduction:

```bash
cd backend
PYTHONPATH=src uv run pytest audit -q -m "not slow"
dirhash -i '*.pyc' '__pycache__' '.pytest_cache' \
  --algorithm sha256 backend/audit/physics
```

## S1-S15 changes documented per check

For every per-check delta the bump introduces:

- **S1 — <name>**: <was → is, why>
- **S2 — <name>**: <unchanged | was → is + why>
- **S3 — <name>**: ...
- **S4 — <name>**: ...
- **S5 — <name>**: ...
- **S6 — <name>**: ...
- **S7 — <name>**: ...
- **S8 — <name>**: ...
- **S9 — <name>**: ...
- **S10 — <name>**: ...
- **S11 — <name>**: ...
- **S12 — <name>**: ...
- **S13 — <name>**: ...
- **S14 — <name>**: ...
- **S15 — <name>**: ...

## Sign-off

- [ ] Physics reviewer: <handle> — <date>
- [ ] The benchmark evidence (V1-V8) is no worse than before on every row
      the engine computes, and every "not computed" row says so.
- [ ] The OBS row compares with the observed η_B (Planck 2018) or gives
      the refusal and its reason; neither is counted as a V1-V8 result.
- [ ] Every changed S-check carries a one-line rationale.
- [ ] `physics-reviewed` label applied (CI blocks otherwise).
- [ ] `acceptance/sprint1-baseline.log` appended with the
      old / new dirhash + reviewer handle.

<!--
Reminder: this is the ONLY supported path through which the
freeze can move. The drift-alarm workflow enforces the label;
merging without it is impossible.
-->
