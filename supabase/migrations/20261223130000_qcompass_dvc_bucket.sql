-- P1-09: the bucket for DVC's remote `store` (gpl-runners/dvc/run.py), which
-- holds the samples behind backend/posterior/summary.json. Additive and
-- idempotent (R13); the inverse is
-- down/20261223130000_qcompass_dvc_bucket.down.sql.
--
-- A bucket of its own and not a folder of `run-artifacts`: that bucket's
-- policies take the first part of an object's name for a run id, and a client
-- chooses the id of a run it creates. Whoever named a run after the folder could
-- read, delete and add files in it. No policy names this bucket, so row level
-- security on storage.objects closes it to every API role; the service role
-- reads and writes it.

insert into storage.buckets (id, name, public)
values ('dvc-store', 'dvc-store', false)
on conflict (id) do update set public = false where storage.buckets.public;
