# W2 lane router (`build/w2-router`)

## P2-01: real provider submission

Evidence, with the provider table: `docs/build/evidence/P2-01.md`.

| Part of the ticket | State |
|---|---|
| No `NotImplementedError` in `providers/`; submit, poll, cancel, result for seven cloud adapters | done |
| Handles in Postgres (`public.qpu_jobs`), `qpu.submit` and `qpu.poll` in the worker | done |
| The router refuses a job that would cross `QCOMPASS_MAX_LIVE_SPEND_USD` (R8) | done |
| "Each adapter runs a Bell job against its provider's simulator through recorded cassettes" | Azure (both targets): through Microsoft's recordings. The other five: replicas and local simulators only; BLOCKED-ON-JAMES for their keys |
| The `live` job | written; never run. BLOCKED-ON-JAMES for the environment `live` and its keys |
| CI jobs `providers` and `qpu worker image` | CI-PENDING: they first run on GitHub |

### Where the recorded text was wrong or short

- **The `ionq` package does have a licence.** The scouting pass said it states none. Its metadata names none, but the wheel of 0.0.0a15 holds the Apache-2.0 text, "Copyright 2024 IonQ Quantum, Inc.". It is unusable for another reason, below (decision 2).
- **Recordings of a real provider simulator do exist.** The scouting pass had Azure as "replica only". Microsoft published VCR recordings of real Azure Quantum jobs until azure-quantum v3.5.0 (MIT). Two of them are vendored, and our adapter replays them end to end.
- **`resonance.meetiqm.com` (PROGRESS) is out of date.** iqm-client 34.0.3 says "Use https://resonance.iqm.tech". PROGRESS is the coordinator's; `pricing.py` still has the old host in its endpoint list, which is P2-02's.
- **PROGRESS says live paths stay off until the cap is set.** PLAN R8 says the default 0 allows free targets. The code follows PLAN.

### Defects found on the way

- **Three adapters could never be available.** `is_available()` imported `iqm_client`, `ionq` and `bloqade_analog`. The first and last do not exist in the locked packages (the modules are `iqm.iqm_client` and `bloqade.analog`), so the router never offered IQM, IonQ or QuEra, whatever was installed.
- **The router promised hardware without an account.** With the SDKs installed and no keys, `budget_usd=0, require_real_hardware=True` returned an IBM device "on the free tier". It now needs the account's keys.
- **Two simulators returned nothing.** `local_aer` threw its counts away. `local_lightning` returned a job id and ran nothing.
- **Two prices were too low.** The seed had Braket SV1 at $0 and QuEra Aquila without its $0.30 per task (AWS Price List, published 2026-09-11). At the default cap SV1 would have been sent as free.
- **Pasqal's SDK repeats a batch after a 5xx, up to five times.** A batch has no idempotency key, so it could run and be billed several times. The replica test showed two jobs. The adapter sends a POST once. Its exceptions also derive from `BaseException`, so `except Exception` did not see them.
- **ionq-core repeats a POST after a 5xx too**, by default twice. Submissions use a client without retries.

- **A failure once in three full runs, found to its cause.** `test_replicas[braket]` tried a real connection during a replay. vcrpy saves a cassette before it removes its patches. The recorder refused an unclean recording by raising during that save, so the patches stayed on until the garbage collector ran, in a later test. The recorder now refuses the file after the cassette is closed; `test_a_recording_with_a_key_in_it_is_not_written` fails on the old recorder. For LESSONS: *code that raises inside another library's exit handler can leave that library's global state behind*.

### Decisions (proposals for a Decision-by-build number)

