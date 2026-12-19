"""Database writes for discovered jobs and the repository default company list."""
from contextlib import nullcontext
import os
from datetime import datetime, timezone

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from job_utils import job_identity
from project_config import DEFAULT_JOBRIGHT_MISSING_GRACE_DAYS, default_top_names


def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(url, prepare_threshold=None, connect_timeout=20)


def _timestamp(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    return value


def refresh_feed_snapshot():
    with connect() as conn:
        conn.execute("select public.refresh_feed_snapshot()")


def sync_default_top_companies(cfg):
    # "top": false wins over company_keywords: such companies are collected, not default-top.
    names = default_top_names(cfg)
    with connect() as conn:
        conn.execute("delete from public.default_top_companies")
        if names:
            conn.cursor().executemany(
                "insert into public.default_top_companies (name) values (%s)",
                [(name,) for name in names],
            )


def upsert_jobs(jobs, now, *, conn=None):
    """Upsert in batches and return new IDs. The caller owns a supplied connection."""
    now = _timestamp(now)
    rows_by_id = {}
    for job in jobs:
        job_id = job["id"]
        # Configured boards and aggregate feeds can overlap; the last copy is authoritative.
        rows_by_id[job_id] = (
            job_id,
            job_identity(job),
            job.get("company") or "",
            job.get("title") or "",
            job.get("location") or "",
            job.get("url") or "",
            list(job.get("terms") or []),
            job.get("source") or job_id.split(":", 1)[0],
            job.get("category"),
            now,
            now,
        )
    rows = list(rows_by_id.values())
    if not rows:
        return set()

    batch_size = 1000
    row_placeholders = sql.SQL("({})").format(
        sql.SQL(", ").join(sql.Placeholder() for _ in rows[0])
    )
    statement = sql.SQL("""insert into public.jobs
        (id, identity, company, title, location, url, terms, source, category, first_seen, last_seen)
        values {values}
        on conflict (id) do update set
          identity = excluded.identity,
          company = excluded.company,
          title = excluded.title,
          location = excluded.location,
          url = excluded.url,
          terms = excluded.terms,
          source = excluded.source,
          category = excluded.category,
          last_seen = excluded.last_seen,
          closed_at = null
        where public.jobs.identity is distinct from excluded.identity
           or public.jobs.company is distinct from excluded.company
           or public.jobs.title is distinct from excluded.title
           or public.jobs.location is distinct from excluded.location
           or public.jobs.url is distinct from excluded.url
           or public.jobs.terms is distinct from excluded.terms
           or public.jobs.source is distinct from excluded.source
           or public.jobs.category is distinct from excluded.category
           or public.jobs.closed_at is not null
           or public.jobs.last_seen <= excluded.last_seen - interval '1 hour'
        returning id, (xmax = 0) as inserted""")
    inserted_ids = set()
    with (connect() if conn is None else nullcontext(conn)) as conn:
        for start in range(0, len(rows), batch_size):
            batch = rows[start:start + batch_size]
            values_sql = sql.SQL(", ").join(row_placeholders for _ in batch)
            query = statement.format(values=values_sql)
            params = [value for row in batch for value in row]
            returned = conn.execute(query, params).fetchall()
            inserted_ids.update(job_id for job_id, inserted in returned if inserted)
    return inserted_ids


def close_missing_jobs(board_sources_ok, seen_ids, now, *, faceted_workday_sources=()):
    """Confirm board absences over 24 hours except on unfiltered Workday boards."""
    sources = sorted(set(board_sources_ok))
    if not sources:
        return
    now = _timestamp(now)
    stamp = now.timestamp()
    present = set(seen_ids)
    grace_sources = [source for source in sources
                     if not source.startswith("workday:") or source in faceted_workday_sources]
    workday = sorted(set(sources) - set(grace_sources))
    keys = [f"missing-board:{source}" for source in grace_sources]
    with connect() as conn:
        states = {}
        if keys:
            # Both insertion and locking follow the same order in every scan.
            conn.execute("""insert into public.state_docs (name, kind, value)
                            select name, 'value', '{}'::jsonb
                            from unnest(%s::text[]) as names(name) order by name
                            on conflict do nothing""", (keys,))
            states = dict(conn.execute(
                """select name, value from public.state_docs
                   where name = any(%s::text[]) order by name for update""", (keys,)))
        current = [source for source in grace_sources
                   if states[f"missing-board:{source}"].get("checked_at", 0) < stamp]
        previous = {source: {} for source in current}
        if current:
            for source, job_id, last_seen in conn.execute(
                """select boards.source, job.id, job.last_seen
                   from unnest(%s::text[]) as boards(source)
                   join public.jobs as job
                     on left(job.id, length(boards.source) + 1) = boards.source || ':'
                   where job.closed_at is null""", (current,)):
                previous[source][job_id] = last_seen
        updates = []
        close = set()
        for source in current:
            key = f"missing-board:{source}"
            prior = states[key].get("missing", {})
            pending = {}
            for job_id in previous[source].keys() - present:
                since = prior.get(job_id, stamp)
                if previous[source][job_id].timestamp() > since:
                    since = stamp
                if stamp - since >= MISSING_GRACE_SECONDS:
                    close.add(job_id)
                else:
                    pending[job_id] = since
            updates.append({"name": key, "value": {"checked_at": stamp, "missing": pending}})
        if close or workday:
            conn.execute("""update public.jobs as job set closed_at = %s
                            where job.closed_at is null and (
                              (job.id = any(%s::text[]) and job.last_seen <= %s)
                              or (not (job.id = any(%s::text[])) and exists (
                                select 1 from unnest(%s::text[]) as boards(source)
                                where left(job.id, length(boards.source) + 1) = boards.source || ':'
                              )))""", (now, list(close), now, list(present), workday))
        if updates:
            conn.execute("""update public.state_docs as state
                            set value = changes.value, updated_at = now()
                            from jsonb_to_recordset(%s::jsonb) as changes(name text, value jsonb)
                            where state.name = changes.name""", (Jsonb(updates),))


def close_confirmed_workday_jobs(removed_ids, seen_ids, now, checked_at):
    """Close only explicitly removed IDs, never a whole capped board.

    A newer sighting/reopening or a listing in this snapshot wins over a probe.
    checked_at is the start of the laptop scan, not the pipeline read time.
    """
    ids = sorted(set(removed_ids) - set(seen_ids))
    if not ids or checked_at is None:
        return
    with connect() as conn:
        conn.execute(
            """update public.jobs set closed_at = %s
               where id = any(%s::text[]) and id like 'workday:%%'
                 and closed_at is null and last_seen < %s""",
            (_timestamp(now), ids, checked_at),
        )


# A feed must retain at least this fraction of its previously open jobs.
MIN_FEED_RETAINED_FRACTION = 0.5
FEEDS_SUPPORTING_CLOSURE = frozenset({"simplify", "vanshb03", "jobright"})


MISSING_GRACE_SECONDS = 24 * 60 * 60


def close_confirmed_jobright_jobs(checks, seen_ids, now, checked_at, *, conn):
    """Close confirmed page removals after a day of checkpointed feed absence."""
    removed = [job_id for job_id, status in checks.items() if status == "removed" and job_id not in seen_ids]
    if removed and checked_at is not None:
        now = _timestamp(now)
        conn.execute(
            """update public.jobs as job set closed_at = %s
               where job.source = 'jobright' and job.id = any(%s::text[])
                 and job.closed_at is null and job.last_seen < %s
                 and exists (
                   select 1 from public.state_docs as state
                   where state.name = 'missing-feed:jobright'
                     and case when jsonb_typeof(state.value->'missing'->job.id) = 'number'
                              then (state.value->'missing'->>job.id)::double precision <= %s
                              else false end
                 )""",
            (now, removed, checked_at, now.timestamp() - MISSING_GRACE_SECONDS),
        )


def close_missing_feed_jobs(feed_seen_ids, now, feed_inactive_ids=None,
                            jobright_missing_grace_days=DEFAULT_JOBRIGHT_MISSING_GRACE_DAYS,
                            title_excluded_ids=None, *, conn=None):
    """Close removals and confirmed absences. The caller owns a supplied connection."""
    sources = FEEDS_SUPPORTING_CLOSURE.intersection(feed_seen_ids)
    if not sources:
        return
    now = _timestamp(now)
    stamp = now.timestamp()
    with (connect() if conn is None else nullcontext(conn)) as conn:
        for source in sorted(sources):
            present = feed_seen_ids[source]
            inactive = (feed_inactive_ids or {}).get(source, set())
            if not present and not inactive:
                continue
            # One private checkpoint per feed. Lock it so status changes and the
            # first-missing times commit together, including across runner restarts.
            key = f"missing-feed:{source}"
            conn.execute("""insert into public.state_docs (name, kind, value)
                            values (%s, 'value', '{}') on conflict do nothing""", (key,))
            state, = conn.execute("select value from public.state_docs where name = %s for update",
                                  (key,)).fetchone()
            if state.get("checked_at", 0) >= stamp:
                continue
            previous = dict(conn.execute(
                """select id, last_seen from public.jobs where source = %s
                   and closed_at is null and id like %s""", (source, source + ':%')))
            if source != "jobright" and len(previous.keys() & (present | inactive)) < len(previous) * MIN_FEED_RETAINED_FRACTION:
                continue

            present = present - (title_excluded_ids or {}).get(source, set())
            if present:
                conn.execute("""update public.jobs set last_seen = %s
                                where source = %s and id = any(%s::text[])
                                  and closed_at is null
                                  and last_seen <= %s - interval '1 hour'""",
                             (now, source, list(present), now))
            grace = jobright_missing_grace_days * 86400 if source == "jobright" else MISSING_GRACE_SECONDS
            pending = {}
            close = []
            prior = state.get("missing", {})
            for job_id in previous.keys() - present:
                since = prior.get(job_id, stamp)
                if previous[job_id].timestamp() > since:
                    since = stamp  # seen again since the previous absence
                if job_id in inactive or stamp - since >= grace:
                    close.append(job_id)
                else:
                    pending[job_id] = since
            if close:
                conn.execute("""update public.jobs set closed_at = %s
                                where source = %s and id = any(%s::text[])
                                  and closed_at is null and last_seen <= %s""",
                             (now, source, close, now))
            conn.execute("""update public.state_docs set value = %s, updated_at = now()
                            where name = %s""",
                         (Jsonb({"checked_at": stamp, "missing": pending}), key))


# The website's public window (see site/src/lib/feed-selection.ts).
SITE_WINDOW_DAYS = 45


def read_data_summary(now):
    """Three cheap job-data numbers for the alert Worker; any failed read is None.

    - open_jobs: visible feed groups last seen within the site's window;
    - newest_first_seen: max(jobs.first_seen), read from jobs_first_seen_idx;
    - postings_snapshot_at: the one posting_snapshot row's generated_ms, in seconds.
    Never raises: these checks must not fail a pipeline run.
    """
    summary = {"open_jobs": None, "newest_first_seen": None, "postings_snapshot_at": None}
    reads = {
        "open_jobs": ("""select count(*) from public.feed_jobs
                         where last_seen >= %s - make_interval(days => %s)""",
                      (_timestamp(now), SITE_WINDOW_DAYS), int),
        "newest_first_seen": ("select max(first_seen) from public.jobs", None, lambda v: v.timestamp()),
        "postings_snapshot_at": ("select generated_ms from public.posting_snapshot where id",
                                 None, lambda v: v / 1000),
    }
    try:
        conn = connect()
    except Exception:
        return summary
    try:
        with conn:
            conn.autocommit = True  # one failed read must not abort the others
            for key, (query, params, convert) in reads.items():
                try:
                    row = conn.execute(query, params).fetchone()
                    if row and row[0] is not None:
                        summary[key] = convert(row[0])
                except Exception:
                    pass
    except Exception:
        pass
    return summary


def load_unresolved_vansh_jobs(now):
    """Include the website's existing 45-day window, not just new feed entries.

    Closed copies participate too: resolving them must retain board-authoritative
    visibility and merged terms, without reopening or re-dating any row.
    """
    with connect() as conn:
        rows = conn.execute(
            """select id, url from public.jobs
               where source = 'vanshb03' and id like 'vanshb03:%%'
                 and url ~* '^https?://go[.]vansh[.]nyc/'
                 and first_seen >= %s - interval '45 days'
               order by first_seen desc, id""", (_timestamp(now),),
        ).fetchall()
    return [{'id': job_id, 'url': url} for job_id, url in rows]


def update_resolved_job_urls(jobs, original_urls):
    """Backfill identity/URL only; retain IDs, saved history, dates and closure."""
    rows = [(job['url'], job_identity(job), job['id'], original_urls[job['id']])
            for job in jobs if job['url'] != original_urls[job['id']]]
    if not rows:
        return
    with connect() as conn:
        conn.cursor().executemany(
            """update public.jobs set url = %s, identity = %s
               where id = %s and url = %s and source = 'vanshb03'""", rows,
        )
