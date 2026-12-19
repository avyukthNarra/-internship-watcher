from contextlib import contextmanager, redirect_stderr
from io import StringIO
import json
import unittest
from unittest.mock import MagicMock, patch

import psycopg

import pipeline
import watcher
import db


class FeedClosureEligibilityTests(unittest.TestCase):
    def test_jobright_missing_waits_thirty_days_by_default_and_reappearance_resets(self):
        from datetime import datetime, timezone
        from unittest.mock import MagicMock
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        conn = MagicMock()
        conn.__enter__.return_value = conn
        def run(stamp, state, present):
            conn.reset_mock()
            conn.execute.side_effect = [None, MagicMock(fetchone=lambda: (state,)),
                [("jobright:old", now)], None, None, None]
            with patch.object(db, "connect", return_value=conn):
                db.close_missing_feed_jobs({"jobright": present}, stamp)
            return [c for c in conn.execute.call_args_list if "set closed_at" in c.args[0]]
        self.assertEqual(run(now.timestamp(), {}, {"jobright:current"}), [])
        self.assertEqual(run(now.timestamp() + 29 * 86400, {"missing": {"jobright:old": now.timestamp()}}, {"jobright:current"}), [])
        self.assertEqual(len(run(now.timestamp() + 30 * 86400, {"missing": {"jobright:old": now.timestamp()}}, {"jobright:current"})), 1)
        self.assertEqual(run(now.timestamp() + 31 * 86400, {"missing": {"jobright:old": now.timestamp()}}, {"jobright:old"}), [])
        checkpoint = conn.execute.call_args_list[-1].args[1][0].obj
        self.assertEqual(checkpoint["missing"], {})
        with patch.object(db, "connect") as connect:
            db.close_missing_feed_jobs({}, now)
            db.close_missing_feed_jobs({"jobright": set()}, now)
            connect.return_value.__enter__.return_value.execute.assert_not_called()

    def test_inactive_ids_count_toward_coverage_including_all_inactive(self):
        from datetime import datetime, timezone
        from unittest.mock import MagicMock
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        ids = {f"simplify:{i}" for i in range(100)}
        for active in (set(list(sorted(ids))[:40]), set()):
            inactive = ids - active
            conn = MagicMock()
            conn.__enter__.return_value = conn
            conn.execute.side_effect = [None, MagicMock(fetchone=lambda: ({},)),
                                        [(job_id, now) for job_id in ids], None, None, None]
            with patch.object(db, "connect", return_value=conn):
                db.close_missing_feed_jobs({"simplify": active}, now, {"simplify": inactive})
            updates = [c for c in conn.execute.call_args_list if "set closed_at" in c.args[0]]
            self.assertEqual(len(updates), 1)
            self.assertEqual(set(updates[0].args[1][2]), inactive)

    def test_refresh_only_present_nonexcluded_rows_after_coverage_check(self):
        from datetime import datetime, timezone, timedelta
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        old = now - timedelta(days=46)
        for source, present, excluded, expected in (
            ('jobright', {'jobright:present', 'jobright:excluded'}, {'jobright:excluded'}, {'jobright:present'}),
            ('simplify', {'simplify:present'}, set(), None),
        ):
            with self.subTest(source=source):
                conn = MagicMock()
                def execute(sql, params=()):
                    if 'select value from public.state_docs' in sql:
                        return MagicMock(fetchone=lambda: ({},))
                    if 'select id, last_seen' in sql:
                        return [(f'{source}:{name}', old) for name in ('present', 'excluded', 'missing', 'other')]
                    return MagicMock()
                conn.execute.side_effect = execute
                db.close_missing_feed_jobs({source: present}, now,
                    title_excluded_ids={source: excluded}, conn=conn)
                updates = [c for c in conn.execute.call_args_list if 'set last_seen' in c.args[0]]
                if expected is None:
                    self.assertEqual(updates, [])
                else:
                    self.assertEqual(len(updates), 1)
                    sql, params = updates[0].args
                    self.assertIn("interval '1 hour'", sql)
                    self.assertIn('closed_at is null', sql)
                    self.assertIn(source, params)
                    self.assertIn(now, params)
                    self.assertTrue(any(set(v) == expected for v in params if isinstance(v, (list, set))))

    def test_partial_jobright_repo_cannot_supply_closure_snapshot(self):
        cfg = {"jobright": {"repos": ["one", "two"]}}
        def rows(n):
            return "\n".join(f"| **[Acme](https://acme.test)** | **[Intern](https://jobright.ai/jobs/info/{i:024x})** | Remote | x | Dec 01 |" for i in range(n))
        with patch.object(watcher, "get_text", side_effect=[rows(100), rows(99)]):
            self.assertIsNone(watcher.fetch_jobright(cfg).present_ids)