1. **Three kinds of recording, one directory each, and a label that is checked.** `live` is ours and only `live-providers.yml` writes it; `upstream` was recorded and published by a provider's SDK project; `replica` is our adapters against a server of ours, and is synthetic (R7). *Why:* PLAN's done-when wants recordings only James's keys can make, and a replica must not be able to pass for one. *Pinned by* `test_cassette_labels.py`: SHA-256, kind, host and source of every file, with a relabelled replica as the failing case.
2. **ionq-core replaces `ionq` (R10).** `ionq` 0.0.0a15 requires `pydantic<2`; every QCompass package requires `>=2.12`, so the two cannot be installed together. It has only alpha releases. ionq-core 0.2.0 is IonQ's own client for the v0.4 API (Apache-2.0, github.com/ionq/ionq-core). It is marked Alpha too, hence `<0.3`. The base lane made the lock change; the adapter's import and the test that named the old module follow here.
3. **IBM: the client-side `SamplerV2` and `EstimatorV2`** (`qiskit_ibm_runtime.executor_sampler`, `.executor_estimator`). PLAN names the classes; the ones at the package's top level are deprecated since 0.50.0 in favour of these. *Pinned by* `test_local_simulators.py`.
4. **A free price needs a source; so does any price that may be spent.** Free targets are listed with the provider's statement and its date (`spend.FREE_TARGETS`). IBM is free only if IBM's API reports the instance's plan as free, asked at each submission. IQM's API does not say, so the operator states it (`QCOMPASS_FREE_PLAN_PROVIDERS=iqm`). A seed price without `price_source` authorises nothing: today that leaves AWS's prices. *Pinned by* `test_spend.py`.
5. **The cap is cumulative over the deployment's life, and is enforced inside `submit()`.** R8 says "cumulative spend" and names no period. The price is reserved in `public.qpu_spend_ledger` under one lock before the provider is called. A paid live job without that database is refused, because a per-process count is not cumulative. A cancelled or unconfirmed job keeps its reservation until P2-02 settles it. *Pinned by* `test_two_workers_cannot_cross_the_cap_together` and `test_the_cap_is_for_all_jobs_together`.
6. **At most once.** The row and its token are written, and the price is held, before the call. A lost answer is looked up; the job is sent again only where the provider recognises the token (Braket's `clientToken`, Azure's job id), whether the worker died or only the answer was lost. If that does not give its id, the run fails, an incident is opened and the money stays reserved: a repetition that is refused says nothing about the first submission. That gives up some runs that never reached a provider, instead of paying twice. *Pinned by* the "at most once" tests of `test_qpu_jobs.py`, `test_a_refused_repetition_says_nothing_about_the_first` and `test_a_lost_answer_never_makes_a_second_job`.
7. **SV1 and DM1 are priced at one minute and stopped before it, if a worker is free** (changed in the repair, below). Braket bills simulators by duration and stops none for us. The poll that finds one running stays with it and stops it 45 s after the last moment it was known not to run. Stopped later than that, it is counted at the longest it can have run. *Why a worker waits here and nowhere else:* left to the queue, the stop came after whatever the worker did next. *Pinned by* `test_a_simulator_that_never_ends_costs_no_more_than_was_reserved` and `test_a_simulator_stopped_late_is_counted_at_once`.
8. **The two QPU handlers write their own tables from the job's process.** Other handlers have no write path of their own. Here the row must be committed before the provider is called, and the provider's id after it even when the lease is gone. The run's status, result and events still go through the worker. *Pinned by* `test_qpu_jobs.py`.
9. **Retired devices keep their seed price and refuse jobs** (R2): `ionq/aria`, `azure/ionq_aria`, `braket/ionq_aria_1`, `braket/rigetti_ankaa_3`, `braket/tn1`. Sources: IonQ's v0.4 specification of 2026-10-01 and the device list of amazon-braket-sdk 1.127.7.
10. **One analog program for QuEra and Pasqal** (`AnalogProgram`), and one gate program for the rest. A user's text reaches Qiskit's parser only, after `include`, calibrations and pragmas are refused: that parser opens the files an `include` names, from the working directory by default. *Pinned by* `test_only_one_module_hands_text_to_a_circuit_parser` and `test_an_include_never_opens_a_file`.
11. **The SDK tests are collected where the SDKs are, and one CI job must have them.** Installing Qiskit in the ordinary jobs switches qfull-condmat's code path until P2-04. The job `providers` sets `QCOMPASS_REQUIRE_PROVIDER_SDKS=1`, which turns a missing SDK into an error. No skip marker is added. *Pinned by* `test_provider_job.py`.
12. **No public API route yet.** `enqueue_qpu_job` queues a job. A route that can spend money needs its scope, plan limits and page, which this ticket does not name.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `tests/lineage_6a/test_provider_soft_import.py::test_cloud_adapters_unavailable_without_creds` | `(IonQNativeAdapter(), "ionq")` | `(IonQNativeAdapter(), "ionq_core")` | the test skips an adapter whose SDK is installed; the SDK is ionq-core now (decision 2). With it installed, the old line demanded that the adapter be unavailable |
| `tests/test_pricing_stub.py::test_quera_per_shot` | `math.isclose(cost, 200 * 0.01)` | `math.isclose(cost, 0.30 + 200 * 0.01)` | AWS bills Aquila $0.30 per task and $0.01 per shot (AWS Price List API, AmazonBraket, published 2026-09-11) |
| `backend/tests/test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | 17 jobs | the same 17 and `providers`, `qpu-image` | two jobs added; still an exact comparison |
| `backend/tests/test_db_privileges.py` (matrix) | no QPU tables | `qpu_jobs`, `qpu_spend_ledger`, the readable columns of the first, `qcompass_cancel_qpu_jobs()` | new objects need their row |

`audit/test_a_router_2.py` is tightened, not corrected: it said that every provider's HTTP goes through `ssl_pin`, which the SDKs' own clients do not. It now says so, and also fails if an adapter turns certificate checks off or names other roots.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the seven `submit()` stubs, and `ProviderAdapter.get_backend()` raising | real submission; `AdapterBackend`, a `QBackend` |
| the imports `ionq`, `qiskit_ionq` in the IonQ adapter | `ionq_core` (decision 2). qiskit-ionq was a second way to detect the SDK and never submitted anything; it is in no extra |
| the import `bloqade_analog` in the QuEra adapter | `braket.aws`, which submits. `bloqade-analog` stays in the `[quera]` extra (R2) |
| `NotImplementedError` when an adapter lists no backends | `TypeError` with the same text |
| `_owned_elsewhere("P2-01")` for the two job kinds | `handle_qpu_submit`, `handle_qpu_poll` |

### What others need

- **Coordinator.** `worker.py`'s docstring says "The child has no write path of its own". Two handlers now do (decision 8). The lane may change only handler lines there, so the sentence is under "shared file requests".
- **Coordinator, PROGRESS.** The IQM address, `https://resonance.iqm.tech`; and "BLOCKED-ON-JAMES" gains the GitHub environment `live` with the variables `QCOMPASS_MAX_LIVE_SPEND_USD` and `QCOMPASS_FREE_PLAN_PROVIDERS`.
- **Coordinator, at the merge to main.** `live-providers.yml` runs on Mondays. GitHub creates an environment the first time a job names it, so `live` appears then, empty, and every job reports what is missing.
- **P2-02.** `billed_usd` and `billed_source` in `qpu_jobs`; `SpendGuard.settle(token, usd, source=…)` in the ledger; the tenant's budget has been charged the estimate and wants the difference. Add `price_source` to a seed entry to let it be spent. IonQ answers `GET /jobs/{id}/cost`, Azure `costEstimate`, IBM `usage_seconds`: all three are in the stored result. `pricing.py`'s IQM endpoint has the old host.
- **P2-03.** `qpu_jobs.calibration` takes the newest row of `router_calibration_devices` for the device at submission; it is null until that table has live rows. IQM's calibration set id is already in the handle. Extend `credentials.py`, do not read the environment again.
- **P2-04.** Transforms are not applied on the way to a provider: the adapters translate exactly what they are given.
- **P2-07, P2-08.** `enqueue_qpu_job`, and the runbook `docs/qcompass/quantum-hardware.md`.
- **Whoever deploys the qpu worker.** `deploy.yml` does not. It needs a service with `--classes qpu`, the image built with `--build-arg QPU="--extra qpu"`, the provider keys from Secret Manager (Cloud Run refuses to start on a missing one, so only those that exist), and `QCOMPASS_SERVED_CLASSES=cpu,qpu` on the API.
- **SDK upgrades.** Run `tests/providers/record_replicas.py` afterwards. `iqm-client` stays at 34.0.3: later releases need pydantic below 2.13, and qiskit-ibm-runtime needs 2.13.

