-- Inverse of 20261130102000_qcompass_forged_row_gate.sql: the gate function
-- and its baseline table go. The table holds only ids copied from
-- public.runs, storage.objects and public.tenants when the migration ran, no
-- user data (R13); re-applying the migration writes it again from the rows
-- that exist then. qcompass_forged_row_report is untouched.
drop function if exists public.qcompass_forged_row_gate();
drop table if exists public._qcompass_forged_row_baseline_20261130102000;
