"""Capped-board regressions: a missing listing is not evidence of removal."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import psycopg

import pipeline
import watcher
import workday_fetch
import workday_results

BOARD = 'nvidia/NVIDIAExternalCareerSite/wd5'
JOB_ID = f'workday:{BOARD}:/job/US-CA/Intern_JR1'
CFG = {'workday_source': 'laptop', 'companies': [
    {'name': 'NVIDIA', 'ats': 'workday', 'tenant': 'nvidia',
     'site': 'NVIDIAExternalCareerSite', 'host': 'wd5', 'max_pages': 1}],
    'simplify': {'enabled': False}, 'vanshb03': {'enabled': False},
    'jobright': {'enabled': False}}


def response(code, body, **headers):
    return Mock(status_code=code, headers={'Content-Type': 'application/json', **headers},
                json=lambda: body)


class DetailClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get('PANE_SCRATCH_DIR'))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)
        self.addCleanup(setattr, watcher, 'WORKDAY_RESULTS_LOADER', None)

    def collect(self, detail):
        listing = response(200, {'total': 21, 'jobPostings': [
            {'externalPath': f'/job/US-CA/Intern_{i}', 'title': 'Intern',
             'locationsText': 'USA'} for i in range(20)]})
        with patch.object(watcher.requests, 'post', return_value=listing), \
             patch.object(watcher.requests, 'get', side_effect=detail if isinstance(detail, Exception) else None,
                          return_value=detail) as get, \
             patch.object(workday_fetch, 'read_check_candidates_db', create=True,
                          return_value=[(BOARD, JOB_ID)]), \
             patch.object(workday_fetch.time, 'sleep'):
            data = workday_fetch.collect(CFG, database_url='unused',
                backoff_path=self.root / 'backoff.json', check_path=self.root / 'checks.json')
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0],
            'https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/job/US-CA/Intern_JR1')
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        workday_results.validate_results(data, [BOARD])
        return data

    def run_pipeline(self, data):
        open_ids = {JOB_ID}
        def close_confirmed(ids, seen, now, checked_at):
            self.assertIsInstance(checked_at, datetime)
            self.assertEqual(checked_at.tzinfo, timezone.utc)
            open_ids.difference_update(set(ids) - set(seen))
        with patch.object(pipeline.CONFIG_PATH.__class__, 'read_text', return_value=json.dumps(CFG)), \
             patch.object(pipeline.state_db, 'load_health', return_value={}), \
             patch.object(pipeline.state_db, 'save_health'), \
             patch.object(pipeline.db, 'sync_default_top_companies'), \
             patch.object(pipeline.db, 'connect'), \
             patch.object(pipeline.db, 'refresh_feed_snapshot'), \
             patch.object(pipeline.db, 'upsert_jobs', return_value=set()), \
             patch.object(pipeline.db, 'close_missing_jobs') as close, \
             patch.object(pipeline.db, 'close_confirmed_workday_jobs', create=True, side_effect=close_confirmed), \
             patch.object(workday_results, 'read_results_db',
                          side_effect=lambda url, boards: workday_results.check_fresh(data, boards)), \
             patch.dict(os.environ, {'DATABASE_URL': 'unused'}), \
             patch.object(watcher.requests, 'get') as get:
            self.assertEqual(pipeline.main(), 0)
        self.assertNotIn(f'workday:{BOARD}', close.call_args.args[0])
        get.assert_not_called()  # only the laptop may probe details
        return open_ids

    def test_removed_job_on_capped_board_gets_closed(self):
        for code, body in ((403, {'errorCode': 'S22', 'httpStatus': 403, 'message': 'permission denied'}),
                           (404, {'errorCode': 'S21', 'httpStatus': 404, 'message': 'not found'})):
            with self.subTest(code=code):
                data = self.collect(response(code, body))
                self.assertEqual(data['boards'][BOARD]['checks'][JOB_ID], 'removed')
                self.assertNotIn(JOB_ID, self.run_pipeline(data))

    def test_live_job_past_cap_is_not_closed(self):
        data = self.collect(response(200, {'jobPostingInfo': {'id': 'public-id', 'title': 'Intern'}}))
        self.assertEqual(data['boards'][BOARD]['checks'][JOB_ID], 'live')
        self.assertIn(JOB_ID, self.run_pipeline(data))

    def test_429_or_error_never_closes(self):
        cases = [response(429, {}, **{'Retry-After': '3600'}),
                 response(503, {}), watcher.requests.Timeout(),
                 response(403, {}, Server='cloudflare', **{'Content-Type': 'text/html'}),
                 response(403, {'message': 'access denied'}),
                 response(200, {}), response(404, {}, **{'Content-Type': 'text/html'})]
        for detail in cases:
            with self.subTest(detail=detail):
                (self.root / 'backoff.json').unlink(missing_ok=True)
                data = self.collect(detail)
                self.assertEqual(data['boards'][BOARD]['checks'][JOB_ID], 'unknown')
                self.assertIn(JOB_ID, self.run_pipeline(data))

    def test_seen_job_wins_over_removed_check(self):
        data = self.collect(response(403, {'errorCode': 'S22', 'httpStatus': 403}))
        data['boards'][BOARD]['jobs'].append({
            'id': JOB_ID, 'title': 'Intern', 'location': 'USA', 'posted_date': None,
            'url': 'https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/US-CA/Intern_JR1'})
        self.assertIn(JOB_ID, self.run_pipeline(data))

    def test_stale_or_malformed_check_results_never_close(self):
        from datetime import timedelta
        for change in ('stale', 'wrong-board', 'failed-board', 'uncapped-board', 'unknown-status'):
            data = {'schema': 1, 'fetched_at': datetime.now(timezone.utc).isoformat(),
                    'boards': {BOARD: {'ok': True, 'error': None, 'jobs': [],
                                      'truncated': True, 'checks': {JOB_ID: 'removed'}}}}
            result = data['boards'][BOARD]
            if change == 'stale':
                data['fetched_at'] = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
            elif change == 'wrong-board':
                result['checks'] = {JOB_ID.replace('nvidia/', 'other/'): 'removed'}
            elif change == 'failed-board':
                result.update(ok=False, error='failed')
            elif change == 'uncapped-board':
                result['truncated'] = False
            else:
                result['checks'][JOB_ID] = 'closed'
            with self.subTest(change=change):
                self.assertIn(JOB_ID, self.run_pipeline(data))

    def test_rejects_oversized_checks_and_hostile_ids(self):
        data = {'schema': 1, 'fetched_at': datetime.now(timezone.utc).isoformat(),
                'boards': {BOARD: {'ok': True, 'error': None, 'jobs': [], 'truncated': True}}}
        data['boards'][BOARD]['checks'] = {f'{JOB_ID}{i}': 'removed' for i in range(51)}
        with self.assertRaises(ValueError):
            workday_results.validate_results(data, [BOARD])
        for path in ('https://evil.test', '/job/A/../B', '/job/A/%2e%2e/B',
                     '/job/A/%252e%252e', '/job/A/B?redirect=evil', '/job/A/B\n',
                     '/job/A/%2fB', '/job/A/B\\C'):
            data['boards'][BOARD]['checks'] = {f'workday:{BOARD}:{path}': 'removed'}
            with self.subTest(path=path), self.assertRaises(ValueError):
                workday_results.validate_results(data, [BOARD])


class DetailBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get('PANE_SCRATCH_DIR'))
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'checks.json'

    @staticmethod
    def boards():
        return {BOARD: {'ok': True, 'truncated': True, 'jobs': []}}

    def test_candidate_read_error_preserves_board_results(self):
        result = {'ok': True, 'error': None, 'jobs': [], 'truncated': True}
        with patch.object(workday_fetch, '_fetch_board', return_value=(BOARD, result, {})), \
             patch.object(workday_fetch, 'read_check_candidates_db', side_effect=psycopg.OperationalError), \
             patch.object(workday_fetch, 'probe_job') as probe:
            data = workday_fetch.collect(CFG, database_url='unused', check_path=self.path,
                                         backoff_path=self.path.with_name('backoff.json'))
        self.assertEqual(data['boards'][BOARD], result)
        self.assertNotIn('checks', data['boards'][BOARD])
        probe.assert_not_called()

    def test_serial_budget_and_persistent_cursor(self):
        import threading
        candidates = [(BOARD, f'{JOB_ID}{i:03}') for i in range(60)]
        with patch.object(workday_fetch, 'read_check_candidates_db', return_value=candidates) as read, \
             patch.object(workday_fetch, 'probe_job', return_value=('live', None)) as probe, \
             patch.object(workday_fetch.time, 'sleep') as sleep:
            boards = self.boards()
            workday_fetch.check_missing(boards, 'unused', self.path, False, threading.Event())
            self.assertEqual(probe.call_count, 50)
            self.assertEqual(len(boards[BOARD]['checks']), 50)
            self.assertEqual(sleep.call_count, 50)
            self.assertTrue(all(call.args == (1,) for call in sleep.call_args_list))
            self.assertEqual(json.loads(self.path.read_text()), {'cursor': candidates[49][1]})
            workday_fetch.check_missing(self.boards(), 'unused', self.path, True, threading.Event())
            self.assertEqual(read.call_args.args[-1], candidates[49][1])
            self.assertEqual(json.loads(self.path.read_text()), {'cursor': candidates[49][1]})

    def test_block_stops_probes_and_dry_run_does_not_write(self):
        import threading
        blocked = threading.Event()
        with patch.object(workday_fetch, 'read_check_candidates_db', return_value=[
                (BOARD, JOB_ID), (BOARD, JOB_ID + '2')]), \
             patch.object(workday_fetch, 'probe_job', return_value=('unknown', 9999)) as probe, \
             patch.object(workday_fetch.time, 'sleep'):
            boards = self.boards()
            self.assertEqual(workday_fetch.check_missing(boards, 'unused', self.path, True, blocked), 9999)
        probe.assert_called_once()
        self.assertTrue(blocked.is_set())
        self.assertEqual(boards[BOARD]['checks'], {JOB_ID: 'unknown'})
        self.assertFalse(self.path.exists())

    def test_no_checks_for_uncapped_failed_or_blocked_boards(self):
        import threading
        for result, blocked_value in (({'ok': True, 'truncated': False}, False),
                                       ({'ok': False, 'truncated': True}, False),
                                       ({'ok': True, 'truncated': True}, True)):
            event = threading.Event()
            if blocked_value:
                event.set()
            with patch.object(workday_fetch, 'read_check_candidates_db') as read:
                workday_fetch.check_missing({BOARD: {**result, 'jobs': []}}, 'unused', self.path, False, event)
            read.assert_not_called()

    def test_detail_block_enters_existing_backoff_and_honors_retry_after(self):
        board_result = {'ok': True, 'error': None, 'jobs': [], 'truncated': True}
        backoff = self.path.with_name('backoff.json')
        with patch.object(workday_fetch, '_fetch_board', return_value=(BOARD, board_result, {})), \
             patch.object(workday_fetch, 'read_check_candidates_db', return_value=[(BOARD, JOB_ID)]), \
             patch.object(watcher.requests, 'get', return_value=response(429, {}, **{'Retry-After': '7200'})) as get, \
             patch.object(workday_fetch.time, 'time', return_value=10000), \
             patch.object(workday_fetch.time, 'sleep'):
            workday_fetch.collect(CFG, database_url='unused', check_path=self.path, backoff_path=backoff)
            self.assertEqual(json.loads(backoff.read_text()), {'blocks': 1, 'retry_at': 17200})
            self.assertIsNone(workday_fetch.collect(CFG, database_url='unused', check_path=self.path, backoff_path=backoff))
            get.assert_called_once()

    def test_probe_handles_redirects_bad_json_and_retry_date(self):
        from email.utils import format_datetime
        for detail in (response(302, {}, Location='https://evil.test'),
                       response(200, []), response(404, {'errorCode': 'S22', 'httpStatus': 404}),
                       Mock(status_code=200, headers={'Content-Type': 'application/json'},
                            json=Mock(side_effect=ValueError))):
            with self.subTest(detail=detail), patch.object(watcher.requests, 'get', return_value=detail):
                self.assertEqual(workday_fetch.probe_job(BOARD, JOB_ID), ('unknown', None))
        for retry, expected in (('99999999', 31600), ('invalid', 10000),
                                 (format_datetime(datetime.fromtimestamp(12000, timezone.utc)), 12000)):
            with patch.object(watcher.requests, 'get', return_value=response(429, {}, **{'Retry-After': retry})), \
                 patch.object(workday_fetch.time, 'time', return_value=10000):
                self.assertEqual(workday_fetch.probe_job(BOARD, JOB_ID), ('unknown', expected))


class LaptopImportTests(unittest.TestCase):
    def test_collector_imports_without_psycopg(self):
        # --dry-run and --out must work on a machine without the database driver.
        import subprocess
        import sys
        code = ("import sys; sys.modules['psycopg'] = None; "
                "import workday_fetch; print('imported')")
        result = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('imported', result.stdout)
