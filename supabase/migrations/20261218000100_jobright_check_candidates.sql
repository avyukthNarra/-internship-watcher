-- Confirm absence using the complete-snapshot checkpoint, then expose only IDs.
create view public.jobright_check_candidates with (security_barrier = true) as
select job.id
from public.state_docs as checkpoint
cross join lateral jsonb_each_text(checkpoint.value->'missing') as pending(id, since)
join public.jobs as job on job.id = pending.id
where checkpoint.name = 'missing-feed:jobright'
  and job.source = 'jobright'
  and job.id ~ '^jobright:[0-9a-f]+$'
  and job.closed_at is null
  and to_timestamp(pending.since::double precision) <= now() - interval '1 day'
  and job.last_seen <= to_timestamp(pending.since::double precision)
order by pending.since::double precision, job.id;

revoke all on public.jobright_check_candidates from public, anon, authenticated;
grant select on public.jobright_check_candidates to workday_laptop;
