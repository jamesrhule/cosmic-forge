# Disaster Recovery Runbook (Tier 5)

**Audience:** on-call engineer.
**Goal:** restore service to a known-good state with bounded data loss after any of the failure modes below.

## Service-level objectives

| Metric                | Target   | Notes                                                   |
| --------------------- | -------- | ------------------------------------------------------- |
| RPO                   | ≤ 24 h   | Lovable Cloud takes daily Postgres + storage snapshots. |
| RTO                   | ≤ 4 h    | Time from detection to last-known-good restore.         |
| MTTR (incident comms) | ≤ 30 min | First entry in `system_incidents` within this window.   |

## Failure modes & playbooks

### A. Database corruption / accidental drop

1. Page on-call, set status to **major** in `system_incidents`.
2. Stop all writes — set the project to read-only via Lovable Cloud → Pause writes.
3. Restore the most recent snapshot from Lovable Cloud → Backups.
   - Restore as a _new_ project first; never restore in place until verified.
4. Verify row counts on `runs`, `tenants`, `tenant_members`, `jobs`.
5. Cut DNS (or update `VITE_SUPABASE_URL` build secret) once verified.
6. Resume writes; close incident.

### B. Storage bucket loss (`viz-timelines`, `run-artifacts`)

1. `viz-timelines` lost, `run-artifacts` intact: a timeline is baked from the
   HDF5 file its run left in `run-artifacts` (P4-04). Queue the bake again; the
   run keeps its status and its result:
   ```sql
   insert into public.jobs (tenant_id, kind, payload, run_id, compute_class)
   select t.tenant_id, 'viz.bake', jsonb_build_object('source_path', t.source_path), t.run_id, 'cpu'
     from public.baked_timelines t
    where t.run_id in ( /* affected ids */ );
   ```
2. `run-artifacts` lost too: the file is gone and the stored result does not hold
   what it held (the modes at every time). Submit the run's configuration again
   as a new run. Provenance is still in `public.run_provenance`.
3. Until then the API answers 502 for a missing object and the page says so.
4. Communicate via `/status`.

### C. Secret leak (service-role key, JWT secret)

1. Rotate the leaked secret in Lovable Cloud → Settings → API keys.
2. Rotate `LOVABLE_API_KEY` via the dedicated rotate tool.
3. Invalidate all live sessions (Auth → "Sign out all users").
4. Audit `tool_call_audit` for the time window since suspected leak.
5. File a post-mortem.

### D. Region-wide outage

1. Lovable Cloud is single-region today — no warm DR exists.
2. Update `/status` with severity `critical`, link to upstream provider status page.
3. While waiting: set all routes that depend on Supabase to a maintenance shell (TODO: add a global `MAINTENANCE_MODE` env flag).
4. After restore, run smoke tests (`bun test:e2e`) and the audit gate (`bun audit:gate`).

## Drills

Run once per quarter:

- [ ] Restore last night's snapshot into a scratch project; diff `runs.id` set against production.
- [ ] Trigger a fake `system_incidents` row and verify `/status` reflects it within 60 s.
- [ ] Rotate `LOVABLE_API_KEY` in a test workspace; confirm chat still works after rotation.

## On-call comms template

```
Incident: <short title>
Severity: <minor | major | critical>
Started: <UTC timestamp>
Impact: <user-visible effect>
Status: investigating | identified | monitoring | resolved
Next update: <UTC timestamp>
```

Post the same payload to `system_incidents` so `/status` reflects it automatically.
