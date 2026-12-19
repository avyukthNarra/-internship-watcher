-- Behaviour tests for the init migration. Every check raises on failure (run with ON_ERROR_STOP).
\set ON_ERROR_STOP on

-- Pipeline data (as the owner, like the service role).
insert into public.jobs (id, identity, company, title, url, source)
values ('greenhouse:acme:1', 'acme|swe intern', 'Acme', 'SWE Intern', 'https://example.com/1', 'greenhouse'),
       ('lever:beta:2', 'beta|ml intern', 'Beta', 'ML Intern', 'https://example.com/2', 'lever');
insert into public.default_top_companies values ('Acme'), ('Gamma');
insert into public.posting_snapshot (generated_ms, payload)
values (1, '{"posting":{},"simplify":{},"vanshb03":{}}');

-- Two sign-ups: A via Discord, B via Google.
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-00000000000a', 'a@example.com', '{"full_name": "User A"}'),
  ('00000000-0000-0000-0000-00000000000b', 'b@example.com', '{"name": "User B"}');
insert into auth.identities (user_id, provider, provider_id) values
  ('00000000-0000-0000-0000-00000000000a', 'discord', '111222333444555666'),
  ('00000000-0000-0000-0000-00000000000b', 'google', 'g-123');

do $$ begin
  assert (select count(*) from public.profiles) = 2, 'profiles created on sign-up';
  assert (select count(*) from public.user_preferences) = 2, 'preferences created on sign-up';
  assert (select discord_user_id from public.profiles where email = 'a@example.com') = '111222333444555666', 'discord id recorded';
  assert (select discord_user_id from public.profiles where email = 'b@example.com') is null, 'no discord id for google user';
end $$;

-- ---------------------------------------------------------------- act as user A
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000a', false);

insert into public.user_jobs (user_id, job_id) values ('00000000-0000-0000-0000-00000000000a', 'greenhouse:acme:1');
update public.user_jobs set status = 'applied' where job_id = 'greenhouse:acme:1';
insert into public.user_top_company_overrides values
  ('00000000-0000-0000-0000-00000000000a', 'Gamma', 'remove'),
  ('00000000-0000-0000-0000-00000000000a', 'Beta', 'add');
update public.user_preferences set roles = '{ML}' where user_id = '00000000-0000-0000-0000-00000000000a';

do $$ begin
  assert (select applied_at is not null from public.user_jobs where job_id = 'greenhouse:acme:1'), 'applied_at stamped';
  assert (select follow_up_on = (applied_at + interval '14 days')::date from public.user_jobs
           where job_id = 'greenhouse:acme:1'), 'follow-up defaulted to 14 days';
  assert (select count(*) from public.user_job_events) = 2, 'saved + applied events logged';
  assert (select array_agg(company order by company) from public.user_top_companies) = '{Acme,Beta}',
         'top list = default + add - remove';
  assert (select count(*) from public.profiles) = 1, 'A sees only own profile';
  assert (select count(*) from public.jobs) = 2, 'jobs readable';
end $$;

-- A can dismiss, repeat the same request and undo without creating tracker events.
insert into public.recommendation_dismissals values (auth.uid(), 'beta|ml intern');
insert into public.recommendation_dismissals values (auth.uid(), 'beta|ml intern') on conflict do nothing;
do $$ begin
  assert (select count(*) from public.recommendation_dismissals) = 1, 'dismissal visible to owner';
  delete from public.recommendation_dismissals where user_id = auth.uid() and identity = 'beta|ml intern';
  assert found, 'owner can undo';
  assert (select count(*) from public.user_job_events) = 2, 'undo does not change tracker';
end $$;
insert into public.recommendation_dismissals values (auth.uid(), 'beta|ml intern');

-- A cannot write rows for B, set its own Discord ID, or touch pipeline tables.
do $$ begin
  begin
    insert into public.user_jobs (user_id, job_id) values ('00000000-0000-0000-0000-00000000000b', 'lever:beta:2');
    raise exception 'FAIL: wrote a row for another user';
  exception when insufficient_privilege then null; end;
  begin
    update public.profiles set discord_user_id = '999' where user_id = '00000000-0000-0000-0000-00000000000a';
    raise exception 'FAIL: changed own discord id';
  exception when insufficient_privilege then null; end;
  begin
    perform 1 from public.state_docs;
    raise exception 'FAIL: read pipeline state';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.jobs (id, identity, company, title, url, source) values ('x', 'x', 'x', 'x', 'x', 'x');
    raise exception 'FAIL: user inserted a job';
  exception when insufficient_privilege then null; end;
end $$;