### Remaining

- No job of ours has run at a provider. The first live runs will find differences; the replica answers what the SDKs accept, not what the services do.
- IBM offers no cloud simulator through this SDK, so its live job runs on the least busy Heron of a free instance.
- IQM's `:mock` and Quantinuum's syntax checker do not simulate, so the live test checks their job's life and not its counts. H2-1E is refused live: nobody publishes the price of its eHQC in a form this repository has.
- IBM's own SDK repeats a submission after a 5xx. It says that IBM's API makes this safe. That is IBM's word; nothing here tests it.
- `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` are set in this sandbox. They were not used and not looked at. The tests delete every provider variable before they run.
- **A Braket simulator runs on while no worker is free**, and costs more than was reserved. That is counted and reported afterwards, not prevented. One worker also stays with such a job for up to 45 s. Nothing stops a task whose submission was not confirmed when it was sent, nor when it was sent again; an incident names it. The same holds for a run that is cancelled in the second or so between the two.

From the verification, open (LOW, NIT):

- `qpu_jobs._charge`: a tenant's `spent_usd` is never set back at the start of a month, so its monthly budget is one for its life. Fix: start a new period in the same `update` when `period_start` is before this month.
- `providers/circuits.py`: no limit on declared qubits and classical bits. 2,000,000,000 qubits end in a panic of Qiskit's parser (`RUN_FAILED`, not `INVALID_INPUT`), 1,000,000 classical bits take 22 s and 1.6 GB. P2-08 needs this before a public route.
- `providers/azure.py::_whole`: the tolerance grows with the shots, so from about 500,000 shots any probabilities pass as counts (R7). The target is refused today, for want of a price.
- `live-providers.yml`: if an assertion fails after a live job ran, its recording is not uploaded.
- `pricing_seed.yaml`, lines 39 to 51: the comment says that the router prefers Azure while the credit is above 0. It no longer does.
- For the coordinator: PLAN says a daily `cpu` job for P2-03, and it is queued for `qpu` (P2-03, decision 4), which no manifest in `deploy/` serves.
- `spend.FREE_TARGETS` takes Pasqal's `EMU_FREE` as free from docs.pasqal.com, which the verifier could not open. Somebody should read that page before the first live run.

### Repair after the verification (2026-12-22)

| Finding | Severity | State |
|---|---|---|
| A Braket simulator could run 16 times as long as was reserved for it | MEDIUM | fixed. Numbers before and after are in the evidence, "Repair after the verification" |
| A paid job without an amount was closed at its estimate and not listed | LOW (P2-02) | fixed: the stopped simulators were such jobs |
| The evidence counted "submit" as shown by Microsoft's recordings | LOW | text corrected; the test still does not compare bodies |
| At Braket a job was not sent again when only its answer was lost, and the runbook said that it is | LOW, but part of the first: a simulator without a known id has nobody to stop it | fixed |
| *Found in this repair:* a second attempt that was refused gave back the money of the first submission, whose job may exist | (R8) | fixed: it is unconfirmed, the money stays held, an incident is opened |
| A tenant's budget never renews; sizes of OpenQASM registers; tolerance of derived counts; the live workflow drops a recording after a failed assertion; the class of the daily job; the seed's comment on Azure's credit | LOW, NIT | open, listed under "Remaining" |

