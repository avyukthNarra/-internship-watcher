"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { createClient } from "@/lib/supabase/client";
import { sinceLabel, timeGroup, type TimeGroup } from "@/lib/classify";
import { feedHref, fetchFeedPage, type FeedFilters, type FeedRow } from "@/lib/feed";
import { PAGE_SIZE } from "@/lib/utils";
import { JobRow } from "./job-row";

type Props = {
  initialRows: FeedRow[]; filters: FeedFilters; total: number; userId: string | null; topCompanies: string[];
  now: number; tz: string; lastVisit: number | null; newCount: number | null; loginHref: string;
};

type Section = { label: TimeGroup; rows: FeedRow[]; split: number | null };

function likeEscape(value: string) { return value.replace(/[\\%_]/g, "\\$&"); }

export function FeedList({ initialRows, filters, total, userId, topCompanies, now, tz, lastVisit, newCount, loginHref }: Props) {
  const [rows, setRows] = useState(initialRows);
  const [top, setTop] = useState(() => new Set(topCompanies.map((name) => name.toLowerCase())));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const hasMore = rows.length < total;

  // The divider sits after the last row that is newer than the last visit, once older rows are loaded below it.
  const lastNew = lastVisit ? rows.findLastIndex((row) => new Date(row.firstSeen).getTime() > lastVisit) : -1;
  const dividerAt = lastNew >= 0 && lastNew < rows.length - 1 ? lastNew : null;

  const sections = useMemo(() => {
    const out: Section[] = [];
    rows.forEach((row, index) => {
      const label = timeGroup(row.firstSeen, now, tz);
      let section = out[out.length - 1];
      if (!section || section.label !== label) { section = { label, rows: [], split: null }; out.push(section); }
      section.rows.push(row);
      if (index === dividerAt) section.split = section.rows.length;
    });
    return out;
  }, [rows, now, tz, dividerAt]);

  async function loadMore() {
    setLoading(true); setError("");
    const result = await fetchFeedPage(createClient(), filters, { now, topCompanies, userId, offset: rows.length });
    if (result.error) setError(result.error);
    else setRows((current) => { const seen = new Set(current.map((row) => row.id)); return [...current, ...result.rows.filter((row) => !seen.has(row.id))]; });
    setLoading(false);
  }

  async function toggleStar(company: string) {
    if (!userId) return;
    const key = company.toLowerCase();
    const wasTop = top.has(key);
    const flip = (on: boolean) => setTop((current) => { const next = new Set(current); if (on) next.add(key); else next.delete(key); return next; });
    flip(!wasTop); setError("");
    const supabase = createClient();
    let failed = false;
    if (wasTop) {
      // Defaults are stored in mixed case ("tesla", "Tesla"), and the list view compares exactly, so hide every spelling.
      const defaults = await supabase.from("default_top_companies").select("name").ilike("name", likeEscape(company));
      if (defaults.error) { console.error(defaults.error); flip(wasTop); setError("Couldn’t update your companies. Try again."); return; }
      const names = [...new Set([company, ...(defaults.data ?? []).map((row) => row.name)])];
      const result = await supabase.from("user_top_company_overrides").upsert(names.map((name) => ({ user_id: userId, company: name, action: "remove" as const })), { onConflict: "user_id,company" });
      failed = Boolean(result.error);
    } else {
      const cleared = await supabase.from("user_top_company_overrides").delete().eq("user_id", userId).eq("action", "remove").ilike("company", likeEscape(company));
      if (cleared.error) { console.error(cleared.error); flip(wasTop); setError("Couldn’t update your companies. Try again."); return; }
      const result = await supabase.from("user_top_company_overrides").upsert({ user_id: userId, company, action: "add" }, { onConflict: "user_id,company" });
      failed = Boolean(result.error);
    }
    if (failed) { flip(wasTop); setError("Couldn’t update your companies. Try again."); }
  }

  const rowProps = (row: FeedRow) => ({
    row, now, preferredTerm: filters.term, isTop: top.has(row.company.toLowerCase()), userId, loginHref,
    moreHref: feedHref({ ...filters, company: row.company, top: false, q: "" }), onToggleStar: userId ? toggleStar : null,
  });
  const divider = <div className="since-divider" role="separator">↑ {(newCount ?? lastNew + 1).toLocaleString("en-US")} new since your last visit{lastVisit ? ` · ${sinceLabel(lastVisit, now)}` : ""}</div>;

  return <>
    {error && <p className="notice error" role="alert" style={{ marginTop: 16 }}>{error}</p>}
    {sections.map((section, index) => {
      const first = section.split === null ? section.rows : section.rows.slice(0, section.split);
      const rest = section.split === null ? [] : section.rows.slice(section.split);
      return <section className="time-group" key={`${section.label}-${index}`} aria-label={section.label}>
        <div className="group-head"><span className="group-label">{section.label}</span><span className="mono">{section.rows.length}</span></div>
        <div className="row-list">{first.map((row) => <JobRow key={row.id} {...rowProps(row)} />)}</div>
        {section.split !== null && divider}
        {rest.length > 0 && <div className="row-list">{rest.map((row) => <JobRow key={row.id} {...rowProps(row)} />)}</div>}
      </section>;
    })}
    {hasMore && <div className="load-more">
      <button type="button" className="btn btn-lg" onClick={loadMore} disabled={loading}>{loading ? "Loading…" : `Load ${Math.min(PAGE_SIZE, total - rows.length)} more`}</button>
      <span className="muted mono" style={{ fontSize: 12 }}>{rows.length.toLocaleString("en-US")} of {total.toLocaleString("en-US")}</span>
    </div>}
    {!hasMore && rows.length > PAGE_SIZE && <p className="muted" style={{ textAlign: "center", marginTop: 24, fontSize: 13 }}>That’s every match. <Link className="accent-text" href={feedHref(filters, { posted: "45d" })}>Widen the posted window</Link> for more.</p>}
  </>;
}
