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
failed job keeps it, because it can be billed; the bill settles it (P2-02).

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
