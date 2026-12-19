"""Validation for the untrusted laptop results interchange."""
import json
import re
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

MAX_RESULTS_BYTES = 5 * 1024 * 1024
RESULTS_MAX_AGE = 3 * 3600
CLOCK_SKEW = 300  # tolerate a laptop clock a few minutes ahead of the runner
MAX_FIELD_CHARS = 500
MAX_DETAIL_CHECKS = 50
MAX_JOBRIGHT_CHECKS = 8
JOBRIGHT_ID = re.compile(r'jobright:[0-9a-f]+')
FETCHED_AT = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)')


def detail_path(board, job_id):
    """Accept only a job path belonging to this configured board, not a URL."""
    prefix = f'workday:{board}:'
    if not isinstance(job_id, str) or not job_id.startswith(prefix):
        raise ValueError('Invalid check ID')
    path = job_id[len(prefix):]
    decoded = unquote(path)
    if (len(path) > 2000 or not re.fullmatch(r'/job/[^\s?#\\]+/[^\s?#\\]+', path)
            or any(part in ('.', '..') for part in decoded.split('/'))
            or any(c in decoded for c in ('\\', '?', '#', '\r', '\n', '\t', '%'))
            or decoded.count('/') != path.count('/')):
        raise ValueError('Invalid check path')
    return path


class StaleResultsError(ValueError):
    """Results failed the freshness check; retain their age for health reporting."""
    def __init__(self, fetched_at):
        self.fetched_at = fetched_at
        self.unavailable_since = fetched_at.timestamp() + RESULTS_MAX_AGE
        super().__init__('Stale results')


def parse_fetched_at(value):
    """Accept the UTC ISO timestamp emitted by the laptop."""
    if not isinstance(value, str) or not FETCHED_AT.fullmatch(value):
        raise ValueError('Invalid timestamp')
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))  # Z needs Python 3.11+
    except ValueError:
        raise ValueError('Invalid timestamp') from None


def validate_results(data, boards):
    required = {'schema', 'fetched_at', 'boards'}
    if (not isinstance(data, dict) or not required <= set(data)
            or set(data) - required - {'jobright_checks'}
            or type(data['schema']) is not int or data['schema'] != 1):
        raise ValueError('Invalid results envelope')
    jobright_checks = data.get('jobright_checks', {})
    if (not isinstance(jobright_checks, dict) or len(jobright_checks) > MAX_JOBRIGHT_CHECKS
            or any(not isinstance(job_id, str) or not JOBRIGHT_ID.fullmatch(job_id)
                   or status not in ('removed', 'live', 'unknown')
                   for job_id, status in jobright_checks.items())):
        raise ValueError('Invalid Jobright checks')
    timestamp = parse_fetched_at(data['fetched_at'])
    if not isinstance(data['boards'], dict):
        raise ValueError('Invalid boards')
    # Boards no longer in config (for example removed while the laptop still had the old
    # list) are dropped instead of rejecting the whole file; only configured boards are used.
    data['boards'] = {board: result for board, result in data['boards'].items() if board in set(boards)}
    check_count = 0
    for board, result in data['boards'].items():
        if not isinstance(result, dict) or not {'ok', 'error', 'jobs'} <= set(result) or set(result) - {'ok', 'error', 'jobs', 'truncated', 'total', 'checks'} or type(result['ok']) is not bool or not (result['error'] is None or isinstance(result['error'], str)) or not isinstance(result['jobs'], list):
            raise ValueError('Invalid board result')
        if ('truncated' in result and type(result['truncated']) is not bool) or ('total' in result and (type(result['total']) is not int or result['total'] < 0)):
            raise ValueError('Invalid board result metadata')
        if (result['ok'] and result['error'] is not None) or (not result['ok'] and (not result['error'] or result['jobs'])):
            raise ValueError('Invalid board status')
        checks = result.get('checks', {})
        if (not isinstance(checks, dict) or
                (checks and (not result['ok'] or result.get('truncated') is not True))):
            raise ValueError('Invalid detail checks')
        check_count += len(checks)
        if check_count > MAX_DETAIL_CHECKS:
            raise ValueError('Too many detail checks')
        for job_id, status in checks.items():
            detail_path(board, job_id)
            if status not in ('removed', 'live', 'unknown'):
                raise ValueError('Invalid check status')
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
    """Upsert the single results row; the laptop may write only this table."""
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


def read_check_candidates_db(url, boards, seen_ids, cursor=''):
    """Read a bounded circular slice of open IDs, excluding this scan's listings.

    The local cursor rotates across *all* eligible boards, so live/unknown jobs
    do not permanently starve IDs later in the sort order.
    """
    if not boards:
        return []
    with _connect(url) as conn:
        rows = conn.execute(
            """select board, id from public.workday_check_candidates
               where board = any(%s::text[]) and not (id = any(%s::text[]))
               order by (id <= %s), id limit %s""",
            (list(boards), list(seen_ids), cursor, MAX_DETAIL_CHECKS),
        ).fetchall()
    for board, job_id in rows:
        if board not in boards:
            raise ValueError('Unexpected check board')
        detail_path(board, job_id)
    return rows


def read_jobright_check_candidates_db(url, checked):
    from psycopg import Error

    try:
        with _connect(url) as conn:
            rows = conn.execute(
                """select id from public.jobright_check_candidates
                   where not (id = any(%s::text[])) limit %s""",
                (checked, MAX_JOBRIGHT_CHECKS),
            ).fetchall()
    except Error as exc:
        print(f'Jobright detail checks unknown: {type(exc).__name__}')
        return None
    return [job_id for (job_id,) in rows]
