"use client";

import { useId, useRef, useState } from "react";
import { initials } from "@/lib/classify";
import { createClient } from "@/lib/supabase/client";

export type EffectiveCompany = {
  name: string;
  isDefault: boolean;
  isAdded: boolean;
};

type CompanyListProps = {
  companies: EffectiveCompany[];
  busy: boolean;
  hasOverrides: boolean;
  onRemove: (item: EffectiveCompany) => Promise<void>;
  onAdd: (company: string) => Promise<boolean>;
  onReset: () => Promise<void>;
};

export function CompanyList({
  companies,
  busy,
  hasOverrides,
  onRemove,
  onAdd,
  onReset,
}: CompanyListProps) {
  const [search, setSearch] = useState("");
  const [addInput, setAddInput] = useState("");
  const [addError, setAddError] = useState("");
  const [seenCompanies, setSeenCompanies] = useState<string[]>([]);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const fetchedSeenRef = useRef(false);
  const fetchingSeenRef = useRef(false);
  const listboxId = useId();

  const query = search.trim().toLowerCase();
  const filtered = query
    ? companies.filter((item) => item.name.toLowerCase().includes(query))
    : companies;

  const effectiveLower = new Set(companies.map((c) => c.name.toLowerCase()));
  const addQuery = addInput.trim().toLowerCase();
  const suggestions = seenCompanies
    .filter((name) => !effectiveLower.has(name.toLowerCase()))
    .filter((name) => !addQuery || name.toLowerCase().includes(addQuery))
    .slice(0, 10);
  const showDropdown = dropdownOpen && suggestions.length > 0;

  async function ensureSeenCompaniesLoaded() {
    if (fetchedSeenRef.current || fetchingSeenRef.current) return;
    fetchingSeenRef.current = true;
    try {
      const { data, error } = await createClient()
        .from("feed_jobs")
        .select("company")
        .limit(5000);
      if (error) {
        console.error("Failed to load company suggestions", error);
        return;
      }
      const seenMap = new Map<string, string>();
      for (const row of data ?? []) {
        const clean = row.company?.trim();
        if (!clean) continue;
        const lower = clean.toLowerCase();
        if (!seenMap.has(lower)) seenMap.set(lower, clean);
      }
      const sorted = [...seenMap.values()].sort((a, b) =>
        a.localeCompare(b, undefined, { sensitivity: "base" }),
      );
      setSeenCompanies(sorted);
      fetchedSeenRef.current = true;
    } catch (err) {
      console.error("Failed to load company suggestions", err);
    } finally {
      fetchingSeenRef.current = false;
    }
  }

  async function submitCompany(rawName: string) {
    const trimmed = rawName.trim();
    setAddError("");
    if (!trimmed) return;
    if (trimmed.length > 200) {
      setAddError("Company names must be 200 characters or fewer.");
      return;
    }
    const ok = await onAdd(trimmed);
    if (ok) {
      setAddInput("");
      setActiveIndex(-1);
      setDropdownOpen(false);
    }
  }

  function handleAddKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" && showDropdown) {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % suggestions.length);
      return;
    }
    if (e.key === "ArrowUp" && showDropdown) {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1));
      return;
    }
    if (e.key === "Escape") {
      setDropdownOpen(false);
      setActiveIndex(-1);
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      if (showDropdown && activeIndex >= 0 && suggestions[activeIndex]) {
        void submitCompany(suggestions[activeIndex]);
      } else {
        void submitCompany(addInput);
      }
    }
  }

  const countLabel = query
    ? `${filtered.length} of ${companies.length}`
    : `${companies.length}`;

  return (
    <div className="st-subsection">
      <div className="st-list-head">
        <span className="group-label">Your list</span>
        <span className="st-count">{countLabel}</span>
      </div>

      <input
        type="search"
        className="input"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Filter your companies"
        aria-label="Filter your companies"
      />

      <div className="st-list-scroll" role="region" aria-label="Your companies list">
        {filtered.length === 0 ? (
          <div className="st-list-empty">
            {companies.length === 0
              ? "No companies yet. Turn on a preset or add one below."
              : "No matching companies."}
          </div>
        ) : (
          filtered.map((item) => (
            <div className="st-company-row" key={item.name}>
              <span className="logo-tile" aria-hidden="true">
                {initials(item.name)}
              </span>
              <span className="st-company-name">{item.name}</span>
              {item.isAdded && <span className="tag">Added</span>}
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => void onRemove(item)}
              >
                Remove
              </button>
            </div>
          ))
        )}
      </div>

      <form
        className="st-add-row"
        onSubmit={(e) => {
          e.preventDefault();
          void submitCompany(addInput);
        }}
      >
        <div className="st-add-input-wrap">
          <input
            type="text"
            className="input"
            value={addInput}
            placeholder="Add a company"
            aria-label="Add a company"
            autoComplete="off"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={showDropdown}
            aria-controls={listboxId}
            onFocus={() => {
              setDropdownOpen(true);
              void ensureSeenCompaniesLoaded();
            }}
            onBlur={() => {
              setDropdownOpen(false);
              setActiveIndex(-1);
            }}
            onChange={(e) => {
              setAddInput(e.target.value);
              setAddError("");
              setActiveIndex(-1);
              setDropdownOpen(true);
            }}
            onKeyDown={handleAddKeyDown}
          />
          {showDropdown && (
            <div id={listboxId} className="st-suggestions" role="listbox" aria-label="Companies seen in jobs">
              {suggestions.map((name, idx) => (
                <button
                  key={name}
                  type="button"
                  role="option"
                  aria-selected={idx === activeIndex}
                  data-active={idx === activeIndex ? "true" : undefined}
                  className="st-suggestion"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => void submitCompany(name)}
                >
                  <span>{name}</span>
                  <span className="mono muted">+</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <button type="submit" className="btn btn-primary" disabled={busy || !addInput.trim()}>
          Add
        </button>
      </form>
      {addError && (
        <p className="error-text" role="alert" style={{ margin: 0 }}>
          {addError}
        </p>
      )}

      <div className="st-companies-foot">
        <button
          type="button"
          className="btn"
          disabled={busy || !hasOverrides}
          onClick={() => void onReset()}
        >
          Reset to default
        </button>
        <span className="muted" style={{ fontSize: 12 }}>
          New default companies stay in sync automatically.
        </span>
      </div>
    </div>
  );
}
