# Loop log

One line per iteration (LOOP.md §3): UTC start–end | selected | result | closed n/77 | head.

- 2026-12-21 21:18–22:43 | Gate 1 (§5): final reviews read, loop installed (Decision 25) | 6 HIGH, 21 MEDIUM open; fix lanes start | closed 20/77 | 3c0f28a
- 2026-12-21 22:47–22:54 | red required check (§3.2b): cosmology domain visualizer 404; ledger fold | fixed, r16-claims-1 closed | closed 20/77 | 2aa63f6
- 2026-12-21 22:53–12-22 05:51 | Gate 1 (§5.2–5.4): 9 lanes merged (DB, API, CITE, PHYS, OPS, FE, RESULTS, Decision 23, R5-CAPS), each verified; rebaseline (c) | no HIGH or MEDIUM open | closed 20/77 | c27fc7b
- 2026-12-22 05:52–07:08 | Gate 1 (§5.3–5.5): verification pass, four MEDIUM fixed (Python 3.12, CPU watcher, sign-out, optional form fields), GATE-1.md | CI 16/16 on 48c15b0 | closed 20/77, P0-04 gap closed | 48c15b0
- 2026-12-22 07:30 | Gate 1 PASSED: PR #5 merged into main @ c849377; Wave 2 opened on build/w2-integration, scouting merged | closed 20/77
- 2026-12-22 09:05 | PR #6 merged into main @ 182d3fc: a run's geometry was evaluated as code in the worker (HIGH, older than W1); W2 opening lanes running (base, res-backend, res-frontend, harness) | closed 20/77
- 2026-12-22 13:22 | W2 (§3.4, §3.2b): res-frontend, P1-10 and W2-BASE merged; one red backend check on a3c969d fixed (a test role without a password); lanes res-backend, viz, physics, router running | closed 21/77
- 2026-12-22 14:43 | W2 (§3.4): res-backend and g2-ecp merged, ledger folded to Decision-by-build 145; 43 of W1's residuals closed; lanes viz, physics, router, physics-gw running | no HIGH or MEDIUM open | closed 21/77
- 2026-12-22 19:34 | W2 (§3.1): resumed after a usage limit and a container restart; nothing lost; P1-06 merged with one MEDIUM open; five lanes resumed from their journals | closed 22/77
- 2026-12-22 21:17 | W2 (§3.2, §3.4): g2-gw-features fixed and merged; the red gpl-runners check on c9c7659 was a test stand-in, fixed; physics verified (two MEDIUM, repair running); lanes viz, router, science, inference running | closed 22/77
- 2026-12-22 21:57 | W2 (§3.4): es-toolkit advisory fixed (required check green again); lane router merged with its last race closed (a second paid submission); P2-03 DONE, P2-01 and P2-02 wait for provider keys (`live-environment`) | closed 25/77
- 2026-12-22 22:55 | W2 (§3.4): a deployable qpu worker (off by default); ledger folded to Decision-by-build 200; lane viz verified (four MEDIUM, repair running); lanes physics, science, inference running | closed 25/77
- 2026-12-23 01:50 | W2 (§3.4): lane physics merged after its recheck (P1-05, P1-07 DONE; P1-08 OPEN-WITH-GAP, derived independently); F_GB refused where the trajectory does not resolve a ripple; viz in recheck, science in repair (two HIGH found by its verifier), inference on P1-11 | closed 28/77
- 2026-12-23 02:31 | W2 (§3.4): lane viz merged after its recheck (P4-03, P4-04, P4-05 DONE); g2-background-join closed (one expansion history per run), no MEDIUM open; two clashes between lanes found and fixed; next the R19 rebaseline; science in repair, inference on P1-11 | closed 31/77
- 2026-12-23 03:58 | W2 (§3.2, §3.4): P1-12 merged (the physics freeze moved, drift alarm green on the new hash); red checks fixed at their cause (a plugin option, four CodeQL alerts, processor-dependent residuals, a SIGPIPE race, a seam test); ledger folded to Decision-by-build 281; science in recheck, inference on P1-11 | no HIGH or MEDIUM open | closed 32/77
- 2026-12-23 04:16 | W2 (§3.4): lane science merged after its recheck (P2-04, P2-05, P2-06 DONE), one MEDIUM of the recheck fixed by the coordinator (rounding decided whether a transform is exact); inference on P1-11 | no HIGH or MEDIUM open | closed 35/77
- 2026-12-23 05:08 | W2 (§6): paused by James; ledger folded to Decision-by-build 311; a memory test and P1-12's evidence corrected; three faults on the cosmology pages fixed before the rebaseline; lane inference implemented and pushed, its verifier stopped and to be run again | no HIGH or MEDIUM open | closed 35/77