For the coordinator: the merge with `build/w2-integration` (c9c7659) has two conflicts. `NOTICE` was added on both sides: keep both parts. `docker/Dockerfile.cpu`: keep `ARG QPU=` and both extras, `--extra qcompass --extra viz --extra cosmo ${QPU}`.

The statement that was false is "one minute is what it can cost". It stood in `spend.py`, `pricing_stub.py`, the seed, the runbook, decision 7 and in what an estimate says about itself, and is corrected in each.

What changed in the interface: `JobHandle.metadata` has `sent_at`, and `max_runtime_s` is 45. `public.qpu_jobs` has `idle_at`, in the lane's own migration `20261223100000`, which no database but the tests' has seen. The replica answers `endedAt` and can run a task without end; the recorded cassettes are older and unchanged.

A live run (`test_live.py`) has no worker beside it. `jobs.finish` now stops a simulator itself (`test_a_live_run_stops_a_simulator_itself`).

Corrected tests of this repair:

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `backend/tests/test_qpu_jobs.py::test_a_simulator_is_stopped_after_the_minute_it_was_priced_for`, replaced by `::test_a_simulator_that_never_ends_costs_no_more_than_was_reserved` | sets `running_at` back by 61 s and polls: the job is stopped, and the reason has "longer than the 60 seconds" | 15 cases follow the queue's own delays to the stop: the time run at $0.075 a minute is at most the estimate, still 0.075, and the reason has "gets 45 seconds" | it moved the job past its limit by hand, so it could not see that the next poll comes minutes later |
| `backend/tests/qpu_provider_handlers.py` (the provider made of files) | `max_runtime_s: 60`; with `idempotent` it still made a second job for the same token | `spend.DURATION_LIMIT_S`; it answers with the first one | a copy of the constant; no such provider |

Tightened: `test_a_token_the_provider_honours_makes_sending_again_safe` (one job, by its id; before, one token on any number of jobs), `test_the_report_names_what_only_a_person_can_do` (three more kinds of job), `test_an_assumption_is_named` (the whole sentence for SV1), and two tests of the "at most once" part, which now check `idle_at`.

## P2-02: prices and bills

Evidence: `docs/build/evidence/P2-02.md`.

| Part of the ticket | State |
|---|---|
| A seed price is never labelled live | done; the first fix |
| Live refresh where providers publish prices | Amazon's price list (Braket, QuEra) and IonQ's own quote per job. The other providers publish nothing a machine can read here |
| Quarterly seed review | done: a workflow opens the task as an issue. CI-PENDING, it has not run on GitHub |
| Estimate against bill, per job | done on replica recordings and on Microsoft's two real Azure statements (both $0) |
| Free-tier ledgers per account in Postgres | existed (P3-01); they now renew and are used |
| Live reconciliation | BLOCKED-ON-JAMES: the keys of P2-01, and a cap above 0. Without a paid job there is no bill |

### Defects found and fixed

- **The "live" price was the seed.** `_merge_live` copied any top-level number or text of the answer onto every backend. Amazon's real list gave the seed's prices, SV1 at $0 among them before P2-01, marked live. 31 of the 37 new tests failed on that code.
- **Two price addresses were invented.** Neither IBM's nor IQM's appears in the vendor's SDK. The third, Azure's retail-price API, exists but could not be read from here. All three are gone.
- **An offline refresh overwrote a live price** with the seed's, in the table all workers share.
- **A cached copy of an old seed won over the package's seed** for a day after each release.
- **Free tiers never renewed, and nothing used them up.** `consume()` had no caller outside tests.
- **Azure's $200 credit sent the router to Azure** although nobody has confirmed that we have it.
- **A job found again after a lost answer showed an estimate of $0** in `qpu_jobs`.

### What the recordings show

- In Azure's cost record, `amountBilled` is a quantity. Microsoft's recording of the H2-1 emulator says 11.1, of HQC, and a total of $0.00.
- The seed assumes 5 HQC per circuit for Quantinuum. That job, three qubits and 500 shots, used 11.1. The estimate now says that gates and shots add to it. No such job can be sent: the price has no source.
- Amazon's list has the free simulator hour as an ordinary entry at $0, and still prices retired devices.

### Decisions (proposals for a Decision-by-build number)

