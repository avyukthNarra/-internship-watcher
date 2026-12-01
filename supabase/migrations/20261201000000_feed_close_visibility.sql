-- Direct boards remain authoritative; a closed aggregate copy alone must not
-- hide another open copy of the same posting. Preserve all other view behavior.
create or replace view public.feed_jobs
  with (security_invoker = true)
as
select distinct on (j.identity)
       j.id, j.identity, j.company, j.title, j.location, j.url,
       coalesce((select array_agg(distinct t order by t)
                   from public.jobs x cross join lateral unnest(x.terms) as t
                  where x.identity = j.identity), '{}'::text[]) as terms,
       j.source, j.category,
       min(j.first_seen) over (partition by j.identity) as first_seen
  from public.jobs j
 where j.closed_at is null
   and not exists (
         select 1 from public.jobs c
          where c.identity = j.identity and c.closed_at is not null
            and c.source in ('greenhouse', 'lever', 'ashby', 'workday'))
 order by j.identity,
          (j.source in ('greenhouse', 'lever', 'ashby', 'workday')) desc,
          j.first_seen asc,
          j.id asc;
