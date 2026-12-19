import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import watcher
import workday_fetch
from job_feeds import board_url
from source_health import (LAPTOP_RESULTS_ALERT_AFTER, build_health,
                           health_exit_code, health_summary)
from workday_results import check_fresh, validate_results

BOARD = 'nvidia/NVIDIAExternalCareerSite/wd5'
COMPANY = {'name': 'NVIDIA', 'ats': 'workday', 'tenant': 'nvidia', 'site': 'NVIDIAExternalCareerSite', 'host': 'wd5'}
CFG = {'companies': [COMPANY], 'simplify': {'enabled': False}, 'jobright': {'enabled': False}, 'vanshb03': {'enabled': False}}


def sample(now=None):
    return {'schema': 1, 'fetched_at': (now or datetime.now(timezone.utc)).isoformat(), 'boards': {
        BOARD: {'ok': True, 'error': None, 'jobs': [{'id': f'workday:{BOARD}:/job/A/B', 'title': 'Intern', 'location': '',
          'url': 'https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/A/B', 'posted_date': None}]}}}


class HandoffTests(unittest.TestCase):
    def setUp(self):
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)

    def test_block_skips_remaining_and_not_down(self):
        other = {**COMPANY, 'name': 'Other', 'tenant': 'other'}
        response = Mock(status_code=429, headers={'Retry-After': '7200'})
        with patch.dict('os.environ', {}, clear=True), patch.object(watcher.requests, 'post', return_value=response) as post:
            watcher.discover({**CFG, 'companies': [COMPANY, other]})
        self.assertEqual(post.call_count, 1)
        self.assertGreater(watcher.SOURCE_HEALTH[board_url('workday', BOARD)]['retry_at'], watcher.time.time() + 7000)
        health = build_health(watcher.SOURCE_HEALTH, {}, now=watcher.time.time()+20000, matching_jobs=0, new_jobs=0, pending_deliveries=0, sync_error=None)
        self.assertEqual(health['stale_failed_sources'], 0)
        self.assertEqual(health['skipped_sources'], 2)
        self.assertEqual(health_exit_code(health), 0)
        self.assertIn('skipped', health_summary(health))

    def test_throttle(self):
        response = Mock(status_code=200, headers={}, json=lambda: {'total': 0, 'jobPostings': []})
        with patch.dict('os.environ', {}, clear=True), patch.object(watcher.requests, 'post', return_value=response) as post:
            watcher.discover(CFG)
            watcher.discover(CFG)
        self.assertEqual(post.call_count, 1)
        self.assertTrue(watcher.SOURCE_HEALTH[board_url('workday', BOARD)]['skipped'])

    def test_loader_fresh_stale_malformed_hostile_and_missing(self):
        current = {}
        def loader(boards):
            if 'data' not in current:
                raise LookupError('no row')  # e.g. the laptop has not written yet
            return check_fresh(json.loads(json.dumps(current['data'])), boards)
        with patch.object(watcher, 'WORKDAY_RESULTS_LOADER', loader), patch.object(watcher.requests, 'post') as post:
            current['data'] = sample()
            self.assertEqual(len(watcher.discover(CFG)), 1)
            for data in (sample(datetime.now(timezone.utc)-timedelta(hours=3)), {'schema': 1}, sample()):
                if 'boards' in data and data['fetched_at'] > (datetime.now(timezone.utc)-timedelta(hours=1)).isoformat():
                    data['boards'][BOARD]['jobs'][0]['url'] = 'https://nvidia.wd5.myworkdayjobs.com.evil.test/job/A'
                current['data'] = data
                self.assertEqual(watcher.discover(CFG), [])
                self.assertTrue(watcher.SOURCE_HEALTH[board_url('workday', BOARD)]['skipped'])
            del current['data']
            self.assertEqual(watcher.discover(CFG), [])
            post.assert_not_called()

    def test_results_tolerate_skew_and_removed_boards(self):
        from workday_results import check_fresh
        ahead = sample(datetime.now(timezone.utc) + timedelta(minutes=2))
        ahead['boards']['removed/Site/wd1'] = {'ok': True, 'error': None, 'jobs': []}
        result = check_fresh(ahead, [BOARD])
        self.assertEqual(set(result['boards']), {BOARD})
        with self.assertRaises(ValueError):
            check_fresh(sample(datetime.now(timezone.utc) + timedelta(minutes=10)), [BOARD])

    def test_results_reject_control_characters_and_huge_fields(self):
        for field, value in (('url', 'https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/A/B\n'),
                             ('url', 'https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/A\t/B'),
                             ('title', 'x' * 501)):
            data = sample()
            data['boards'][BOARD]['jobs'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_results(data, [BOARD])

    def test_retry_after_is_capped(self):
        response = Mock(status_code=429, headers={'Retry-After': str(30 * 24 * 3600)})
        with patch.dict('os.environ', {}, clear=True), patch.object(watcher.requests, 'post', return_value=response):
            watcher.discover(CFG)
        retry_at = watcher.SOURCE_HEALTH[board_url('workday', BOARD)]['retry_at']
        self.assertLessEqual(retry_at, watcher.time.time() + watcher.WORKDAY_MAX_RETRY_AFTER + 1)

    def test_cloudflare_html(self):
        response = Mock(status_code=403, headers={'Server': 'cloudflare', 'Content-Type': 'text/html'})
        with patch.dict('os.environ', {}, clear=True), patch.object(watcher.requests, 'post', return_value=response):
            watcher.discover(CFG)
        self.assertTrue(watcher.SOURCE_HEALTH[board_url('workday', BOARD)]['skipped'])

    def test_collect_schema_and_out_file(self):
        response = Mock(status_code=200, headers={}, json=lambda: {'total': 0, 'jobPostings': []})
        with patch.object(watcher.requests, 'post', return_value=response):
            data = workday_fetch.collect(CFG)
        validate_results(data, [BOARD])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'out' / 'workday_jobs.json'
            workday_fetch.atomic_write(path, data)
            self.assertEqual(json.loads(path.read_text()), data)

    def test_cli_rejects_removed_push_option(self):
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            workday_fetch.main(['--push', 'somewhere'])


class LaptopPagingAndBackoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / 'backoff.json'
        watcher.SOURCE_HEALTH.clear()
        self.addCleanup(watcher.SOURCE_HEALTH.clear)

    @staticmethod
    def page(offset):
        return Mock(status_code=200, headers={}, json=lambda: {
            'total': 300,
            'jobPostings': [{'externalPath': f'/job/A/{i}', 'title': 'Intern',
                             'locationsText': 'USA'} for i in range(offset, offset + 20)]})

    def test_validate_max_pages(self):
        from project_config import validate_config
        for value in (1, 5, 10, 20):
            validate_config({'companies': [{**COMPANY, 'max_pages': value}]})
        for value in (0, 21, -1, True, 2.5, '5', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_config({'companies': [{**COMPANY, 'max_pages': value}]})

    def test_laptop_defaults_override_and_early_stop(self):
        def response(*args, **kwargs):
            return self.page(kwargs['json']['offset'])
        for company, expected in ((COMPANY, 5), ({**COMPANY, 'max_pages': 10}, 10),
                                  ({**COMPANY, 'max_pages': 1}, 1)):
            with self.subTest(expected=expected), patch.object(watcher.requests, 'post', side_effect=response) as post, patch.object(watcher.time, 'sleep') as sleep:
                data = workday_fetch.collect({'companies': [company]}, backoff_path=self.state)
                self.assertEqual(post.call_count, expected)
                self.assertEqual(len(data['boards'][BOARD]['jobs']), expected * 20)
                self.assertEqual(sleep.call_count, expected - 1)
                self.assertTrue(all(call.args == (1,) for call in sleep.call_args_list))
        with patch.object(watcher.requests, 'post', return_value=Mock(status_code=200, headers={}, json=lambda: {'total': 0, 'jobPostings': []})) as post:
            workday_fetch.collect({'companies': [COMPANY]}, backoff_path=self.state)
            self.assertEqual(post.call_count, 1)

    def test_backoff_persistence_stops_requests_and_resets(self):
        other = {**COMPANY, 'tenant': 'other'}
        cfg = {'companies': [COMPANY, other]}
        block = Mock(status_code=429, headers={'Retry-After': '4000'})
        with patch('time.time', return_value=10000), patch.object(watcher.requests, 'post', return_value=block) as post, patch.object(watcher.time, 'sleep'):
            result = workday_fetch.collect(cfg, backoff_path=self.state)
            self.assertEqual(post.call_count, 1)
            self.assertFalse(result['boards']['other/NVIDIAExternalCareerSite/wd5']['ok'])
            self.assertEqual(json.loads(self.state.read_text()), {'blocks': 1, 'retry_at': 14000})
            self.assertIsNone(workday_fetch.collect(cfg, backoff_path=self.state))
            self.assertEqual(post.call_count, 1)
        block.headers = {'Retry-After': '0'}
        with patch('time.time', return_value=14000), patch.object(watcher.requests, 'post', return_value=block), patch.object(watcher.time, 'sleep'):
            workday_fetch.collect(cfg, backoff_path=self.state)
        self.assertEqual(json.loads(self.state.read_text()), {'blocks': 2, 'retry_at': 17600})
        good = Mock(status_code=200, headers={}, json=lambda: {'total': 0, 'jobPostings': []})
        with patch('time.time', return_value=17600), patch.object(watcher.requests, 'post', return_value=good), patch.object(watcher.time, 'sleep'):
            workday_fetch.collect(cfg, backoff_path=self.state)
        self.assertEqual(json.loads(self.state.read_text()), {'blocks': 0, 'retry_at': 0})

    def test_backoff_cap_and_dry_run(self):
        workday_fetch.atomic_write(self.state, {'blocks': 10, 'retry_at': 0})
        block = Mock(status_code=403, headers={'Server': 'cloudflare', 'Content-Type': 'text/html'})
        with patch('time.time', return_value=10000), patch.object(watcher.requests, 'post', return_value=block):
            workday_fetch.collect({'companies': [COMPANY]}, backoff_path=self.state, dry_run=True)
            self.assertEqual(json.loads(self.state.read_text())['blocks'], 10)
            workday_fetch.collect({'companies': [COMPANY]}, backoff_path=self.state)
        self.assertEqual(json.loads(self.state.read_text()), {'blocks': 11, 'retry_at': 31600})


if __name__ == '__main__':
    unittest.main()


class LaptopDatabaseSourceTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, watcher, "WORKDAY_RESULTS_LOADER", None)
        watcher.SOURCE_HEALTH.clear()
        self.cfg = {"companies": [{"name": "NVIDIA", "ats": "workday", "tenant": "nvidia",
                                   "site": "NVIDIAExternalCareerSite", "host": "wd5"}],
                    "include_keywords": ["intern"], "terms": [], "simplify": {"enabled": False}}
        self.board = "nvidia/NVIDIAExternalCareerSite/wd5"

    def test_loader_results_are_used_without_direct_fetch(self):
        path = "/job/US-CA/Software-Intern_JR1"
        job = {"id": f"workday:{self.board}:{path}", "title": "Software Intern", "location": "Santa Clara, CA",
               "url": f"https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite{path}", "posted_date": None}
        data = sample()
        data["boards"][self.board]["jobs"] = [job]
        watcher.WORKDAY_RESULTS_LOADER = lambda boards: data
        with patch.object(watcher, "fetch_workday") as direct:
            found = watcher.discover(self.cfg)
        direct.assert_not_called()
        self.assertEqual([j["title"] for j in found], ["Software Intern"])

    def test_loader_failure_skips_workday_quietly(self):
        def broken(boards):
            raise RuntimeError("relation does not exist")
        watcher.WORKDAY_RESULTS_LOADER = broken
        with patch.object(watcher, "fetch_workday") as direct:
            found = watcher.discover(self.cfg)
        direct.assert_not_called()
        self.assertEqual(list(found), [])
        record = watcher.SOURCE_HEALTH[watcher.board_url("workday", self.board)]
        self.assertTrue(record["skipped"])
        self.assertEqual(record["error"], "laptop results stale")

    def test_prolonged_missing_results_alert_in_health_without_failing_pipeline(self):
        url = "workday:laptop-results"
        now = watcher.time.time()
        watcher.SOURCE_HEALTH[url] = {
            "ok": False, "skipped": True,
            "laptop_unavailable_since": now - LAPTOP_RESULTS_ALERT_AFTER - 60,
        }
        watcher.WORKDAY_RESULTS_LOADER = Mock(side_effect=LookupError("no row"))
        watcher.discover(self.cfg)
        health = build_health(
            watcher.SOURCE_HEALTH, {}, now=now, matching_jobs=0, new_jobs=0,
            pending_deliveries=0, sync_error=None,
        )
        self.assertEqual(health["failed_sources"], 1)
        self.assertEqual(health["stale_failed_sources"], 1)
        self.assertEqual(health_exit_code(health), 0)
        self.assertIn("workday:laptop-results", health_summary(health))

    def test_stale_results_start_alert_clock_after_freshness_window(self):
        from workday_results import StaleResultsError, check_fresh
        fetched = datetime.now(timezone.utc) - timedelta(hours=20)
        with self.assertRaises(StaleResultsError) as raised:
            check_fresh(sample(fetched), [self.board])
        self.assertEqual(raised.exception.unavailable_since,
                         fetched.timestamp() + 3 * 3600)

    def test_workday_source_is_validated(self):
        from project_config import validate_config
        with self.assertRaises(ValueError):
            validate_config({**self.cfg, "workday_source": "cloud"})