-- ---------------------------------------------------------------- act as user B
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000b', false);
do $$ begin
  assert not exists (select from public.recommendation_dismissals), 'B cannot read A dismissals';
  delete from public.recommendation_dismissals;
  assert not found, 'B cannot undo A dismissals';
  begin
    insert into public.recommendation_dismissals values ('00000000-0000-0000-0000-00000000000a', 'other');
    raise exception 'FAIL: dismissed a role for another user';
  exception when insufficient_privilege then null; end;
  assert (select count(*) from public.user_jobs) = 0, 'B cannot see A''s tracker';
  assert (select count(*) from public.user_job_events) = 0, 'B cannot see A''s history';
  assert (select array_agg(company order by company) from public.user_top_companies) = '{Acme,Gamma}',
         'B gets the plain default list';
  assert (select count(*) from public.posting_snapshot) = 1, 'signed-in users can read posting snapshot';
  begin
    update public.posting_snapshot set generated_ms = 2;
    raise exception 'FAIL: signed-in user updated a posting snapshot';
  exception when insufficient_privilege then null; end;
  begin
    delete from public.posting_snapshot;
    raise exception 'FAIL: signed-in user deleted a posting snapshot';
  exception when insufficient_privilege then null; end;
end $$;
update public.user_jobs set status = 'offer';   -- touches nothing: RLS hides A's rows

-- ---------------------------------------------------------------- anonymous visitor
set role anon;
select set_config('request.jwt.claim.sub', '', false);
do $$ begin
  assert (select count(*) from public.jobs) = 2, 'anon can read jobs';
  perform count(*) from public.feed_jobs;
  begin
    perform public.refresh_feed_snapshot();
    raise exception 'FAIL: anon refreshed feed snapshot';
  exception when insufficient_privilege then null; end;
  assert (select count(*) from public.posting_snapshot) = 1, 'anon can read posting snapshot';
  begin
    insert into public.posting_snapshot (generated_ms, payload)
    values (2, '{"posting":{},"simplify":{},"vanshb03":{}}');
    raise exception 'FAIL: anon inserted a posting snapshot';
  exception when insufficient_privilege then null; end;
  begin
    update public.posting_snapshot set generated_ms = 2;
    raise exception 'FAIL: anon updated a posting snapshot';
  exception when insufficient_privilege then null; end;
  begin
    delete from public.posting_snapshot;
    raise exception 'FAIL: anon deleted a posting snapshot';
  exception when insufficient_privilege then null; end;
  begin
    perform 1 from public.recommendation_dismissals;
    raise exception 'FAIL: anon read dismissals';
  exception when insufficient_privilege then null; end;
  begin
    perform 1 from public.user_jobs;
    raise exception 'FAIL: anon read trackers';
  exception when insufficient_privilege then null; end;
end $$;
reset role;

-- Jobright candidates expose only open IDs from confirmed missing snapshots.
begin;
insert into public.jobs (id, identity, company, title, url, source, last_seen, closed_at)
select id, id, 'Example', 'Intern', 'https://example.com/job', source,
       now() - age, case when id = 'jobright:aa' then now() end
from (values ('jobright:bb', 'jobright', interval '4 days'),
             ('jobright:cc', 'jobright', interval '3 days'),
             ('jobright:aa', 'jobright', interval '5 days'),
             ('jobright:dd', 'jobright', interval '2 hours'),
             ('jobright:ee', 'jobright', interval '6 days'),
             ('jobright:ff', 'jobright', interval '1 hour'),
             ('greenhouse:acme:3', 'greenhouse', interval '5 days')) as fixture(id, source, age);
insert into public.state_docs (name, kind, value)
select 'missing-feed:jobright', 'value',
       jsonb_build_object('missing', jsonb_object_agg(id, extract(epoch from now() - missing_for)))
from (values ('jobright:bb', interval '3 days'),
             ('jobright:cc', interval '2 days'),
             ('jobright:aa', interval '4 days'),
             ('jobright:dd', interval '1 hour'),
             ('jobright:ff', interval '3 days'),
             ('greenhouse:acme:3', interval '4 days')) as fixture(id, missing_for);

set local role workday_laptop;
do $$ begin
  assert array(select id from public.jobright_check_candidates limit 8) =
    array['jobright:bb', 'jobright:cc'], 'only pending open Jobright IDs, oldest first';
  assert (select array_agg(column_name::text) from information_schema.columns
          where table_schema = 'public' and table_name = 'jobright_check_candidates') =
    array['id'], 'candidate view exposes only IDs';
  assert not has_table_privilege('workday_laptop', 'public.jobs', 'SELECT'), 'laptop cannot read jobs';
  assert not has_table_privilege('workday_laptop', 'public.state_docs', 'SELECT'), 'laptop cannot read state';
  assert not has_table_privilege('workday_laptop', 'public.jobright_check_candidates',
                                 'INSERT, UPDATE, DELETE'), 'laptop cannot write candidates';
end $$;
set local role anon;
do $$ begin
  begin
    perform id from public.jobright_check_candidates;
    raise exception 'FAIL: anon read Jobright candidates';
  exception when insufficient_privilege then null; end;
end $$;
set local role authenticated;
do $$ begin
  begin
    perform id from public.jobright_check_candidates;
    raise exception 'FAIL: authenticated user read Jobright candidates';
  exception when insufficient_privilege then null; end;
end $$;
rollback;

do $$ begin
  assert (select status from public.user_jobs where job_id = 'greenhouse:acme:1') = 'applied', 'B could not modify A''s row';
end $$;

