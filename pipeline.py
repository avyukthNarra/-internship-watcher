#!/usr/bin/env python3
"""Fetch matching internships and synchronize them to Supabase."""
import copy
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
import psycopg

import db
import state_db
import shortlinks
import watcher
import workday_results
from source_health import build_health, health_exit_code, open_jobs_history


CONFIG_PATH = Path(__file__).with_name("config.json")
# Job-data numbers the alert Worker checks; None means unknown (failed read).
DATA_FIELDS = ("open_jobs", "open_jobs_24h_max", "newest_first_seen", "postings_snapshot_at")


def publish_monitor_health(health):
    """Send only source status/timestamps, never jobs, error bodies or credentials.

    Unconfigured local runs keep working. Partial configuration or failed delivery
    is a pipeline failure; the Worker also detects absence of fresh snapshots.
    """
    url = os.environ.get("PIPELINE_HEALTH_URL", "")
    token = os.environ.get("PIPELINE_HEALTH_TOKEN", "")
    if not url and not token:
        return True
    try:
        parsed = urlsplit(url)
    except ValueError:
        print("Monitor health handoff URL is invalid.", file=sys.stderr)
        return False
    if not url or not token or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        print("Monitor health handoff is not configured correctly (HTTPS URL and token required).", file=sys.stderr)
        return False
    fields = ("ok", "skipped", "failing_since", "laptop_unavailable_since", "unavailable_since")
    payload = {
        "last_completed_scan": health.get("last_completed_scan"),
        "sources": {source: {key: record[key] for key in fields if key in record}
                    for source, record in health.get("sources", {}).items()},
    }
    if isinstance(health.get("data"), dict):
        payload["data"] = {key: health["data"].get(key) for key in DATA_FIELDS}
    for attempt in range(3):
        try:
            response = requests.post(url, json=payload, headers={"Authorization": f"Bearer {token}"},
                                     timeout=20, allow_redirects=False)
            # An older concurrent scan cannot replace a newer snapshot.
            if 200 <= response.status_code < 300 or response.status_code == 409:
                return True
        except (requests.RequestException, OSError):
            pass  # Exception strings can contain the URL or authentication details.
        if attempt < 2:
            time.sleep(2 ** attempt)
    print("Monitor health handoff failed after 3 attempts.", file=sys.stderr)
    return False


