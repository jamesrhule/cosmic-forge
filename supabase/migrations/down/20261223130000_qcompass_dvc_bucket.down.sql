-- Inverse of 20261223130000_qcompass_dvc_bucket.sql. A bucket that holds
-- objects stays, still private (R13: nothing is dropped that holds data); empty
-- it through the Storage API first.

-- Supabase refuses a direct delete from a storage table without this setting.
select set_config('storage.allow_delete_query', 'true', true);
delete from storage.buckets b
 where b.id = 'dvc-store'
   and not exists (select 1 from storage.objects o where o.bucket_id = b.id);
