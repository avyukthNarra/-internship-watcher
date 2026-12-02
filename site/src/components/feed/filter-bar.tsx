"use client";

import { useEffect, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { CATEGORIES, type Category } from "@/lib/classify";
import { feedHref, POSTED_OPTIONS, TERM_OPTIONS, type FeedFilters } from "@/lib/feed";
import { SearchIcon } from "@/components/shell/icons";
import { FilterChip } from "./filter-chip";

function categoryValue(cats: Category[]) {
  if (!cats.length) return "Any";
  return cats.length > 2 ? `${cats.slice(0, 2).join(", ")} +${cats.length - 2}` : cats.join(", ");
}

export function FilterBar({ filters, openSearch }: { filters: FeedFilters; openSearch: boolean }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [q, setQ] = useState(filters.q);
  const [loc, setLoc] = useState(filters.loc);
  const go = (patch: Partial<FeedFilters>) => startTransition(() => router.push(feedHref(filters, patch), { scroll: false }));

  useEffect(() => {
    if (!openSearch) return;
    document.body.setAttribute("data-search-open", "");
    document.getElementById("feed-search")?.focus();
  }, [openSearch]);

  function toggleCategory(category: Category) {
    const cats = filters.cats.includes(category) ? filters.cats.filter((c) => c !== category) : [...filters.cats, category];
    go({ cats });
  }

  const locationValue = filters.remote ? (filters.loc ? `${filters.loc} · Remote` : "Remote") : filters.loc || "Any";
  return <div className="filter-bar" aria-busy={pending}>
    <form role="search" className="search-field" onSubmit={(event) => { event.preventDefault(); go({ q: q.trim() }); }}>
      <SearchIcon size={15} />
      <label htmlFor="feed-search" className="sr-only">Search roles</label>
      <input id="feed-search" type="search" value={q} onChange={(event) => setQ(event.target.value)} placeholder="ml intern texas summer 2027" maxLength={120} autoComplete="off" enterKeyHint="search" />
    </form>
    <div className="chip-row">
      <button type="button" className="chip" aria-pressed={filters.top} onClick={() => go({ top: !filters.top })}>★ Your companies<span className="desktop-only" style={{ display: "contents" }}>&nbsp;only</span></button>
      <FilterChip label="Category" value={categoryValue(filters.cats)} active={filters.cats.length > 0}>
        {() => <>
          <div className="popover-title">Role category</div>
          {CATEGORIES.map((category) => <label className="option" key={category}>
            <input type="checkbox" checked={filters.cats.includes(category)} onChange={() => toggleCategory(category)} />{category}
          </label>)}
          {filters.cats.length > 0 && <div className="popover-actions"><button type="button" className="link-btn" onClick={() => go({ cats: [] })}>Clear</button></div>}
        </>}
      </FilterChip>
      <FilterChip label="Posted" value={filters.posted} active={filters.posted !== "45d"}>
        {(close) => <div role="group" aria-label="Posted within">
          <div className="popover-title" aria-hidden="true">Posted within</div>
          {POSTED_OPTIONS.map((posted) => <button type="button" className="option option-btn mono" key={posted} aria-pressed={filters.posted === posted} onClick={() => { go({ posted }); close(); }}>{posted}</button>)}
        </div>}
      </FilterChip>
      <FilterChip label="Term" value={filters.term || "Any"} active={Boolean(filters.term)}>
        {(close) => <div role="group" aria-label="Term">
          <div className="popover-title" aria-hidden="true">Term</div>
          {[...TERM_OPTIONS, ""].map((term) => <button type="button" className="option option-btn" key={term || "any"} aria-pressed={filters.term === term} onClick={() => { go({ term }); close(); }}>{term || "Any"}</button>)}
        </div>}
      </FilterChip>
      <FilterChip label="Location" value={locationValue} active={Boolean(filters.loc || filters.remote)}>
        {(close) => <form onSubmit={(event) => { event.preventDefault(); go({ loc: loc.trim() }); close(); }} style={{ display: "grid", gap: 8, padding: 4, width: 240 }}>
          <label className="popover-title" htmlFor="loc-input" style={{ padding: 0 }}>City, state or country</label>
          <input id="loc-input" className="input" value={loc} onChange={(event) => setLoc(event.target.value)} placeholder="Austin, TX" maxLength={80} autoFocus />
          <label className="option" style={{ padding: "4px 0" }}><input type="checkbox" checked={filters.remote} onChange={() => go({ remote: !filters.remote })} />Remote</label>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <button type="button" className="link-btn" onClick={() => { setLoc(""); go({ loc: "", remote: false }); close(); }}>Clear</button>
            <button type="submit" className="btn btn-primary">Apply</button>
          </div>
        </form>}
      </FilterChip>
      {filters.company && <button type="button" className="chip active" onClick={() => go({ company: "" })} aria-label={`Clear company filter ${filters.company}`}>Company <span className="value">{filters.company}</span> ×</button>}
    </div>
  </div>;
}
