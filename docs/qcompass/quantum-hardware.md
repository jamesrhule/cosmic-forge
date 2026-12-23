# Running on quantum hardware

QCompass can send a program to IBM Quantum, Amazon Braket, QuEra (through Braket),
Azure Quantum (IonQ and Quantinuum), IonQ, IQM and Pasqal, and read the result back.

**What has been tested, and what has not.** No job of ours has run at a provider
yet: that needs the operator's accounts. The adapters are tested with the providers'
own SDKs against three things: the simulators those SDKs ship, recordings that
Microsoft and Qiskit published of real Azure Quantum and IBM jobs, and a stand-in of
our own that answers like each service. The last kind is synthetic and labelled so.
Expect corrections after the first live runs.

## Turning it on

1. Run a worker that serves the class `qpu` with an image that has the SDKs:
   `docker build -f docker/Dockerfile.cpu --target worker --build-arg QPU="--extra qpu" .`,
   started with `--classes qpu`. On Cloud Run the deploy does this when the variable
   `QPU_MIN_INSTANCES` is above 0 ([deployment](deployment.md)).
2. Give that worker the keys of the providers you use. The names are in
   `packages/qcompass-router/README.md`. A missing key is reported as
   `BLOCKED-ON-JAMES:<NAME>` in the worker's log, and the run fails with "This
   deployment has no account at that provider."
3. Set `QCOMPASS_SERVED_CLASSES=cpu,qpu` on the API, so that it accepts such jobs. On
   Cloud Run set it as a variable of the GitHub environment: every deploy reads it there.
4. Set `QCOMPASS_MAX_LIVE_SPEND_USD` on the worker if anything may cost money.

`deploy.yml` does not deploy this worker yet, and there is no public API route for a
quantum job: `ucgle_f1.qpu_jobs.enqueue_qpu_job` queues one.

## Shorter circuits

A circuit that is too deep for a device can be changed before it is queued: compiled
again, split into several shallow ones, or cut into narrow ones.
`qcompass_router.Router.plan` does it and returns what to send;
`packages/qcompass-router/README.md` lists the five transforms, what each needs and
what it costs. Run it in a worker, not in an API request: some take minutes.

Hand `enqueue_qpu_job` the transformed circuit and
`error_mitigation_config(decision)`. The queue keeps both, so every attempt sends the
same circuit, and the run's provenance says which transforms ran, with the depth
before and after, the error they may add and the shots they cost. A transform that did
nothing is listed too, with the reason. A program of several circuits is several jobs;
putting their results together is up to the caller (`Program.expectation_values`).

## Money

`QCOMPASS_MAX_LIVE_SPEND_USD` is what all live jobs together may be sent for, over the
deployment's life; the default 0 allows free targets only. The price is reserved in
`public.qpu_spend_ledger` before the provider is called, and a job that does not fit is
not sent. A job whose price nobody published is refused. A tenant's own monthly budget
(`public.tenant_budgets`) applies as well.

**A simulator on Braket can cost more than was reserved for it.** Amazon bills SV1 and DM1
for the time they run, offers no time limit for a task, and leaves simulators out of its
own spending limits. One minute is reserved ($0.075). The worker looks at such a job every
ten seconds, before other work, stays with it once it runs, and stops it when it may have
run for 45 seconds. That works while a worker of the class `qpu` is free. If all of them
are down or busy, for instance with the daily calibration, the job runs on. The next poll
stops it and at once counts the longest it can have run against the cap; if that is more
than was reserved, the report lists it. Run a second `qpu` worker if you use these
simulators much. Code that calls `submit()` itself has to stop the job itself: the handle
has the limit as `max_runtime_s`.

A reservation is given back only when the provider created no job. A cancelled or
failed job keeps it, because it can be billed; the bill settles it.

### Where a price comes from

| Provider             | Estimate before the job is sent                                 | What it says afterwards                                                                                                      |
| -------------------- | --------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Amazon Braket, QuEra | AWS's public price list, read daily; else the copy in the seed  | usage only. The amount is that usage at list prices, as Amazon's own SDK counts it. The invoice is per service, not per task |
| IonQ                 | IonQ's price for this job and account (`GET /jobs/estimate`)    | the job's cost (`GET /jobs/{id}/cost`)                                                                                       |
| Azure Quantum        | none published for a machine to read: paid targets are refused  | the job's `costEstimate`, before tax                                                                                         |
| IBM Quantum          | none with a source here: only instances on a free plan are used | processor seconds                                                                                                            |
| IQM, Pasqal          | none with a source here: only free targets and plans are used   | nothing                                                                                                                      |

Set `QCOMPASS_PRICING_LIVE=1` on the `cpu` worker to read AWS's list. It is a public
file; no account is involved. An estimate is called live only for a backend whose own
price was in that list within the last two days. Every other price is the seed's
(`pricing_seed.yaml`), and one that names no source authorises no spending.

On the third of January, April, July and October the workflow "Pricing seed review"
opens an issue: what the seed and AWS's list disagree on, and the prices a person has
to read on the provider's page.

### Comparing the estimate with the bill

An hourly job (`qpu.reconcile`, queued by pg_cron when a job has ended) asks the
provider what the job cost. It asks again for 35 days if there is no answer yet.

- A bill in USD replaces the reservation, up or down, and the tenant's budget follows.
- An amount we worked out from usage is recorded, and never lowers what is held. For a
  simulator that was stopped, the usage is the longest it can have run.