1. **A price is live only if that backend's own rates were read, whole, from the provider's document.** Anything not understood (zero, another currency or unit, tiers, a missing fee) leaves that backend on the seed. *Pinned by* `test_pricing_live.py`, on an excerpt of Amazon's real list.
2. **Only a bill lowers what is held.** A bill in USD replaces the reservation. Usage at list prices is our arithmetic: it can raise the amount and never lowers it. Credits and other currencies are recorded and not converted. *Why:* the cap must not open on a number no provider stated. *Cost:* Braket jobs stay at the estimate until somebody enters the invoice (`reconcile settle`); SV1 holds $0.075 where a short job costs $0.00375. *Pinned by* `test_what_an_answer_does_to_a_reservation` and `test_usage_at_our_rates_does_not_lower_what_is_held`.
3. **The bill's columns are in `qpu_spend_ledger`** (R20): a second table would hold the same job, estimate and settlement again.
4. **Bills are read by one hourly job of the platform, not by a job per run.** A queued job holds one of the tenant's slots, and a bill can take days. Such jobs belong to a tenant without members that `qcompass_enqueue_platform_job` creates. *Pinned by* `test_a_platform_job_is_nobodys_and_waits_once`.
   What a person has to look at is in the report and the worker's log, not in `system_incidents`: any open row there makes `/api/public/status` answer 503. *Pinned by* `test_after_35_days_a_person_has_to_look`.
