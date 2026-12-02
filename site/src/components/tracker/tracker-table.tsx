"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { createClient } from "@/lib/supabase/client";
import { initials } from "@/lib/classify";
import { statuses } from "@/lib/utils";
import type { ApplicationStatus } from "@/lib/database.types";
import { HistoryPopover } from "./history-popover";
import { StatusPill } from "./status-pill";

export type TrackerRow = {
  jobId: string;
  company: string;
  title: string;
  url: string;
  status: ApplicationStatus;
  appliedAt: string | null;
  followUpOn: string | null;
  notes: string | null;
  savedAt: string;
  events: { status: ApplicationStatus; at: string }[];
};

type SortKey = "company" | "title" | "status" | "appliedAt" | "followUpOn" | "notes";
const filters = ["all", ...statuses] as const;
type Filter = (typeof filters)[number];
const labels: Record<Filter, string> = {
  all: "All", saved: "Saved", applied: "Applied", interviewing: "Interviewing", offer: "Offer", rejected: "Rejected", withdrawn: "Withdrawn",
};

function dateValue(value: string | null) {
  if (!value) return "";
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const date = dateOnly ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3])) : new Date(value);
  const options: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };
  if (date.getFullYear() !== new Date().getFullYear()) options.year = "numeric";
  return date.toLocaleDateString(undefined, options);
}

function todayLocal() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function makeRow(row: {
  job_id: string;
  status: ApplicationStatus;
  saved_at: string;
  applied_at: string | null;
  follow_up_on: string | null;
  notes: string | null;
}, job: { company: string; title: string; url: string }, events: TrackerRow["events"]): TrackerRow {
  return { jobId: row.job_id, company: job.company, title: job.title, url: job.url, status: row.status, appliedAt: row.applied_at, followUpOn: row.follow_up_on, notes: row.notes, savedAt: row.saved_at, events };
}