class FeedClosingPipelineTests(unittest.TestCase):
    def test_successful_feed_snapshots_are_passed_for_closing(self):
        jobs = [
            {"id": "simplify:kept", "feed": "simplify"},
            {"id": "vanshb03:kept", "feed": "vanshb03"},
        ]
        scans = [watcher.DiscoveredJobs(jobs, {}, {"simplify", "vanshb03"}),
                 watcher.DiscoveredJobs(jobs[1:], {}, {"simplify"})]
        scans[0].feed_present_ids = {"simplify": {"simplify:kept", "simplify:filtered"},
                                     "vanshb03": {"vanshb03:kept"}}
        scans[0].feed_inactive_ids = {"simplify": {"simplify:closed"}}
        scans[1].feed_present_ids = {"simplify": {"simplify:filtered"}}
        cfg = {"companies": [], "simplify": {"enabled": True}, "jobright": {"missing_grace_days": 21}}
        with patch.object(pipeline.CONFIG_PATH.__class__, "read_text", return_value=json.dumps(cfg)), \
             patch.object(watcher, "validate_config"), \
             patch.object(watcher, "discover", side_effect=scans), \
             patch.object(pipeline.state_db, "load_health", return_value={}), \
             patch.object(pipeline.state_db, "save_health"), \
             patch.object(pipeline.db, "sync_default_top_companies"), \
             patch.object(pipeline.db, "connect"), \
             patch.object(pipeline.db, 'refresh_feed_snapshot'), \
             patch.object(pipeline.db, "upsert_jobs", return_value=set()), \
             patch.object(pipeline.db, "close_missing_jobs"), \
             patch.object(pipeline.db, "close_missing_feed_jobs", create=True) as close:
            pipeline.main()
            pipeline.main()
        self.assertEqual(close.call_args_list[0].args[0], {"simplify": {"simplify:kept", "simplify:filtered"},
                                                        "vanshb03": {"vanshb03:kept"}})
        self.assertEqual(close.call_args_list[0].args[2], scans[0].feed_inactive_ids)
        self.assertEqual(close.call_args_list[0].kwargs["jobright_missing_grace_days"], 21)
        self.assertEqual(close.call_args_list[1].args[0], {"simplify": {"simplify:filtered"}})