-- Storage bounds: oversized preferences and too many overrides are rejected.
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000a', false);
do $$ begin
  begin
    update public.user_preferences set roles = (select array_agg('role' || g) from generate_series(1, 51) g)
     where user_id = '00000000-0000-0000-0000-00000000000a';
    raise exception 'FAIL: oversized preferences accepted';
  exception when check_violation then null; end;
  insert into public.user_top_company_overrides (user_id, company, action)
    select '00000000-0000-0000-0000-00000000000a', 'cap-co-' || g, 'add'
      from generate_series(1, 500 - (select count(*) from public.user_top_company_overrides
                                      where user_id = '00000000-0000-0000-0000-00000000000a')) g
    on conflict do nothing;  -- fill up to exactly the 500 limit (A already has earlier overrides)
  begin
    insert into public.user_top_company_overrides (user_id, company, action)
      values ('00000000-0000-0000-0000-00000000000a', 'one-too-many', 'add');
    raise exception 'FAIL: override cap not enforced';
  exception when program_limit_exceeded then null; end;
  update public.user_top_company_overrides set action = 'remove'
   where user_id = '00000000-0000-0000-0000-00000000000a' and company = 'cap-co-1';
  delete from public.user_top_company_overrides where company like 'cap-co-%';
end $$;
reset role;

-- Deleting an account cascades through all of its data.
delete from auth.users where id = '00000000-0000-0000-0000-00000000000a';
do $$ begin
  assert not exists (select from public.recommendation_dismissals), 'dismissals deleted with account';
  assert (select count(*) from public.user_jobs) = 0, 'tracker deleted with account';
  assert (select count(*) from public.user_top_company_overrides) = 0, 'overrides deleted with account';
  assert (select count(*) from public.user_job_events) = 0, 'history deleted with account';
end $$;

select 'ALL RLS TESTS PASSED' as result;

-- Analytics writes are server-only.
set role anon;
select set_config('request.jwt.claim.sub', '', false);
do $$ begin
  begin
    perform public.track_page_view('/test?secret=1', null, null, null, null, null, 'abcdef', 'abcdef');
    raise exception 'FAIL: client wrote page view';
  exception when insufficient_privilege then null; end;
  begin
    perform 1 from public.page_views;
    raise exception 'FAIL: anon read page views';
  exception when insufficient_privilege then null; end;
  begin
    perform public.analytics_summary(now() - interval '1 day', now(), 'hour');
    raise exception 'FAIL: anon called analytics';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000b', false);
do $$ begin
  begin
    perform public.track_page_view('/test?secret=1', null, null, null, null, null, 'abcdef', 'abcdef');
    raise exception 'FAIL: client wrote page view';
  exception when insufficient_privilege then null; end;
  begin
    perform public.analytics_summary(now() - interval '1 day', now(), 'hour');
    raise exception 'FAIL: non-owner called analytics';
  exception when raise_exception then
    if sqlerrm <> 'forbidden' then raise; end if;
  end;
  begin
    perform public.product_metrics();
    raise exception 'FAIL: non-owner called product metrics';
  exception when raise_exception then
    if sqlerrm <> 'forbidden' then raise; end if;
  end;
end $$;
reset role;

-- First session receives two distinct seeds; next session follows inactivity.
set role service_role;
do $$ begin
  perform public.track_page_view('/test?secret=1', null, null, null, null, null, 'abcdef', 'abcdef');
  perform public.track_page_view('/second', null, null, null, null, null, 'abcdef', 'bbb');
end $$;
reset role;
do $$ begin
  assert (select count(distinct session) from public.page_views where visitor = 'abcdef') = 1, 'active session reused';
end $$;
update public.page_views set at = now() - interval '31 minutes' where visitor = 'abcdef';
set role service_role;
select public.track_page_view('/third', null, null, null, null, null, 'abcdef', 'ccc');
reset role;
do $$ begin
  assert (select path from public.page_views where visitor = 'abcdef' order by id limit 1) = '/test', 'query removed from stored path';
end $$;
set role service_role;
do $$ begin
  for i in 1..65 loop
    perform public.track_page_view('/cap', null, null, null, null, null, 'aabbcc', 'aabbcc');
  end loop;
end $$;
reset role;
do $$ begin
  assert (select count(*) from public.page_views where visitor = 'aabbcc') = 60, 'collector enforces visitor cap';
end $$;
insert into public.site_owners (user_id) values ('00000000-0000-0000-0000-00000000000b');
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000b', false);
do $$ declare summary jsonb; product jsonb; begin
  summary := public.analytics_summary(now() - interval '1 day', now() + interval '1 second', 'hour');
  product := public.product_metrics();
  assert (summary->>'visits')::int = 3, 'inactivity starts new session';
  assert abs((summary->>'bounce_rate')::numeric - 1.0/3) < 0.00001, 'bounce is a fraction';
  assert (summary->>'views')::int = 63, 'owner can read aggregate views';
  assert jsonb_typeof(summary->'series') = 'array', 'series has the expected shape';
  assert jsonb_typeof(product->'signups') = 'object', 'owner can read product metrics';
  begin
    perform 1 from public.site_owners;
    raise exception 'FAIL: owner read owner table directly';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
