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
   started with `--classes qpu`.
2. Give that worker the keys of the providers you use. The names are in
   `packages/qcompass-router/README.md`. A missing key is reported as
   `BLOCKED-ON-JAMES:<NAME>` in the worker's log, and the run fails with "This
   deployment has no account at that provider."
3. Set `QCOMPASS_SERVED_CLASSES=cpu,qpu` on the API, so that it accepts such jobs.
4. Set `QCOMPASS_MAX_LIVE_SPEND_USD` on the worker if anything may cost money.

`deploy.yml` does not deploy this worker yet, and there is no public API route for a
quantum job: `ucgle_f1.qpu_jobs.enqueue_qpu_job` queues one.

## Money

`QCOMPASS_MAX_LIVE_SPEND_USD` is the most that all live jobs together may ever cost;
the default 0 allows free targets only. The price is reserved in
`public.qpu_spend_ledger` before the provider is called. A job whose price nobody
published is refused. A tenant's own monthly budget (`public.tenant_budgets`) applies
as well.

A reservation is given back only when the provider created no job. A cancelled or
failed job keeps it, because it can be billed; the bill settles it.

### Where a price comes from

| Provider | Estimate before the job is sent | What it says afterwards |
|---|---|---|
| Amazon Braket, QuEra | AWS's public price list, read daily; else the copy in the seed | usage only. The amount is that usage at list prices, as Amazon's own SDK counts it. The invoice is per service, not per task |
| IonQ | IonQ's price for this job and account (`GET /jobs/estimate`) | the job's cost (`GET /jobs/{id}/cost`) |
| Azure Quantum | none published for a machine to read: paid targets are refused | the job's `costEstimate`, before tax |
| IBM Quantum | none with a source here: only instances on a free plan are used | processor seconds |
| IQM, Pasqal | none with a source here: only free targets and plans are used | nothing |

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
- An amount we worked out from usage is recorded, and never lowers what is held.
- An amount in another currency or in credits is recorded and not converted.
- A bill that is higher than the estimate by more than 5 % and a cent, one in another
  currency, and a paid job without a bill are listed under "For a person" in the
  report, and in the worker's log.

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

## When something goes wrong

The worker never sends a job twice to be safe. It writes the job and its token to
`public.qpu_jobs` first, and looks the job up by that token if the answer was lost.

- **Braket and Azure Quantum** recognise the token, so sending again is safe and
  happens.
- **IBM, IonQ and Pasqal** can be searched for it. If the job is not found, the run
  fails.
- **IQM** neither takes a token nor lists jobs. The run fails.

In the last two cases a row in `public.system_incidents` names the `qpu_jobs` row, whose
state is `unknown`. Look for the job in the provider's console. If it exists, cancel it
or note its id; if not, release the money:

```sql
update public.qpu_spend_ledger set state = 'released', updated_at = now()
 where client_token = (select client_token from public.qpu_jobs where id = '<id>');
```

Cancelling a run cancels its job at the provider with the worker's next turn.