export function TrackerTable({ initialRows, userId, totalCount: initialTotalCount, initialStatusCounts, hasMore: initialHasMore, initialError }: {
  initialRows: TrackerRow[];
  userId: string;
  totalCount: number;
  initialStatusCounts: Record<ApplicationStatus, number>;
  hasMore: boolean;
  initialError: string;
}) {
  const [rows, setRows] = useState(initialRows);
  const [totalCount, setTotalCount] = useState(initialTotalCount);
  const [statusCounts, setStatusCounts] = useState(initialStatusCounts);
  const [hasMore, setHasMore] = useState(initialHasMore && !initialError);
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<SortKey>("appliedAt");
  const [ascending, setAscending] = useState(false);
  const [message, setMessage] = useState(initialError ? "We couldn’t load your tracker. Please refresh and try again." : "");
  const [loadingMore, setLoadingMore] = useState(false);
  const [savedRows, setSavedRows] = useState<string[]>([]);

  const counts: Record<Filter, number> = { all: totalCount, ...statusCounts };
  const visible = useMemo(() => rows.filter((row) => filter === "all" || row.status === filter).sort((a, b) => {
    const av = String(a[sort] ?? "");
    const bv = String(b[sort] ?? "");
    return av.localeCompare(bv) * (ascending ? 1 : -1);
  }), [rows, filter, sort, ascending]);

  function flashSaved(jobId: string) {
    setSavedRows((current) => [...current.filter((id) => id !== jobId), jobId]);
    window.setTimeout(() => setSavedRows((current) => current.filter((id) => id !== jobId)), 2000);
  }

  async function update(jobId: string, values: { status?: ApplicationStatus; notes?: string }) {
    setMessage("");
    const supabase = createClient();
    const result = await supabase.from("user_jobs").update(values).eq("user_id", userId).eq("job_id", jobId).select("status,applied_at,follow_up_on,notes").maybeSingle();
    if (result.error) {
      console.error("Tracker update failed", result.error);
      setMessage("We couldn’t save that update. Please try again.");
      return;
    }
    if (!result.data) {
      setMessage("No tracker row was updated. Refresh the page and try again.");
      return;
    }
    const updated = result.data;
    const previousStatus = rows.find((row) => row.jobId === jobId)?.status;
    let events: TrackerRow["events"] | undefined;
    if (values.status) {
      const history = await supabase.from("user_job_events").select("status,at").eq("user_id", userId).eq("job_id", jobId).order("at", { ascending: false }).limit(100);
      if (history.error) {
        console.error("Tracker history refresh failed", history.error);
        setMessage("Status saved, but we couldn’t refresh its history. Please reload the page.");
      } else events = history.data ?? [];
    }
    setRows((current) => current.map((row) => row.jobId === jobId ? { ...row, status: updated.status, appliedAt: updated.applied_at, followUpOn: updated.follow_up_on, notes: updated.notes, ...(events ? { events } : {}) } : row));
    if (values.status && previousStatus && previousStatus !== updated.status) {
      setStatusCounts((current) => ({ ...current, [previousStatus]: Math.max(0, current[previousStatus] - 1), [updated.status]: current[updated.status] + 1 }));
    }
    if (values.notes !== undefined) flashSaved(jobId);
  }

  async function loadMore() {
    if (loadingMore || !hasMore) return;
    setLoadingMore(true);
    setMessage("");
    const supabase = createClient();
    const { data: tracked, error: trackedError, count } = await supabase.from("user_jobs").select("job_id,status,saved_at,applied_at,follow_up_on,notes", { count: "exact" }).eq("user_id", userId).order("updated_at", { ascending: false }).range(rows.length, rows.length + 99);
    if (trackedError) {
      console.error("Tracker page load failed", trackedError);
      setMessage("We couldn’t load more tracker rows. Please try again.");
      setLoadingMore(false);
      return;
    }
    const ids = tracked.map((row) => row.job_id);
    if (ids.length) {
      const [jobResult, eventResult] = await Promise.all([
        supabase.from("jobs").select("id,company,title,url").in("id", ids),
        supabase.from("user_job_events").select("job_id,status,at").eq("user_id", userId).in("job_id", ids).order("at", { ascending: false }).limit(500),
      ]);
      if (jobResult.error || eventResult.error) {
        console.error("Tracker detail load failed", jobResult.error ?? eventResult.error);
        setMessage("We couldn’t load tracker details. Please try again.");
        setLoadingMore(false);
        return;
      }
      const jobById = new Map((jobResult.data ?? []).map((job) => [job.id, job]));
      const eventsById = new Map<string, TrackerRow["events"]>();
      for (const event of eventResult.data ?? []) eventsById.set(event.job_id, [...(eventsById.get(event.job_id) ?? []), { status: event.status, at: event.at }]);
      const added = tracked.flatMap((row) => {
        const job = jobById.get(row.job_id);
        return job ? [makeRow(row, job, eventsById.get(row.job_id) ?? [])] : [];
      });
      setRows((current) => [...current, ...added]);
    }
    setTotalCount(count ?? rows.length + tracked.length);
    setHasMore((count ?? 0) > rows.length + tracked.length);
    setLoadingMore(false);
  }

  function exportCsv() {
    const fields = ["company", "title", "status", "appliedAt", "followUpOn", "notes", "url"] as const;
    function csvCell(value: string | null) {
      let cell = value ?? "";
      if (/^\s*[=+\-@]/.test(cell)) cell = `'${cell}`;
      return `"${cell.replaceAll('"', '""')}"`;
    }
    const csv = [fields.join(","), ...visible.map((row) => fields.map((key) => csvCell(String(row[key] ?? ""))).join(","))].join("\r\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    link.download = "intrn-tracker.csv";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  function sortBy(key: SortKey) {
    if (key === sort) setAscending((current) => !current);
    else { setSort(key); setAscending(true); }
  }

  function sortHeader(key: SortKey, label: string) {
    const active = sort === key;
    return <th aria-sort={active ? ascending ? "ascending" : "descending" : "none"} key={key}>
      <button type="button" className="tr-sort" onClick={() => sortBy(key)}>{label}<span aria-hidden="true">{active ? ascending ? "↑" : "↓" : ""}</span></button>
    </th>;
  }

  return <>
    <header className="tr-heading">
      <div className="tr-title-line"><h1>Tracker</h1><span className="tr-row-count mono">{totalCount.toLocaleString()} roles</span></div>
    </header>
    <div className="tr-toolbar">
      <div className="tr-filters" role="group" aria-label="Filter tracker by status">
        {filters.map((value) => <button className="chip" type="button" key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>
          {labels[value]} <span className="value">{counts[value]}</span>
        </button>)}
      </div>
      <button className="btn tr-export" type="button" onClick={exportCsv}>Export CSV <span aria-hidden="true">↓</span></button>
    </div>
    {message && <p className="error-text tr-message" role="alert">{message}</p>}

    {initialRows.length === 0 && !initialError ? <section className="panel tr-empty">
      <h2>Start your tracker</h2>
      <p>Save a role from the feed and it shows up here.</p>
      <Link className="btn tr-feed-link" href="/">Go to the feed</Link>
    </section> : visible.length === 0 && !initialError ? <p className="tr-no-matches">No {labels[filter].toLowerCase()} roles in your tracker.</p> : <>
      <div className="tr-table-wrap">
        <table className="tr-table">
          <thead><tr>
            {sortHeader("company", "Company")}{sortHeader("title", "Role")}{sortHeader("status", "Status")}{sortHeader("appliedAt", "Applied")}{sortHeader("followUpOn", "Follow up")}{sortHeader("notes", "Notes")}
            <th><span className="tr-static-heading">History</span></th>
          </tr></thead>
          <tbody>{visible.map((row) => {
            const overdue = row.status === "applied" && !!row.followUpOn && row.followUpOn <= todayLocal();
            const saved = savedRows.includes(row.jobId);
            return <tr key={row.jobId}>
              <td className="tr-company" data-label="Company"><span className="tr-initials" aria-hidden="true">{initials(row.company)}</span><span className="tr-company-name">{row.company}</span></td>
              <td className="tr-role" data-label="Role"><a href={row.url} target="_blank" rel="noopener noreferrer">{row.title}<span aria-hidden="true"> ↗</span></a></td>
              <td className="tr-status-cell" data-label="Status"><StatusPill title={row.title} status={row.status} onChange={(status) => update(row.jobId, { status })} /></td>
              <td className="tr-date" data-label="Applied">{dateValue(row.appliedAt) && <time className="mono" dateTime={row.appliedAt ?? undefined}>{dateValue(row.appliedAt)}</time>}</td>
              <td className={`tr-date${overdue ? " tr-overdue" : ""}`} data-label="Follow up">{dateValue(row.followUpOn) && <time className="mono" dateTime={row.followUpOn ?? undefined}>{dateValue(row.followUpOn)}</time>}</td>
              <td className="tr-notes" data-label="Notes"><div className="tr-note-wrap"><input className="input" aria-label={`Notes for ${row.title}`} defaultValue={row.notes ?? ""} maxLength={5000} onBlur={(event) => { if (event.currentTarget.value !== (row.notes ?? "")) update(row.jobId, { notes: event.currentTarget.value }); }} placeholder="Add a note…" />
                <span className={`tr-saved${saved ? " is-visible" : ""}`} aria-live="polite">Saved</span></div></td>
              <td className="tr-history-cell" data-label="History"><HistoryPopover events={row.events} title={row.title} /></td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      {hasMore && <div className="tr-load-more"><button className="btn" type="button" disabled={loadingMore} onClick={loadMore}>{loadingMore ? "Loading…" : "Load more"}</button></div>}
    </>}
  </>;
}