5. **A free tier's balance is computed, never reset.** Every use has the day it comes back. *Pinned by* `test_free_tier.py`, in memory and in Postgres.
6. **A credit that expires covers nothing until a person states its first day.** This changes routing: Azure is no longer preferred by default. *Pinned by* `test_the_router_does_not_route_on_a_credit_nobody_confirmed`.
7. **IonQ is asked for its price before each hardware job.** In credits, or 0, it is no price, and the job is refused. This makes IonQ's Forte usable within the cap; it had no price before. *Pinned by* `test_bills.py`.
8. **Four Braket devices and DM1 are priced and can be used:** Forte Enterprise 1, IQM Emerald, Rigetti Cepheus 1 and AQT IBEX Q1. Nobody here has a source for their fidelity, so the seed has null and the router takes the kind's prior.
9. **AWS Cost Explorer is not called.** It would give Braket's real cost per task (tasks are tagged `qcompass`), but each request is probably charged, and AWS's price page is out of reach here.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_p002_unification.py::test_live_refresh_overrides_seed_rates` | the answer `{"per_second_usd": 3.2}` for `ibm`; `cost.live is True`, `cost.usd == 3.2`, `pricing_basis == "per_second"` | Amazon's real list with SV1 at 3.2; the same assertions, `pricing_basis == "per_minute"` | no provider answers like that. The test held the defect in place: any number in any document became a live price |
| `test_p002_unification.py::test_router_reports_live_pricing` | the answer `{"per_second_usd": 1.0}` for `ibm`; `free_tier == "ibm_open"`, `live_pricing is True` | Amazon's list with SV1 at 0.05; `free_tier == "aws_braket"`, `live_pricing is True`, and the cost, 0.05 | the same |
| `test_cassette_labels.py::test_there_is_a_replica_for_every_provider_and_target` | eight names | the same eight, and the seven recordings of a bill | recordings were added; still an exact comparison |
| `test_replica_server.py::test_hardware_counts_come_from_the_provider` | the replica always billed 0.5 | the test asks the replica for 0.5; assertions unchanged | the replica now prices a job by its gates |
| `test_qpu_migration.py::test_an_empty_table_goes_and_a_used_one_waits` | rolls back `20261223100000` | rolls back `20261223100100` first, then it; assertions unchanged | migrations roll back from the newest down |
| `test_postgres_stores.py::test_package_stores_migration_is_reversible_without_data_loss` | rolls back `20261031170000`; `apply_migrations(url) == ["20261031170000"]` | rolls back `20261223100100` first; `== ["20261031170000", "20261223100100"]` | it rolled back an old migration on the database all tests share and applied that one only, so columns added to the same table later were missing in every following test: 41 failed in two thirds of a run |
| three tests of older queue migrations: `test_postgres_stores.py::test_worker_queue_migration_is_reversible_without_data_loss`, `test_security_gate1.py::test_sf1_sf2_queue_migration_is_reversible`, `test_security_gate1_worker.py::test_c3_attempt_lease_migration_is_reversible` | roll back from `20261221100000`; the list of re-applied versions ends there | roll back `20261222150000` first; the list ends with it | not this ticket's: the merged lane RES replaced the janitor in `20261222150000`, and these tests put the old one back for every later test. After either of the last two, `test_heartbeat_janitor_requeue_and_dead_letter` failed |
| `test_db_privileges.py` (matrix) | | `router_free_tier_usage`, `qcompass_qpu_bills_due`, `qcompass_enqueue_platform_job` | new objects need their row |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `_merge_live`, `_DEFAULT_ENDPOINTS` | `price_lists.SOURCES` and one parser per document |
| the addresses for IBM, IQM and Azure | nothing: no address was known to work. The quarterly review gives those prices to a person |
| `LivePricing._fetch_live`, which only raised `NotImplementedError` | `PricingEngine.refresh_live` |
| `FreeTierLedger` in `pricing.py` | the same class in `free_tier.py`, still importable from `pricing` |
| the stored balance of a free tier | allowance less open uses. `units` keeps its values |

### What others need

- **Whoever deploys the workers.** `QCOMPASS_PRICING_LIVE=1` on the `cpu` worker turns the daily read of Amazon's public list on; without it the seed is used and says so. The hourly job runs on the `qpu` worker.
- **P2-03, and any lane whose migration adds a column to an existing table.** `test_postgres_stores.py` rolls back `20261031170000` on the shared database. The queue's tests do the same with `20261221100000`. A later migration that alters `router_calibration_*`, `router_pricing_cache`, `router_free_tier_ledger` or `bench_runs` has to be named there too, or later tests miss its columns.
- **P2-03.** `select public.qcompass_enqueue_platform_job('calibration.refresh', 'cpu')` from a `cron.schedule` line, a kind in `JOB_KINDS` and a handler: `qpu_billing.py` is the pattern. The router still offers retired devices (`ionq/aria`, `azure/ionq_aria`, two on Braket); the drift gate is the place to leave them out.
- **Coordinator, "BLOCKED-ON-JAMES".** For real bills: `IONQ_API_KEY`, the `AZURE_*` names, `IBM_QUANTUM_TOKEN` and `IBM_QUANTUM_INSTANCE`, the `AWS_*` names, and `QCOMPASS_MAX_LIVE_SPEND_USD` above 0 with `DATABASE_URL`. Facts only James has: whether Azure's credit exists and since when, and the first year of the AWS account (the free simulator hour).
- **Coordinator, a residual of P2-01 (LOW).** `qpu_jobs.py` still opens an incident, "A quantum job needs an operator", when a submission is not confirmed. It is public, holds the `qpu_jobs` id, and keeps `/api/public/status` at 503 until an admin resolves it: the same matter as `critic-incidents`. It needs an operator's channel, which is P3-09's.
- **Coordinator, for LESSONS.** *A test that feeds a parser an invented document can hold a defect in place.* The live-price tests passed since P0-02 on `{"per_second_usd": 3.2}`, which no provider sends.

### Remaining

- **No estimate has been compared with a bill of ours.** The replica's amounts are invented; Microsoft's two statements are for free targets.
- **Braket, QuEra, IQM and Pasqal state no cost per job.** Their bills have to be read by a person and entered.
- **IBM, Azure Quantinuum, IQM and Pasqal prices have never been compared with a source.** The vendors' pages cannot be reached from this sandbox. A search says that IBM's page lists $96 a minute, which is the seed's $1.60 a second, and that IQM's lists pay-as-you-go from $0.30 a second, which the seed's $0.50 a credit cannot be compared with. Second-hand, so neither is recorded as a source, and none of these prices can be spent.
- **IBM's free window of 28 days is second-hand too.** IBM's own remaining minutes replace our count after each job.
- `reconcile settle` changes the cap, not the tenant's budget.

## P2-03: real calibration

Evidence, with the numbers: `docs/build/evidence/P2-03.md`.

| Part of the ticket | State |
|---|---|
| The drift gate refuses on recorded live data | done, on IBM's figures as somebody else recorded and published them |
| Next best instead of a refusal (plan-author correction 6) | done, for paid and free routes and inside a processor family |
| Daily job into Postgres: IBM, Braket, IQM; also IonQ and QuEra | done against our replica. No provider has been read with a key of ours: BLOCKED-ON-JAMES |
| QDMI where available | written on the real interface of mqt-core; off unless the operator names a device; no vendor's device was available |
| The gate reads live history | done, in the router and in `submit()`, which is where the worker's jobs go through |

### Where the recorded text was wrong or short

- **A key is not the only way to real history.** The scouting pass expected the done-when to need James's keys or IonQ's public endpoint. IBM's figures of four processors since January 2026 are public under CC-BY-4.0. Their collector says that he reads IBM's historical properties, so `properties(datetime=…)` should work, which the SDK's text leaves open.
- **The proposed threshold note.** The scouting pass wrote that the relative rule "would almost never fire on live data". On 1015 recorded days it never did, once failed gates are left out of the median.
- **"The parser must exclude error == 1", for ibm_kyoto.** All 144 of Kyoto's gates have it, so excluding them leaves no figure, and a device without a figure would have passed. Such a device is refused now. The recording has two such days (ibm_fez, 12 and 13 May).
- **The kingston median of 0.00183** in the scouting pass includes the seven failed couplers; without them it is 0.00180.

### Defects found and fixed

- **The gate was never used.** Nothing outside the tests gave a router a calibration, and the worker's jobs do not go through the router. The adapters now hold the history too, and refuse before a price is reserved.
- **The router offered devices their providers have retired** (IonQ's Aria and three on Braket and Azure). Every job for them was refused at submission. Handed over by P2-02.
- **A free simulator ranked after paid hardware** once a calibration was there: without a calibration of its own it counted as stale.
- **`pull_qdmi` imported a package that does not exist** and called a method the real one does not have, so it could only return None.
- **An IBM job found again after a lost answer named the wrong device**: the least busy one now, not the one it was sent to.
- **`qpu_jobs.calibration` could hold a typed-in example** and, for a family such as `ibm_heron`, was always empty. It now has the device's own snapshot, read on the spot if today's is missing.

### Decisions (proposals for a Decision-by-build number)

1. **One rule, stated in `calibration.py`,** for `check_drift`, `check_device_drift` and the router. New are the four figures in the router, the floor of 10 % (`MIN_CHANGE`) and the week of whole UTC days before the newest snapshot. *Why the floor:* IBM often leaves figures unchanged for days; sigma is then 0 and any recalibration would be drift (519 of 1027 recorded days refused instead of 273). It was fixed before any drift was computed on the recording. *Pinned by* `test_three_sigma_and_a_tenth`, `test_every_recorded_day`.
2. **More than half of the two-qubit gates out of service is a refusal,** without a history. One half is where the plain median becomes a failed gate. *Pinned by* `test_a_processor_whose_gates_all_failed_is_refused`.
3. **The gate looks both ways, as before.** This is a question for James: 114 of the 273 refusals were for improvements only. One-sided, it would refuse 16 % of the days instead of 27 %. Not changed here, because it would loosen a gate after seeing the data.
4. **The job runs on the class `qpu`. PLAN says "Daily `cpu` job".** The `cpu` image has none of the providers' SDKs and its worker none of their keys, so there it would read nothing. The job uses no quantum time. If the coordinator wants the letter of the plan, one word in the migration changes it, and the `cpu` worker then needs the image built with `--extra qpu` and the keys. *Pinned by* `test_the_daily_job_is_the_platforms_and_writes_a_snapshot`.
5. **A snapshot says whose figures it has** (`live`, `upstream`, `stated`, `seed`, `replica`), and the last two never count. A replica's count only where the adapter itself talks to a replica. *Pinned by* `test_what_was_not_measured_never_counts`.
6. **What is not published is null,** never filled in: Aquila has none of the four figures, and IonQ's T1 and T2 on Braket have no unit. *Pinned by* `test_calibration_sources.py`.
7. **The document behind a snapshot is kept** (`router_calibration_raw`, service only), so that the calibration of a hardware result can be checked (R7). One 156-qubit processor takes about 67 kB a day, seven of them about 170 MB a year. Nothing deletes them.
8. **Third-party figures under CC-BY-4.0 in the test data.** R11's allowlist is for code in what we ship; these files are data, in no package or image, and NOTICE names author, licence, revision and changes, as the licence asks. *Pinned by* `test_every_recording_is_labelled_for_what_it_is` and `test_notice_names_what_was_vendored`.
9. **QDMI only for a device the operator names** (`QCOMPASS_QDMI_DEVICES`), and never for ids that begin with `mqt.`. Opening a session can call a vendor's server, and mqt-core brings a model of IQM's Garnet under the device's real name with fixed figures, which parse perfectly. mqt-core is not a dependency: the readers above cover every provider we have. *Pinned by* `test_qdmi_reads_only_what_it_is_told_to`.
10. **A refused job says `UPSTREAM_FAILURE`** with a sentence of its own. A new error code would change the wire format for one case.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `src/qcompass_router/audit/test_a_router_3.py::test_drift_above_3sigma_raises` | `router.decide(RouterRequest(shots=512, budget_usd=50.0, min_fidelity=0.99, require_real_hardware=True))` raises, although only IBM's two devices drift | the same request takes Braket and names both IBM devices as left out; with `preferred_providers=["ibm"]` it raises, with the four old assertions unchanged | plan-author correction 6: it raises only when nothing else meets the request |
| `tests/test_router_preferred_filter.py::test_preferred_filter_excludes_ibm_even_when_cheaper` | `preferred_providers=["ionq"]`; `decision.provider == "ionq"` | `["braket"]`; `== "braket"`, and without the filter `== "ibm"`. New: `test_a_retired_device_is_not_offered` has the old request and expects the refusal | the only priced IonQ backend is Aria, which IonQ's v0.4 specification of 2026-10-01 no longer lists. The offer could not be used |
| `backend/tests/test_qpu_migration.py::test_the_bills_roll_back_and_come_again` and `::test_it_rolls_back_after_an_older_migration_did` | the scheduled jobs are the two of P2-02; rolls back `20261223100100` | the two and `qcompass_calibration_pull_daily`; the first rolls back `20261223100200` before it. Still an exact comparison | one job was added; migrations roll back from the newest |
| `backend/tests/test_postgres_stores.py::test_package_stores_migration_is_reversible_without_data_loss` | rolls back `20261223100100` first; `== ["20261031170000", "20261223100100"]` | `20261223100200` before it; the list ends with it | the same: it alters a table the old migration made (see P2-02) |
| `backend/tests/test_db_privileges.py` (matrix) | | `router_calibration_raw` | a new table needs its row |

`test_cassette_labels.py` and `test_provider_job.py` are unchanged; they cover the new files by themselves.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| "any change above 1e-6 is drift when the week was flat" | the floor of 10 % (decision 1) |
| `import qdmi` and `session().device(...)` in `pull_qdmi` | `mqt.core.qdmi.open_device` and `from_qdmi` |
| the raise on the one chosen backend, in `decide` and `_build_decision` | `Router._first_without_drift` |
| the calibration look-up in `QpuStore.begin` | `QpuStore.calibrated`, after the job is sent and its device known |
| retired devices as candidates | nothing: no job can be sent to them. Their seed price stays (R2) |

### What others need

- **P2-04.** `router.py` is as you expect for `error_mitigation_config`: `transforms_applied` is untouched. `RoutingDecision.calibration` has new keys (listed in `decision.py`).
- **Any lane whose migration alters `router_calibration_*`.** `test_postgres_stores.py` and `test_qpu_migration.py` name the versions they roll back.
- **Whoever owns `qcompass_routes.py`.** A quantum run's provenance now has `device_calibration_hash`. `device_calibration_at` is still never filled, so the panel's "stale > 24h" badge cannot appear; the time is in the stored `device_calibration.recorded_at`.
- **Coordinator, PROGRESS.** The `qpu` worker does the daily read. Without one, one job of the kind waits in the queue, and never more.
- **Coordinator, a question for James:** decision 3, and whether a session may read other people's public repositories. I looked for recorded calibrations and asked to attach `Flingocho/ibm-quantum-calibration` (hourly medians since 2 December 2026; its data are CC-BY-4.0, with IBM's terms on the underlying figures) for reading. Auto mode refused, so its data were not fetched. The dataset used here is another project's, on Hugging Face.
- **For LESSONS.** *A parser that drops bad values can turn the worst case into "no data", which passes.* Ask what the gate says when everything is dropped.

### Remaining

- **No provider has been read by us.** The replica answers in the SDKs' formats with invented figures. The first real read can still differ, most likely at IQM (observation names) and IonQ (whether it needs no key).
- **Only IBM's figures were replayed.** How often the gate would refuse a Braket, IQM or IonQ device is not known. Braket and IQM have no history to ask for, so their first three days say "no history".
- The gate refuses about one device-day in four. With one provider and one device that is one day in four without hardware.
- A drifting device stays refused while no newer snapshot comes in, even if its provider cannot be read. Jobs to it need the same key as the reading does.
- The seed names IBM devices that an account may not have. When the Herons drift, the router can offer `ibm_eagle`, and the decision says that there is no calibration for it.
- One push (`0bcea28`) went out before gitleaks had run on it. The scan directly afterwards found nothing.

## At the merge, by the coordinator (2026-12-22)

The recheck of `434ff1e` left one LOW and one NIT; both are fixed here.

| Finding | Now |
|---|---|
| An attempt whose lease ran out while it was still connecting could send the job a second time, outside the R8 cap and without an incident | the reservation decides, under the ledger's lock (`SpendGuard.reserve(repeat=False)`): of two attempts only one goes on, and only that one is charged to the tenant. At a provider that does not recognise a token, a token whose price is held is never sent again. The late attempt reads the row again and leaves a job that the next attempt submitted as it is |
| The cancellation of a hardware job waited behind the polls of simulators (48 s with six) | a cancelling poll has priority 200 for every job |

Tests, each failing on `434ff1e`: `test_an_attempt_that_lost_its_lease_does_not_send_the_job_again[no]` (two jobs at the provider), `test_two_attempts_are_charged_to_the_tenant_once`, `test_cancelling_the_run_stops_the_job_at_the_provider` (the priority), `test_a_token_the_provider_does_not_know_again_is_sent_once`, `test_of_two_attempts_that_saw_nothing_held_one_goes_on`.

Corrected test: `test_submission_contract.py::test_a_refused_repetition_says_nothing_about_the_first`. Old: the scripted provider did not recognise tokens (`idempotent` False) and the submission was repeated all the same. New: it does (`idempotent` True). The assertions are unchanged. Why: `submit` allowed a repetition "only where `idempotent` holds" by its docstring and did not check it; now it does.

After the merge (router-qpu-manifest, router-live-upload, r4-3-load):

- **The `qpu` worker has a manifest and a deploy job.** `deploy/qcompass-worker-qpu.yaml`, job `gcp-qpu` of `deploy.yml`, off while `QPU_MIN_INSTANCES` is 0, like the GPU worker. It gets the provider keys that Secret Manager has, and names them in the summary. Decision: a worker that is always on costs money, so it is James's variable that starts it (R8). *Pinned by* `backend/tests/test_deploy_qpu_worker.py`.
- **live-providers.yml keeps a recording also when a later check fails**, and never one that the secret scan has not passed.
- Corrected tests:
  - `test_security_gate1_deploy_r3b.py::test_gcp_credentials_come_from_the_target_environment`: old `gcp_jobs = {"gcp", "gcp-gpu"}`, new with `"gcp-qpu"`. The new job is held to the same rules; every other job still may not read a GCP secret.
  - `test_r4_api_capacity_and_scan.py::test_r4_3_one_tenant_cannot_hold_every_slot`: old: the product's compile limit of 10 s applied while the test holds each compile for 4 s; new: 60 s in this test. The assertions are unchanged. It failed in four lanes at a load of 10 to 18 on 4 CPUs, never in CI; the limit has its own tests in `test_api3_submit_checks.py`.
