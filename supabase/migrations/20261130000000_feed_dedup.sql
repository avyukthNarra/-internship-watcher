-- Website feed: one row per job identity, closed jobs hidden.
-- A posting stored from an aggregate feed and from a direct board shares one
-- identity (job_utils.job_identity) but has two rows in public.jobs. The feed
-- shows the direct-board row when there is one (canonical apply link), dated
-- when the job was first seen from any source. A job closed on its direct board
-- is hidden even if a feed still lists it; aggregate rows are never closed.
create view public.feed_jobs
  with (security_invoker = true)
as
select distinct on (j.identity)
       j.id, j.identity, j.company, j.title, j.location, j.url,
       -- Direct boards store no season terms, so merge them from every copy.
       coalesce((select array_agg(distinct t order by t)
                   from public.jobs x cross join lateral unnest(x.terms) as t
                  where x.identity = j.identity), '{}'::text[]) as terms,
       j.source, j.category,
       min(j.first_seen) over (partition by j.identity) as first_seen
  from public.jobs j
 where j.closed_at is null
   and not exists (
         select 1 from public.jobs c
          where c.identity = j.identity and c.closed_at is not null)
 order by j.identity,
          (j.source in ('greenhouse', 'lever', 'ashby', 'workday')) desc,
          j.first_seen asc,
          j.id asc;

revoke all on public.feed_jobs from anon, authenticated;
grant select on public.feed_jobs to anon, authenticated;

-- top_jobs reads the deduplicated feed instead of public.jobs (body otherwise unchanged).
create or replace function public.top_jobs(
  p_days int,
  p_limit int,
  p_offset int,
  p_query text,
  p_term text,
  p_location text,
  p_source text
)
returns table (
  id text,
  company text,
  title text,
  location text,
  url text,
  terms text[],
  source text,
  category text,
  first_seen timestamptz,
  total_count bigint
)
language plpgsql
stable
security invoker
set search_path = ''
as $$
declare
  days int := greatest(0, least(coalesce(p_days, 45), 3650));
  page_size int := greatest(1, least(coalesce(p_limit, 24), 100));
  page_offset int := greatest(coalesce(p_offset, 0), 0);
begin
  if (select auth.uid()) is null then
    return query execute $query$
      select j.id, j.company, j.title, j.location, j.url, j.terms, j.source, j.category, j.first_seen, count(*) over ()
        from public.feed_jobs j
       where j.first_seen >= now() - make_interval(days => $1)
         and exists (select 1 from public.default_top_companies c where lower(c.name) = lower(j.company))
         and ($4 is null or j.company ilike '%' || $4 || '%' or j.title ilike '%' || $4 || '%' or j.location ilike '%' || $4 || '%')
         and ($5 is null or j.terms @> array[$5]::text[])
         and ($6 is null or j.location ilike '%' || $6 || '%')
         and ($7 is null or j.source = $7)
       order by j.first_seen desc, j.id asc
       limit $2 offset $3
    $query$ using days, page_size, page_offset, p_query, p_term, p_location, p_source;
  else
    return query execute $query$
      select j.id, j.company, j.title, j.location, j.url, j.terms, j.source, j.category, j.first_seen, count(*) over ()
        from public.feed_jobs j
       where j.first_seen >= now() - make_interval(days => $1)
         and exists (select 1 from public.user_top_companies c where c.user_id = (select auth.uid()) and lower(c.company) = lower(j.company))
         and ($4 is null or j.company ilike '%' || $4 || '%' or j.title ilike '%' || $4 || '%' or j.location ilike '%' || $4 || '%')
         and ($5 is null or j.terms @> array[$5]::text[])
         and ($6 is null or j.location ilike '%' || $6 || '%')
         and ($7 is null or j.source = $7)
       order by j.first_seen desc, j.id asc
       limit $2 offset $3
    $query$ using days, page_size, page_offset, p_query, p_term, p_location, p_source;
  end if;
end
$$;
