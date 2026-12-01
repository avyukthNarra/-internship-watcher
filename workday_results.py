"""Validation for the untrusted laptop results interchange."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

MAX_RESULTS_BYTES = 5 * 1024 * 1024
RESULTS_MAX_AGE = 3 * 3600
CLOCK_SKEW = 300  # tolerate a laptop clock a few minutes ahead of the runner
MAX_FIELD_CHARS = 500


class StaleResultsError(ValueError):
    """Results failed the freshness check; retain their age for health reporting."""
    def __init__(self, fetched_at):
        self.fetched_at = fetched_at
        self.unavailable_since = fetched_at.timestamp() + RESULTS_MAX_AGE
        super().__init__('Stale results')


def validate_results(data, boards):
    if not isinstance(data, dict) or set(data) != {'schema', 'fetched_at', 'boards'} or type(data['schema']) is not int or data['schema'] != 1:
        raise ValueError('Invalid results envelope')
    if not isinstance(data['fetched_at'], str):
        raise ValueError('Invalid timestamp')
    try:
        timestamp = datetime.fromisoformat(data['fetched_at'].replace('Z', '+00:00'))
        if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
            raise ValueError('Timestamp must be UTC')
    except (ValueError, OverflowError):
        raise ValueError('Invalid timestamp') from None
    if not isinstance(data['boards'], dict):
        raise ValueError('Invalid boards')
    # Boards no longer in config (for example removed while the laptop still had the old
    # list) are dropped instead of rejecting the whole file; only configured boards are used.
    data['boards'] = {board: result for board, result in data['boards'].items() if board in set(boards)}
    for board, result in data['boards'].items():
        if not isinstance(result, dict) or set(result) != {'ok', 'error', 'jobs'} or type(result['ok']) is not bool or not (result['error'] is None or isinstance(result['error'], str)) or not isinstance(result['jobs'], list):
            raise ValueError('Invalid board result')
        if (result['ok'] and result['error'] is not None) or (not result['ok'] and (not result['error'] or result['jobs'])):
            raise ValueError('Invalid board status')
        tenant, site, host = board.split('/')
        for job in result['jobs']:
            if not isinstance(job, dict) or set(job) != {'id', 'title', 'location', 'url', 'posted_date'} or any(not isinstance(job[k], str) for k in ('id', 'title', 'location', 'url')) or not (job['posted_date'] is None or isinstance(job['posted_date'], str)):
                raise ValueError('Invalid job')
            if (len(job['title']) > MAX_FIELD_CHARS or len(job['location']) > MAX_FIELD_CHARS
                    or not re.fullmatch(r'https://[A-Za-z0-9.-]+/[^\s?#]+', job['url'])):
                raise ValueError('Invalid job')
            url = urlsplit(job['url'])
            if (url.scheme != 'https' or url.netloc != f'{tenant}.{host}.myworkdayjobs.com' or not url.path.startswith(f'/{site}/job/') or url.fragment or url.query or job['id'] != f'workday:{board}:{url.path[len(site) + 1:]}'):
                raise ValueError('Invalid job URL or ID')
    return timestamp


def check_fresh(data, boards, now=None):
    """Validate untrusted results and reject anything older than RESULTS_MAX_AGE."""
    timestamp = validate_results(data, boards)
    age = ((now or datetime.now(timezone.utc)) - timestamp).total_seconds()
    if age < -CLOCK_SKEW:
        raise ValueError('Stale results')
    if age >= RESULTS_MAX_AGE:
        raise StaleResultsError(timestamp)
    return data


def _connect(url):
    import psycopg  # only the database paths need it
    from psycopg.conninfo import conninfo_to_dict
    params = conninfo_to_dict(url)
    # Require TLS for remote databases unless the URL chooses an sslmode itself.
    if 'sslmode' not in params and params.get('host') not in (None, 'localhost', '127.0.0.1', '::1'):
        params['sslmode'] = 'require'
    return psycopg.connect(**params, prepare_threshold=None, connect_timeout=20)


def read_results_db(url, boards, now=None):
    """Read the laptop's latest results from public.workday_results (one row)."""
    with _connect(url) as conn:
        row = conn.execute('select data from public.workday_results where id = 1').fetchone()
    if row is None:
        raise ValueError('No laptop results')
    data = row[0]
    if len(json.dumps(data)) > MAX_RESULTS_BYTES:
        raise ValueError('Results too large')
    return check_fresh(data, boards, now)


def write_results_db(url, data):
    """Upsert the single results row; the laptop's restricted role may write only this table."""
    from psycopg.types.json import Jsonb
    raw = json.dumps(data)
    if len(raw) > MAX_RESULTS_BYTES:
        raise ValueError('Results too large')
    with _connect(url) as conn:
        conn.execute(
            """insert into public.workday_results (id, fetched_at, data) values (1, %s, %s)
               on conflict (id) do update set fetched_at = excluded.fetched_at, data = excluded.data,
                   updated_at = now()""",
            (data['fetched_at'], Jsonb(data)),
        )