def main():
    cfg = json.loads(CONFIG_PATH.read_text())
    watcher.validate_config(cfg)

    if cfg.get("workday_source") == "laptop":
        # Workday is fetched by the laptop (GitHub runners are blocked) and read from Supabase.
        watcher.WORKDAY_RESULTS_LOADER = lambda boards: workday_results.read_results_db(
            os.environ["DATABASE_URL"], boards)

    previous_health = state_db.load_health()
    previous_sources = previous_health.get("sources", {})
    watcher.SOURCE_HEALTH.clear()
    watcher.SOURCE_HEALTH.update(previous_sources)

    all_jobs = watcher.discover(cfg)
    current_sources = {
        url: record for url, record in watcher.SOURCE_HEALTH.items()
        if record is not previous_sources.get(url)
    }
    now = time.time()

    write_attempted = False
    sync_failed = False
    try:
        if cfg.get("vanshb03", {}).get("enabled", False):
            cache = state_db.load_shortlinks()
            previous_cache = copy.deepcopy(cache)
            stored_jobs = db.load_unresolved_vansh_jobs(now)
            original_urls = {job["id"]: job["url"] for job in stored_jobs}
            # Current discoveries first; backfill older visible rows with the
            # remaining request budget. Do not upsert/reopen historical rows.
            shortlinks.resolve_jobs([*all_jobs, *stored_jobs], cache)
            if cache != previous_cache:
                # Save before job writes: retries reuse successful resolutions.
                write_attempted = True
                state_db.save_shortlinks(cache)
            write_attempted = True
            db.update_resolved_job_urls(stored_jobs, original_urls)
        write_attempted = True
        db.sync_default_top_companies(cfg)
        feed_seen_ids = getattr(all_jobs, "feed_present_ids", {})
        # Count prior open rows first and commit their closures with the new listings.
        with db.connect() as conn:
            db.close_missing_feed_jobs(feed_seen_ids, now, getattr(all_jobs, "feed_inactive_ids", {}),
                                       jobright_missing_grace_days=cfg.get("jobright", {}).get(
                                           "missing_grace_days", db.DEFAULT_JOBRIGHT_MISSING_GRACE_DAYS),
                                       title_excluded_ids=getattr(all_jobs, "feed_title_excluded_ids", {}), conn=conn)
            jobright_checks = getattr(all_jobs, "jobright_checks", {})
            if jobright_checks and "jobright" in feed_seen_ids:
                try:
                    with conn.transaction():
                        db.close_confirmed_jobright_jobs(jobright_checks, feed_seen_ids["jobright"],
                                                        now, all_jobs.workday_checked_at, conn=conn)
                except psycopg.Error as exc:
                    # A failed SAVEPOINT/ROLLBACK TO leaves the outer transaction aborted,
                    # and its COMMIT would silently drop earlier closures: fail the run.
                    if conn.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
                        raise
                    print(f"Jobright detail closure failed: {type(exc).__name__}", file=sys.stderr)
            new_ids = db.upsert_jobs(all_jobs, now, conn=conn)
        boards = getattr(all_jobs, "boards", {})
        board_sources_ok = {
            source for source in boards
            if any(
                company["ats"] + ":" + watcher.company_board(company) == source
                and watcher.SOURCE_HEALTH.get(
                    watcher.board_url(company["ats"], watcher.company_board(company)), {}
                ).get("ok")
                and not watcher.SOURCE_HEALTH.get(
                    watcher.board_url(company["ats"], watcher.company_board(company)), {}
                ).get("truncated")
                for company in cfg.get("companies", [])
            )
        }
        raw_board_seen_ids = {job["id"] for board in boards.values() for job in board}
        board_seen_ids = {job["id"] for board in boards.values() for job in board
                          if not watcher.title_excluded(job.get("title"), cfg)}
        scoped_workday_sources = {
            f"workday:{watcher.company_board(company)}"
            for company in cfg.get("companies", [])
            if company["ats"] == "workday" and (company.get("workday_facets") or company.get("workday_searches"))
        }
        db.close_missing_jobs(board_sources_ok, board_seen_ids, now,
                              faceted_workday_sources=scoped_workday_sources)
        removed = {job_id for job_id, status in getattr(all_jobs, "workday_checks", {}).items()
                   if status == "removed"}
        if removed:
            db.close_confirmed_workday_jobs(removed, raw_board_seen_ids, now, all_jobs.workday_checked_at)
    except Exception as exc:
        print(f"Database pipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sync_failed = True
    finally:
        # An earlier transaction may have committed before a later failure.
        if write_attempted:
            try:
                db.refresh_feed_snapshot()
            except Exception as exc:
                print(f"Feed snapshot refresh failed: {type(exc).__name__}: {exc}", file=sys.stderr)
                sync_failed = True
    if sync_failed:
        return 1

    # Cheap reads after this run's writes; a failure is reported as unknown, never fatal.
    data = db.read_data_summary(now)
    open_jobs_hourly = open_jobs_history(previous_health.get("open_jobs_hourly"), data["open_jobs"], now)
    data["open_jobs_24h_max"] = max((n for _, n in open_jobs_hourly), default=None) if data["open_jobs"] is not None else None

    health = build_health(
        current_sources,
        previous_sources,
        now=now,
        matching_jobs=len(all_jobs),
        new_jobs=len(new_ids),
        pending_deliveries=0,
        sync_error=None,
    )
    source_records = {
        # skipped/last_attempt/retry_at keep the Workday hourly throttle and block cooldown working.
        url: {key: record[key] for key in ("ok", "error", "failing_since", "skipped", "last_attempt", "retry_at",
                                           "laptop_unavailable_since", "alert_only", "unavailable_since", "truncated")
              if key in record}
        for url, record in health["sources"].items()
    }
    health_doc = {
        "last_completed_scan": health["last_completed_scan"],
        "matching_jobs": health["matching_jobs"],
        "new_jobs": health["new_jobs"],
        "successful_sources": health["successful_sources"],
        "failed_sources": health["failed_sources"],
        "stale_failed_sources": health["stale_failed_sources"],
        "sources": source_records,
        "data": data,
        "open_jobs_hourly": open_jobs_hourly,
    }
    try:
        state_db.save_health(health_doc)
    except Exception as exc:
        print(f"Database pipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"Found {len(all_jobs)} matching postings, {len(new_ids)} new.")
    print(
        f"Sources: {health['successful_sources']} OK, {health['failed_sources']} failed "
        f"({health['stale_failed_sources']} stale); database sync OK."
    )
    for url, record in sorted(source_records.items()):
        if record.get("skipped"):
            print(f"  SKIPPED: {url} — {record.get('error', 'skipped')}")
        elif not record.get("ok"):
            print(f"  FAILED: {url} — {record.get('error', 'unknown error')}")
    monitor_ok = publish_monitor_health(health_doc)
    return health_exit_code(health) or int(not monitor_ok)


if __name__ == "__main__":
    sys.exit(main())