class RawFeedPresenceTests(unittest.TestCase):
    def setUp(self):
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)

    def test_bad_url_and_terms_are_quarantined_while_other_sources_sync(self):
        import time
        cfg = {"companies": [], "terms": ["Summer 2027"],
               "simplify": {"enabled": True, "url": "feed"},
               "vanshb03": {"enabled": True, "url": "other"}}
        def row(i, **fields):
            return {"id": i, "active": True, "date_posted": time.time(),
                    "company_name": "Acme", "title": "Software Intern", "locations": ["Remote"],
                    "url": "https://example.com/" + i, "terms": ["Summer 2027"], **fields}
        raw = [row("badurl", url="https://[broken"), row("badterms", terms=[2027]), row("good")]
        def get(url, **kwargs):
            return unittest.mock.Mock(status_code=200, headers={}, json=lambda: raw if url == "feed" else [])
        with patch.object(watcher.requests, "get", side_effect=get):
            result = watcher.discover(cfg)
        self.assertEqual({j["id"] for j in result}, {"simplify:good"})
        self.assertEqual(result.feed_present_ids["simplify"], {"simplify:badurl", "simplify:badterms", "simplify:good"})
        self.assertIn("vanshb03", result.feeds)

    def test_simplify_raw_presence_ignores_filters_and_excludes_inactive(self):
        import time
        cfg = {"companies": [], "include_keywords": ["software"], "terms": ["Summer 2027"],
               "simplify": {"enabled": True, "url": "feed", "max_age_days": 14,
                            "company_keywords": ["Acme"]}}
        def listing(job_id, **fields):
            return {"id": job_id, "active": True, "is_visible": True,
                    "date_posted": time.time(), "company_name": "Acme", "title": "Software Intern",
                    "locations": ["Austin, TX"], "url": "https://example.com/" + job_id,
                    "terms": ["Summer 2027"], **fields}
        raw = [listing("old", date_posted=time.time() - 30 * 86400),
               listing("keyword", title="Hardware Intern"),
               listing("terms", terms=["Fall 2028"]),
               listing("company", company_name="Other"),
               listing("keep"), listing("inactive", active=False),
               listing("hidden", is_visible=False)]
        response = unittest.mock.Mock(status_code=200, headers={}, json=lambda: raw)
        with patch.object(watcher.requests, "get", return_value=response):
            result = watcher.discover(cfg)
        self.assertEqual({j["id"] for j in result}, {"simplify:keep"})
        self.assertEqual(result.feed_present_ids["simplify"],
                         {"simplify:old", "simplify:keyword", "simplify:terms",
                          "simplify:company", "simplify:keep", "simplify:hidden"})
        self.assertEqual(result.feed_inactive_ids["simplify"], {"simplify:inactive"})
        self.assertNotIn("simplify:removed", result.feed_present_ids["simplify"])
        self.assertNotIn("simplify:inactive", result.feed_present_ids["simplify"])

    def test_invalid_status_blocks_closure_and_duplicate_active_wins(self):
        live = {"id": "a", "active": True}
        for bad in ({"id": "b"}, {"id": "b", "active": "false"}, {"id": "", "active": False}):
            self.assertEqual(watcher._feed_status_ids([live, bad], "simplify"), (None, None))
        self.assertEqual(watcher._feed_status_ids([live, {"id": "a", "active": False}], "simplify"),
                         ({"simplify:a"}, set()))

    def test_simplify_not_modified_has_no_raw_snapshot(self):
        cfg = {"simplify": {"enabled": True, "url": "feed"}}
        def fetch(*args, **kwargs):
            watcher.SOURCE_HEALTH["feed"] = {"ok": True}
            return watcher.NOT_MODIFIED
        with patch.object(watcher, "source_items", side_effect=fetch):
            result = watcher.discover(cfg)
        self.assertNotIn("simplify", result.feed_present_ids)

    def test_unparseable_jobright_listing_invalidates_raw_snapshot(self):
        cfg = {"simplify": {"enabled": False}, "jobright": {"enabled": True, "repos": ["r"]}}
        valid = "| **[Acme](https://acme.example)** | **[SWE Intern](https://jobright.ai/jobs/info/abc123)** | Austin, TX | x | Jan 01 |"
        def fetch(url):
            watcher.SOURCE_HEALTH[url] = {"ok": True}
            return valid + "\n| malformed https://jobright.ai/jobs/info/def456 |"
        with patch.object(watcher, "get_text", side_effect=fetch):
            result = watcher.discover(cfg)
        self.assertNotIn("jobright", result.feed_present_ids)

    def test_other_feeds_capture_raw_ids_before_age_filters(self):
        from datetime import datetime, timedelta, timezone
        import time
        old = {"id": "old", "active": True, "date_posted": time.time() - 30 * 86400}
        cfg = {"simplify": {"enabled": False}, "vanshb03": {"enabled": True, "url": "v"},
               "jobright": {"enabled": True, "repos": ["r"], "max_age_days": 7}}
        date = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%b %d")
        row = "| **[Acme](https://acme.example)** | **[SWE Intern](https://jobright.ai/jobs/info/abc123)** | Austin, TX | x | " + date + " |"
        def fetch_v(*args, **kwargs):
            watcher.SOURCE_HEALTH["v"] = {"ok": True}
            return [old]
        def fetch_j(url):
            watcher.SOURCE_HEALTH[url] = {"ok": True}
            return row
        with patch.object(watcher, "source_items", side_effect=fetch_v), patch.object(watcher, "get_text", side_effect=fetch_j), \
             patch.object(watcher, "JOBRIGHT_MIN_ROWS_PER_REPO", 1):
            result = watcher.discover(cfg)
        self.assertEqual(result.feed_present_ids, {"vanshb03": {"vanshb03:old"}, "jobright": {"jobright:abc123"}})

