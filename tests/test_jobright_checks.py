import json
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock, patch

import psycopg

import watcher
import workday_fetch
import workday_results


ID = 'jobright:ab12'


def page(deleted, *, job_id='ab12', code=200, headers=None):
    body = json.dumps({'jobResult': {'jobId': job_id, 'isDeleted': deleted}})
    return Mock(status_code=code, headers=headers or {},
                text=f'<script id="jobright-helper-job-detail-info" type="application/json" data-next-head="">{body}</script>')


class JobrightProbeTests(unittest.TestCase):
    def test_only_matching_job_json_can_confirm_status(self):
        cases = [(page(True), 'removed'), (page(False), 'live'), (page('true'), 'unknown'),
                 (page(True, job_id='bad'), 'unknown'), (page(True, code=307), 'unknown'),
                 (page(True, code=404), 'unknown'),
                 (Mock(status_code=200, headers={}, text='bad JSON'), 'unknown')]
        for response, status in cases:
            with self.subTest(status=status, response=response), \
                 patch.object(watcher.requests, 'get', return_value=response) as get:
                self.assertEqual(workday_fetch.probe_jobright(ID), (status, None))
                self.assertEqual(get.call_args.args[0], 'https://jobright.ai/jobs/info/ab12')
                self.assertFalse(get.call_args.kwargs['allow_redirects'])

    def test_challenges_stop_before_next_request_and_leave_workday_payload(self):
        for response in (page(True, code=429, headers={'Retry-After': '3600'}),
                         page(True, headers={'cf-mitigated': 'challenge'})):
            state = {'retry_at': 0, 'checked': []}
            with self.subTest(response=response), \
                 patch.object(workday_fetch, 'read_jobright_check_candidates_db', return_value=[ID, 'jobright:cd']), \
                 patch.object(watcher.requests, 'get', return_value=response) as get, \
                 patch.object(workday_fetch.time, 'sleep') as sleep:
                cfg = {'companies': [], 'jobright': {'enabled': True}}
                data = workday_fetch.collect(cfg, database_url='unused', jobright_state=state)
                self.assertEqual(data['boards'], {})
                self.assertEqual(data['jobright_checks'], {ID: 'unknown'})
                self.assertNotIn('jobright_checks', workday_fetch.collect(
                    cfg, database_url='unused', jobright_state=state))
                get.assert_called_once()
                sleep.assert_called_once_with(workday_fetch.DETAIL_DELAY)

    def test_batches_advance_past_checked_jobs(self):
        ids = [f'jobright:{i:x}' for i in range(10)]
        def candidates(url, checked):
            return [job_id for job_id in ids if job_id not in checked][:8]
        state = {'retry_at': 0, 'checked': []}
        with patch.object(workday_fetch, 'read_jobright_check_candidates_db', side_effect=candidates), \
             patch.object(workday_fetch, 'probe_jobright', return_value=('live', None)), \
             patch.object(workday_fetch.time, 'sleep'):
            self.assertEqual(list(workday_fetch.check_jobright('unused', state)), ids[:8])
            self.assertEqual(list(workday_fetch.check_jobright('unused', state)), ids[8:])
            self.assertEqual(list(workday_fetch.check_jobright('unused', state)), ids[:8])

    def test_candidate_db_errors_still_allow_workday_publish(self):
        cfg = {'companies': [{'name': 'Example', 'ats': 'workday', 'tenant': 'example',
                              'site': 'Careers', 'host': 'wd5'}],
               'jobright': {'enabled': True}}
        config_path = Mock()
        config_path.read_text.return_value = json.dumps(cfg)
        board = 'example/Careers/wd5'
        result = {'ok': True, 'error': None, 'jobs': [], 'truncated': False}
        for error in (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege,
                      psycopg.errors.QueryCanceled, psycopg.errors.InvalidTextRepresentation,
                      psycopg.OperationalError):
            conn = MagicMock()
            conn.__enter__.return_value = conn
            conn.execute.side_effect = error
            with self.subTest(error=error):
                with patch.dict('os.environ', {'WORKDAY_DATABASE_URL': 'unused'}), \
                     patch.object(watcher, 'CONFIG_PATH', config_path), \
                     patch.object(workday_fetch, 'load_backoff', side_effect=lambda path: {'blocks': 0, 'retry_at': 0}), \
                     patch.object(workday_fetch, '_fetch_board', return_value=(board, result, {})), \
                     patch.object(workday_results, '_connect', return_value=conn), \
                     patch.object(workday_fetch, 'write_results_db') as write, \
                     patch.object(watcher.requests, 'get') as get, patch('builtins.print') as log:
                    self.assertEqual(workday_fetch.main(['--db', '--workers', '1']), 0)
                write.assert_called_once()
                data = write.call_args.args[1]
                self.assertEqual(data['boards'], {board: result})
                self.assertNotIn('jobright_checks', data)
                self.assertTrue(any('unknown' in call.args[0] for call in log.call_args_list))
                get.assert_not_called()


class JobrightPayloadTests(unittest.TestCase):
    def test_fetched_at_requires_a_utc_iso_datetime(self):
        payload = {'schema': 1, 'boards': {}}
        for value in ('2026-12-18T00:30:00Z', '2026-12-18T00:30:00+00:00'):
            self.assertEqual(workday_results.validate_results({**payload, 'fetched_at': value}, []),
                             datetime(2026, 12, 18, 0, 30, tzinfo=timezone.utc))
        for value in ('2026-12-18X00:30:00+00:00', '2026-12-18T00:30:00',
                      '2026-12-18T00:30:00+01:00', '2026-02-30T00:30:00Z'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'Invalid timestamp'):
                workday_results.validate_results({**payload, 'fetched_at': value}, [])

    def test_legacy_and_jobright_envelopes_are_valid(self):
        payload = {'schema': 1, 'fetched_at': datetime.now(timezone.utc).isoformat(), 'boards': {}}
        workday_results.validate_results(payload, [])
        workday_results.validate_results({**payload, 'jobright_checks': {
            ID: 'removed', 'jobright:cd': 'live', 'jobright:ef': 'unknown',
        }}, [])

    def test_malformed_jobright_payloads_are_rejected(self):
        payload = {'schema': 1, 'fetched_at': datetime.now(timezone.utc).isoformat(), 'boards': {}}
        for checks in ([], None, {'jobright:': 'removed'}, {'jobright:ABC': 'removed'},
                       {'jobright:cd/': 'removed'}, {'other:cd': 'removed'}, {1: 'removed'},
                       {ID: True}, {ID: 'missing'}, {f'jobright:{i:x}': 'live' for i in range(9)}):
            with self.subTest(checks=checks), self.assertRaisesRegex(ValueError, 'Jobright'):
                workday_results.validate_results({**payload, 'jobright_checks': checks}, [])
        with self.assertRaises(ValueError):
            workday_results.validate_results({**payload, 'jobright_check': {}}, [])