- An amount in another currency or in credits is recorded and not converted.
- "For a person" in the report lists a job that cost more than its estimate by over 5 %
  and a cent, a bill in another currency, and a paid job whose provider stated neither an
  amount nor the usage to work one out from. The worker's log has the first kind too, and
  a bill that has not come after 35 days.

```sh
python -m qcompass_router.reconcile report
python -m qcompass_router.reconcile settle <token> 0.31 --source "AWS invoice 2027-01"
```

The second line is for a bill only a person can read, such as AWS's. It changes what
counts against the cap, not the tenant's budget.

No paid job has run yet, so there is no bill, and whether the estimates are right is
not known. The report says the same until there is one.

### Free tiers

`public.router_free_tier_ledger` has one row per account and tier, and
`router_free_tier_usage` every use with the day it comes back. IBM's free minutes are
taken from what IBM reports after each job. Azure's starting credit counts only after
somebody states the day it was granted:

```sql
update public.router_free_tier_ledger set started_at = '2027-01-15'
 where account = 'house' and tier_name = 'azure_credit';
```

## Calibration

Once a day, at 05:11 UTC, the job `calibration.pull` reads what each provider publishes
about its devices and stores one snapshot per device in
`public.router_calibration_devices`: the medians of the two-qubit error, the readout
error, T1 and T2 over the device's qubits. The document they come from is in
`public.router_calibration_raw`, by its SHA-256; a snapshot of a 156-qubit processor
takes about 67 kB there. Reading is free. It needs the worker of the class `qpu`.

| Provider              | What is read                                                                           | Key                          | Earlier days                                |
| --------------------- | -------------------------------------------------------------------------------------- | ---------------------------- | ------------------------------------------- |
| IBM Quantum           | `backend.properties()` of every device of the instance                                 | the IBM keys                 | yes, the week before is read the first time |
| Amazon Braket         | `GetDevice` for each gate device                                                       | the AWS keys                 | no                                          |
| QuEra                 | the same; Aquila publishes none of the four figures, so only the document is kept      | the AWS keys                 | no                                          |
| IQM                   | the quality metrics and coherence times of the current calibration set                 | the IQM keys                 | no                                          |
| IonQ                  | its characterizations; the readout error is state preparation and measurement together | none, says its specification | yes                                         |
| Azure Quantum, Pasqal | nothing: their APIs have no calibration                                                |                              |                                             |

No provider has been read with a key of ours yet. The job's result names what each one
gave, and `BLOCKED-ON-JAMES:<NAME>` for every missing key:

```sql
select status, result, error from public.jobs where kind = 'calibration.pull' order by created_at desc limit 5;
```

### The drift gate

A device is not used when its newest snapshot, against the last one of each of the seven
days before it,

- has more than half of its two-qubit gates out of service, or
- has a two-qubit error more than three times its median away from the median, or
- has any of the four figures more than three sigma and more than 10 % away from its
  median. This needs three earlier days; sigma is estimated from the median absolute
  deviation.

It looks both ways: a device that became much better is refused too, until its week has
caught up. The router then takes the next best device that meets the request, and
raises `CALIBRATION_DRIFT` only if none is left. Of an IBM processor family, the drifting
devices are left out. A job that names a drifting device fails before anything is sent or
reserved.

On 1015 recorded days of four IBM processors in 2026 the gate would have refused 273
(27 %), 114 of them for improvements only; on 8 of the 317 days with figures for three
processors it would have refused all three.

Without a new snapshot the router uses the last one. Its decision says how old it is,
whose figures they are, and "no history" while there are fewer than three days to
compare with. The example files in the package (`fixtures/calibration_seed`) are never
counted.

### QDMI

`QCOMPASS_QDMI_DEVICES=iqm/iqm_garnet=<device id>` on the worker reads a device through
[QDMI](https://github.com/Munich-Quantum-Software-Stack/QDMI) as well, if the package
`mqt-core` and the vendor's QDMI library are installed; neither is in our image. It is for
devices that no reader above covers. Ids that begin with `mqt.` are refused: they are
models inside mqt-core with fixed figures.

## When something goes wrong

The worker writes the job and its token to `public.qpu_jobs`, and holds its price, before
it sends the job. If the answer was lost, or the worker died, it asks for the job by that
token. It never makes a second one, also when two workers have the same submission
because the first one's lease ran out: only the attempt that holds the price sends it.

- **Braket and Azure Quantum** recognise the token, so the job is sent again with it and
  the first one comes back. Azure is asked for it before that. If this fails too, the run
  fails.
- **IBM, IonQ and Pasqal** can be searched for it. If the job is not found, the run
  fails.
- **IQM** neither takes a token nor lists jobs. The run fails.

Where the run fails, a row in `public.system_incidents` names the `qpu_jobs` row, whose
state is `unknown`. Look for the job in the provider's console. If it exists, cancel it
or note its id. The worker has no id for it and cannot stop it, so do not wait if it is a
simulator on Braket. If there is no job, release the money:

```sql
update public.qpu_spend_ledger set state = 'released', updated_at = now()
 where client_token = (select client_token from public.qpu_jobs where id = '<id>');
```

Cancelling a run cancels its job at the provider with the worker's next turn: that goes
before other jobs, and in turn with the polls of simulators.