class FeedSnapshotTests(unittest.TestCase):
    def test_jobright_closure_database_error_does_not_abort_upsert(self):
        with self.pipeline_calls() as calls, redirect_stderr(StringIO()) as stderr:
            scan = watcher.discover.return_value
            scan.feed_present_ids = {"jobright": set()}
            scan.jobright_checks = {"jobright:abc": "removed"}
            with patch.object(pipeline.db, "close_confirmed_jobright_jobs",
                              side_effect=psycopg.OperationalError("failed")):
                self.assertEqual(pipeline.main(), 0)
            calls.upsert.assert_called_once()
            connection = calls.transaction.return_value.__enter__.return_value
            connection.transaction.assert_called_once()
            self.assertEqual(len(stderr.getvalue().splitlines()), 1)

    def test_jobright_closure_error_that_aborts_the_transaction_fails_the_run(self):
        # A failed SAVEPOINT or ROLLBACK TO leaves the outer transaction aborted;
        # its COMMIT would silently roll back earlier closures, so fail instead.
        with self.pipeline_calls() as calls, redirect_stderr(StringIO()):
            scan = watcher.discover.return_value
            scan.feed_present_ids = {"jobright": set()}
            scan.jobright_checks = {"jobright:abc": "removed"}
            connection = calls.transaction.return_value.__enter__.return_value
            connection.info.transaction_status = psycopg.pq.TransactionStatus.INERROR
            with patch.object(pipeline.db, "close_confirmed_jobright_jobs",
                              side_effect=psycopg.OperationalError("savepoint failed")):
                self.assertEqual(pipeline.main(), 1)
            calls.upsert.assert_not_called()

    def test_default_config_uses_30_day_dedup_window(self):
        from pathlib import Path
        self.assertEqual(json.loads(Path("config.json").read_text())["dedup_days"], 30)

    @contextmanager
    def pipeline_calls(self, cfg=None):
        if cfg is None:
            cfg = {"companies": []}
        scan = watcher.DiscoveredJobs([], {}, set())
        scan.workday_checks = {"workday:board:job": "removed"}
        scan.workday_checked_at = 1
        calls = MagicMock()
        with patch.object(pipeline.CONFIG_PATH.__class__, "read_text", return_value=json.dumps(cfg)), \
             patch.object(watcher, "validate_config"), patch.object(watcher, "discover", return_value=scan), \
             patch.object(pipeline.state_db, "load_health", return_value={}), patch.object(pipeline.state_db, "save_health"), \
             patch.object(pipeline.db, "sync_default_top_companies", calls.companies), \
             patch.object(pipeline.db, "connect", calls.transaction), \
             patch.object(pipeline.db, "upsert_jobs", calls.upsert), \
             patch.object(pipeline.db, "close_missing_feed_jobs", calls.feed), \
             patch.object(pipeline.db, "close_missing_jobs", calls.board), \
             patch.object(pipeline.db, "close_confirmed_workday_jobs", calls.workday), \
             patch.object(pipeline.db, "refresh_feed_snapshot", calls.refresh), \
             patch.object(pipeline.db, "read_data_summary", return_value={"open_jobs": 0}), \
             patch.object(pipeline, "publish_monitor_health", return_value=True):
            calls.upsert.return_value = set()
            yield calls

    def test_feed_closure_and_upsert_share_a_transaction_before_board_closures_and_refresh(self):
        with self.pipeline_calls() as calls:
            self.assertEqual(pipeline.main(), 0)
            self.assertEqual([call[0] for call in calls.mock_calls],
                             ["companies", "transaction", "transaction().__enter__", "feed", "upsert",
                              "transaction().__exit__", "board", "workday", "refresh"])
            connection = calls.transaction.return_value.__enter__.return_value
            self.assertIs(calls.feed.call_args.kwargs["conn"], connection)
            self.assertIs(calls.upsert.call_args.kwargs["conn"], connection)

    def test_refresh_failure_fails_the_sync(self):
        with self.pipeline_calls() as calls, redirect_stderr(StringIO()) as stderr:
            calls.refresh.side_effect = RuntimeError("refresh failed")
            self.assertEqual(pipeline.main(), 1)
            self.assertIn("refresh failed", stderr.getvalue())

    def test_refresh_attempted_after_first_or_later_write_fails(self):
        for write in ("companies", "workday"):
            with self.subTest(write=write), self.pipeline_calls() as calls, redirect_stderr(StringIO()) as stderr:
                getattr(calls, write).side_effect = RuntimeError("write failed")
                calls.refresh.side_effect = RuntimeError("refresh failed")
                self.assertEqual(pipeline.main(), 1)
                calls.refresh.assert_called_once_with()
                self.assertIn("write failed", stderr.getvalue())
                self.assertIn("refresh failed", stderr.getvalue())

    def test_failed_read_before_first_write_skips_refresh(self):
        with self.pipeline_calls({"companies": [], "vanshb03": {"enabled": True}}) as calls, \
             patch.object(pipeline.state_db, "load_shortlinks", side_effect=RuntimeError("read failed")), \
             redirect_stderr(StringIO()) as stderr:
            self.assertEqual(pipeline.main(), 1)
            calls.refresh.assert_not_called()
            self.assertIn("read failed", stderr.getvalue())
