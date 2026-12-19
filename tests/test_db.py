import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import psycopg

import db
import state_db


TEST_URL = os.environ.get("TEST_DATABASE_URL")


class RecordingBoardConnection:
    """Small in-memory cursor for closure decisions and statement counts."""
    def __init__(self, jobs, states=None):
        self.jobs = jobs
        self.states = states or {}
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, statement, params=()):
        self.statements.append(statement)
        if "insert into public.state_docs" in statement:
            for key in params[0]:
                self.states.setdefault(key, {})
        elif "select name, value from public.state_docs" in statement:
            return [(key, self.states[key]) for key in params[0]]
        elif "select boards.source, job.id" in statement:
            return [(source, job_id, last_seen) for source in params[0]
                    for job_id, (last_seen, closed) in self.jobs.items()
                    if job_id.startswith(source + ":") and closed is None]
        elif "update public.jobs" in statement:
            now, close, cutoff, present, workday = params
            for job_id, (last_seen, closed) in list(self.jobs.items()):
                if closed is None and ((job_id in close and last_seen <= cutoff) or
                    (job_id not in present and any(job_id.startswith(s + ":") for s in workday))):
                    self.jobs[job_id] = (last_seen, now)
        elif "update public.state_docs" in statement:
            for row in params[0].obj:
                self.states[row["name"]] = row["value"]
        return []


class BoardClosureUnitTests(unittest.TestCase):
    def test_faceted_workday_jobs_use_grace_and_reappearance_resets_it(self):
        now = datetime(2026, 12, 18, tzinfo=timezone.utc)
        source = "workday:example/Careers/wd5"
        stays_missing = f"{source}:/job/Seattle/Intern_1"
        reappears = f"{source}:/job/Seattle/Intern_2"
        unfiltered = "workday:other/Careers/wd5:/job/Seattle/Intern_3"
        conn = RecordingBoardConnection({i: (now, None) for i in (stays_missing, reappears, unfiltered)})
        sources = {source, "workday:other/Careers/wd5"}
        with patch.object(db, "connect", return_value=conn):
            db.close_missing_jobs(sources, set(), now, faceted_workday_sources={source})
            self.assertIsNone(conn.jobs[stays_missing][1])
            self.assertIsNone(conn.jobs[reappears][1])
            self.assertEqual(conn.jobs[unfiltered][1], now)
            db.close_missing_jobs(sources, {reappears}, now + timedelta(hours=23),
                                  faceted_workday_sources={source})
            self.assertIsNone(conn.jobs[stays_missing][1])
            db.close_missing_jobs(sources, set(), now + timedelta(hours=24),
                                  faceted_workday_sources={source})
            self.assertEqual(conn.jobs[stays_missing][1], now + timedelta(hours=24))
            self.assertIsNone(conn.jobs[reappears][1])
            db.close_missing_jobs(sources, set(), now + timedelta(hours=48),
                                  faceted_workday_sources={source})
            self.assertEqual(conn.jobs[reappears][1], now + timedelta(hours=48))

    def test_sql_calls_are_bounded_for_many_boards_with_closures(self):
        now = datetime(2026, 11, 26, tzinfo=timezone.utc)

        def count(boards):
            sources = [f"greenhouse:b{i}" for i in range(boards)] + ["workday:tenant"]
            jobs = {source + ":1": (now - timedelta(days=2), None) for source in sources}
            states = {"missing-board:" + source: {
                "checked_at": (now - timedelta(days=2)).timestamp(),
                "missing": {source + ":1": (now - timedelta(days=1)).timestamp()}}
                for source in sources[:-1]}
            conn = RecordingBoardConnection(jobs, states)
            with patch.object(db, "connect", return_value=conn):
                db.close_missing_jobs(sources, set(), now)
            self.assertTrue(all(closed == now for _, closed in conn.jobs.values()))
            return len(conn.statements)

        small, large = count(1), count(283)
        self.assertLessEqual(large, small + 2, (small, large))
        self.assertLessEqual(large, 8)

    def test_missing_confirmation_and_reappearance(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        job_id = "lever:acme:123"
        conn = RecordingBoardConnection({job_id: (now, None)})
        with patch.object(db, "connect", return_value=conn):
            db.close_missing_jobs(["lever:acme"], set(), now)
            self.assertEqual(conn.states["missing-board:lever:acme"]["missing"], {job_id: now.timestamp()})
            db.close_missing_jobs(["lever:acme"], set(), now + timedelta(hours=23))
            self.assertIsNone(conn.jobs[job_id][1])
            db.close_missing_jobs(["lever:acme"], {job_id}, now + timedelta(hours=23, minutes=30))
            self.assertEqual(conn.states["missing-board:lever:acme"]["missing"], {})
            db.close_missing_jobs(["lever:acme"], set(), now + timedelta(hours=24))
            db.close_missing_jobs([], set(), now + timedelta(hours=49))
            self.assertIsNone(conn.jobs[job_id][1])
            db.close_missing_jobs(["lever:acme"], set(), now + timedelta(hours=49))
            self.assertEqual(conn.jobs[job_id][1], now + timedelta(hours=49))

    def test_stale_snapshot_and_concurrent_sighting_do_not_close(self):
        now = datetime(2026, 11, 26, tzinfo=timezone.utc)
        old = now - timedelta(days=2)
        jobs = {"lever:current:1": (old, None), "lever:future:1": (old, None)}
        states = {
            "missing-board:lever:current": {"checked_at": old.timestamp(),
                "missing": {"lever:current:1": (now - timedelta(days=1)).timestamp()}},
            "missing-board:lever:future": {"checked_at": (now + timedelta(hours=1)).timestamp(),
                "missing": {"lever:future:1": old.timestamp()}},
        }

        class RacingConnection(RecordingBoardConnection):
            def execute(self, statement, params=()):
                if "update public.jobs" in statement:
                    self.jobs["lever:current:1"] = (now + timedelta(seconds=1), None)
                return super().execute(statement, params)

        conn = RacingConnection(jobs, states)
        with patch.object(db, "connect", return_value=conn):
            db.close_missing_jobs(["lever:future", "lever:current"], [], now)
        self.assertIsNone(conn.jobs["lever:current:1"][1])
        self.assertIsNone(conn.jobs["lever:future:1"][1])
        self.assertEqual(conn.states["missing-board:lever:future"], states["missing-board:lever:future"])


@unittest.skipUnless(TEST_URL, "set TEST_DATABASE_URL to run Postgres tests")
class JobsDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_URL": TEST_URL})
        self.env.start()
        self.addCleanup(self.env.stop)
        root = Path(__file__).resolve().parents[1]
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("drop schema if exists public cascade")
            conn.execute("create schema public")
            conn.execute("drop schema if exists auth cascade")
            conn.execute("drop role if exists anon")
            conn.execute("drop role if exists authenticated")
            conn.execute("drop role if exists service_role")
            conn.execute((root / "supabase/tests/local_auth_stub.sql").read_text())
            conn.execute((root / "supabase/migrations/20261126000000_init.sql").read_text())

    @staticmethod
    def job(**changes):
        return {
            "id": "greenhouse:acme:123", "company": "Acme", "title": "SWE Intern",
            "location": "Remote", "url": "https://boards.greenhouse.io/acme/jobs/123",
            "terms": ["Summer 2027"], "category": "Software", **changes,
        }

    def test_returns_only_new_ids_and_keeps_first_seen_stable(self):
        first = datetime(2026, 11, 25, tzinfo=timezone.utc)
        job = self.job()
        self.assertEqual(db.upsert_jobs([job], first), {job["id"]})
        self.assertEqual(db.upsert_jobs([job], first + timedelta(minutes=10)), set())

        changed = self.job(title="Software Engineering Intern", location="Austin")
        self.assertEqual(db.upsert_jobs([changed], first + timedelta(minutes=20)), set())
        with psycopg.connect(TEST_URL) as conn:
            row = conn.execute(
                "select first_seen, last_seen, title, location from public.jobs where id = %s",
                (job["id"],),
            ).fetchone()
        self.assertEqual(row, (first, first + timedelta(minutes=20),
                               "Software Engineering Intern", "Austin"))

    def test_duplicate_ids_use_the_last_job_record(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        first = self.job(title="First copy")
        last = self.job(title="Last copy", location="New York")
        self.assertEqual(db.upsert_jobs([first, last], now), {first["id"]})
        with psycopg.connect(TEST_URL) as conn:
            row = conn.execute(
                "select title, location from public.jobs where id = %s", (first["id"],)
            ).fetchone()
        self.assertEqual(row, ("Last copy", "New York"))

    def test_jobs_are_written_in_batches_without_losing_inserted_ids(self):
        jobs = [
            self.job(id=f"greenhouse:acme:{index}",
                     url=f"https://boards.greenhouse.io/acme/jobs/{index}")
            for index in range(1001)
        ]
        ids = {job["id"] for job in jobs}
        self.assertEqual(db.upsert_jobs(jobs, datetime(2026, 11, 25, tzinfo=timezone.utc)), ids)
        with psycopg.connect(TEST_URL) as conn:
            count = conn.execute("select count(*) from public.jobs").fetchone()[0]
        self.assertEqual(count, 1001)

    def test_last_seen_only_advances_after_one_hour_when_fields_are_unchanged(self):
        first = datetime(2026, 11, 25, tzinfo=timezone.utc)
        job = self.job()
        db.upsert_jobs([job], first)
        db.upsert_jobs([job], first + timedelta(minutes=59))
        with psycopg.connect(TEST_URL) as conn:
            recent = conn.execute("select last_seen from public.jobs where id = %s",
                                  (job["id"],)).fetchone()[0]
        self.assertEqual(recent, first)

        db.upsert_jobs([job], first + timedelta(hours=1, seconds=1))
        with psycopg.connect(TEST_URL) as conn:
            last_seen = conn.execute(
                "select first_seen, last_seen from public.jobs where id = %s", (job["id"],)
            ).fetchone()
        self.assertEqual(last_seen, (first, first + timedelta(hours=1, seconds=1)))

    def test_batched_board_closures_and_query_count(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        boards = [f"greenhouse:b{i}" for i in range(283)]
        workday = "workday:tenant"
        jobs = [self.job(id=source + ":1") for source in boards + [workday]]
        jobs += [self.job(id="greenhouse:excluded:1"),
                 self.job(id="greenhouse:b0:seen")]
        db.upsert_jobs(jobs, now - timedelta(days=2))
        db.close_missing_jobs(boards, set(), now - timedelta(days=1))
        # A newer checkpoint for b1 blocks this older scan; b2 reappears.
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("update public.state_docs set value = %s where name = %s",
                         (db.Jsonb({"checked_at": (now + timedelta(hours=1)).timestamp(),
                                    "missing": {}}), "missing-board:" + boards[1]))
        db.upsert_jobs([jobs[2]], now - timedelta(hours=1))

        class CountedConnection:
            def __init__(self):
                self.conn = db_connect()
                self.calls = 0
            def __enter__(self):
                self.conn.__enter__()
                return self
            def __exit__(self, *args):
                return self.conn.__exit__(*args)
            def execute(self, *args):
                self.calls += 1
                return self.conn.execute(*args)

        db_connect = db.connect
        counted = CountedConnection()
        with patch.object(db, "connect", return_value=counted):
            db.close_missing_jobs(boards + [workday, boards[0]],
                                  {"greenhouse:b0:seen"}, now)
        self.assertLessEqual(counted.calls, 8)
        with psycopg.connect(TEST_URL) as conn:
            rows = dict(conn.execute("select id, closed_at from public.jobs"))
        self.assertEqual(rows["greenhouse:b0:1"], now)
        self.assertIsNone(rows["greenhouse:b1:1"])
        self.assertIsNone(rows["greenhouse:b2:1"])
        self.assertIsNone(rows["greenhouse:b0:seen"])
        self.assertIsNone(rows["greenhouse:excluded:1"])
        self.assertEqual(rows[workday + ":1"], now)

    def test_close_missing_is_scoped_to_successful_boards(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        db.upsert_jobs([
            self.job(),
            self.job(id="greenhouse:other:2", company="Other"),
            self.job(id="simplify:3", source="simplify", company="FeedCo"),
            self.job(id="greenhouse:acme:4", title="Still open"),
        ], now)
        db.close_missing_jobs({"greenhouse:acme"}, {"greenhouse:acme:4"}, now)
        with psycopg.connect(TEST_URL) as conn:
            self.assertIsNone(conn.execute("select closed_at from public.jobs where id = %s",
                                           ("greenhouse:acme:123",)).fetchone()[0])
        db.close_missing_jobs({"greenhouse:acme"}, {"greenhouse:acme:4"}, now + timedelta(hours=24))
        with psycopg.connect(TEST_URL) as conn:
            rows = dict(conn.execute("select id, closed_at from public.jobs").fetchall())
        self.assertEqual(rows["greenhouse:acme:123"], now + timedelta(hours=24))
        self.assertIsNone(rows["greenhouse:other:2"])
        self.assertIsNone(rows["simplify:3"])
        self.assertIsNone(rows["greenhouse:acme:4"])

    def test_board_reappearance_resets_grace_and_failed_fetch_cannot_confirm(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        job = self.job()
        db.upsert_jobs([job], now)
        source = {"greenhouse:acme"}
        db.close_missing_jobs(source, set(), now)
        db.close_missing_jobs(source, {job["id"]}, now + timedelta(hours=20))
        db.close_missing_jobs(source, set(), now + timedelta(hours=25))
        db.close_missing_jobs(set(), set(), now + timedelta(hours=51))
        with psycopg.connect(TEST_URL) as conn:
            self.assertIsNone(conn.execute("select closed_at from public.jobs where id = %s", (job["id"],)).fetchone()[0])
        db.close_missing_jobs(source, set(), now + timedelta(hours=52))
        with psycopg.connect(TEST_URL) as conn:
            self.assertEqual(conn.execute("select closed_at from public.jobs where id = %s", (job["id"],)).fetchone()[0], now + timedelta(hours=52))

    def test_successful_feed_closes_missing_and_guards_large_drops(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        jobs = [self.job(id=f"simplify:{i}", source="simplify") for i in range(4)]
        db.upsert_jobs(jobs, now)
        db.close_missing_feed_jobs({"simplify": {"simplify:0"}}, now)
        with psycopg.connect(TEST_URL) as conn:
            self.assertEqual(conn.execute("select count(*) from public.jobs where closed_at is not null").fetchone()[0], 0)
        db.close_missing_feed_jobs({"simplify": set()}, now)
        with psycopg.connect(TEST_URL) as conn:
            self.assertEqual(conn.execute("select count(*) from public.jobs where closed_at is not null").fetchone()[0], 0)
        partial = {"simplify": {"simplify:0", "simplify:1"}}
        db.close_missing_feed_jobs(partial, now)
        db.close_missing_feed_jobs(partial, now + timedelta(hours=23, minutes=59))
        with psycopg.connect(TEST_URL) as conn:
            self.assertEqual(conn.execute("select count(*) from public.jobs where closed_at is not null").fetchone()[0], 0)
        db.close_missing_feed_jobs(partial, now + timedelta(hours=24))
        with psycopg.connect(TEST_URL) as conn:
            closed = {row[0] for row in conn.execute("select id from public.jobs where closed_at is not null")}
        self.assertEqual(closed, {"simplify:2", "simplify:3"})

    def test_reappearance_resets_grace_and_failed_fetch_cannot_confirm(self):
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        ids = {"vanshb03:1", "vanshb03:2"}
        db.upsert_jobs([self.job(id=i, source="vanshb03") for i in ids], now)
        partial = {"vanshb03": {"vanshb03:1"}}
        db.close_missing_feed_jobs(partial, now)
        db.close_missing_feed_jobs({"vanshb03": ids}, now + timedelta(hours=20))
        db.close_missing_feed_jobs(partial, now + timedelta(hours=25))
        db.close_missing_feed_jobs({}, now + timedelta(hours=51))
        with psycopg.connect(TEST_URL) as conn:
            self.assertIsNone(conn.execute("select closed_at from public.jobs where id='vanshb03:2'").fetchone()[0])
        db.close_missing_feed_jobs(partial, now + timedelta(hours=52))
        with psycopg.connect(TEST_URL) as conn:
            self.assertIsNotNone(conn.execute("select closed_at from public.jobs where id='vanshb03:2'").fetchone()[0])

    def test_raw_presence_keeps_old_and_filtered_jobs_and_only_closes_explicit_inactive_immediately(self):
        import time
        import watcher
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        ids = ("old", "filtered", "removed", "inactive")
        db.upsert_jobs([self.job(id=f"simplify:{i}", source="simplify") for i in ids], now)
        raw = [
            {"id": "old", "active": True, "date_posted": time.time() - 30 * 86400},
            {"id": "filtered", "active": True, "title": "Marketing", "date_posted": time.time()},
            {"id": "inactive", "active": False},
        ]
        cfg = {"simplify": {"enabled": True, "url": "feed", "max_age_days": 14},
               "include_keywords": ["software"]}
        def fetch(*args, **kwargs):
            watcher.SOURCE_HEALTH["feed"] = {"ok": True}
            return raw
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)
        with patch.object(watcher, "source_items", side_effect=fetch):
            result = watcher.discover(cfg)
        self.assertEqual(result, [])
        db.close_missing_feed_jobs(result.feed_present_ids, now, result.feed_inactive_ids)
        with psycopg.connect(TEST_URL) as conn:
            closed = {row[0] for row in conn.execute("select id from public.jobs where closed_at is not null")}
        self.assertEqual(closed, {"simplify:inactive"})

    def test_default_top_company_sync_replaces_table(self):
        db.sync_default_top_companies({
            "companies": [{"name": "Acme"}, {"name": "Beta"}],
            "simplify": {"company_keywords": ["Gamma", "Acme"]},
        })
        db.sync_default_top_companies({
            "companies": [{"name": "NewCo"}], "simplify": {"company_keywords": ["FeedCo"]},
        })
        with psycopg.connect(TEST_URL) as conn:
            names = {row[0] for row in conn.execute(
                "select name from public.default_top_companies"
            ).fetchall()}
        self.assertEqual(names, {"NewCo", "FeedCo"})

    def test_shortlink_cache_round_trip_keeps_health_separate(self):
        cache = {"links": {"1Im": {"url": "https://jobs.example/posting/123"},
                           "failed": {"retry_at": 12345}}, "retry_at": 54321}
        self.assertEqual(state_db.load_shortlinks(), {})
        state_db.save_health({"matching_jobs": 12})
        state_db.save_shortlinks(cache)
        self.assertEqual(state_db.load_shortlinks(), cache)
        self.assertEqual(state_db.load_health(), {"matching_jobs": 12})

    def test_backfill_updates_identity_without_reopening_or_redating_jobs(self):
        now = datetime.now(timezone.utc)
        recent = self.job(id="vanshb03:recent", source="vanshb03",
                          url="https://go.vansh.nyc/1Im")
        closed = self.job(id="vanshb03:closed", source="vanshb03",
                          url="https://go.vansh.nyc/2Im")
        old = self.job(id="vanshb03:old", source="vanshb03", url="https://go.vansh.nyc/old")
        other = self.job(id="simplify:other", source="simplify", url="https://go.vansh.nyc/other")
        db.upsert_jobs([recent, closed, other], now - timedelta(days=1))
        db.upsert_jobs([old], now - timedelta(days=46))
        with psycopg.connect(TEST_URL) as conn:
            conn.execute("update public.jobs set closed_at = %s where id = %s", (now, closed["id"]))
            before = conn.execute("select id, first_seen, last_seen, closed_at from public.jobs order by id").fetchall()
        jobs = db.load_unresolved_vansh_jobs(now)
        self.assertEqual({j["id"] for j in jobs}, {recent["id"], closed["id"]})
        originals = {j["id"]: j["url"] for j in jobs}
        for j in jobs:
            j["url"] = "https://boards.greenhouse.io/acme/jobs/123"
        db.update_resolved_job_urls(jobs, originals)
        with psycopg.connect(TEST_URL) as conn:
            after = conn.execute("select id, first_seen, last_seen, closed_at from public.jobs order by id").fetchall()
            updated = conn.execute("select identity, url from public.jobs where id = %s", (recent["id"],)).fetchone()
        self.assertEqual(after, before)
        self.assertEqual(updated, ("greenhouse:123", "https://boards.greenhouse.io/acme/jobs/123"))
        self.assertEqual(db.load_unresolved_vansh_jobs(now), [])

    def test_health_value_round_trip(self):
        health = {
            "last_completed_scan": 1795564800.0,
            "matching_jobs": 18,
            "new_jobs": 2,
            "successful_sources": 1,
            "failed_sources": 1,
            "stale_failed_sources": 0,
            "sources": {"https://example.invalid": {"ok": False, "error": "Timeout"}},
        }
        self.assertEqual(state_db.load_health(), {})
        state_db.save_health(health)
        self.assertEqual(state_db.load_health(), health)


@unittest.skipUnless(TEST_URL, "set TEST_DATABASE_URL to run Postgres tests")
class WorkdayResultsDatabaseTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("drop schema if exists public cascade")
            conn.execute("create schema public")
            conn.execute("drop schema if exists auth cascade")
            conn.execute("drop role if exists anon")
            conn.execute("drop role if exists authenticated")
            conn.execute("drop role if exists service_role")
            conn.execute((root / "supabase/tests/local_auth_stub.sql").read_text())
            for name in ("20261126000000_init.sql", "20261129000000_workday_results.sql"):
                conn.execute((root / "supabase/migrations" / name).read_text())

    def results(self):
        board = "nvidia/NVIDIAExternalCareerSite/wd5"
        path = "/job/US-CA-Santa-Clara/Software-Intern_JR1"
        return board, {"schema": 1, "fetched_at": datetime.now(timezone.utc).isoformat(), "boards": {board: {
            "ok": True, "error": None, "jobs": [{
                "id": f"workday:{board}:{path}", "title": "Software Intern", "location": "Santa Clara, CA",
                "url": f"https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite{path}",
                "posted_date": None}]}}}

    def test_round_trip_and_freshness(self):
        import workday_results
        board, data = self.results()
        workday_results.write_results_db(TEST_URL, data)
        self.assertEqual(workday_results.read_results_db(TEST_URL, [board])["boards"][board]["jobs"][0]["title"],
                         "Software Intern")
        with self.assertRaises(ValueError):
            workday_results.read_results_db(TEST_URL, [board], now=datetime.now(timezone.utc) + timedelta(hours=4))

    def test_laptop_role_can_only_touch_workday_results(self):
        board, data = self.results()
        with psycopg.connect(TEST_URL, autocommit=True) as conn:
            conn.execute("set role workday_laptop")
            conn.execute("insert into public.workday_results (id, fetched_at, data) values (1, now(), '{}')")
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                conn.execute("select count(*) from public.jobs")
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                conn.execute("select count(*) from public.state_docs")
            with self.assertRaises(psycopg.Error):
                conn.execute("delete from public.workday_results")
