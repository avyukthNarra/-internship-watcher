"use client";

import { useEffect, useRef, useState } from "react";
import type { ApplicationStatus } from "@/lib/database.types";
import { statusLabel } from "./status-pill";

function historyDate(value: string) {
  const date = new Date(value);
  const currentYear = new Date().getFullYear();
  const options: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };
  if (date.getFullYear() !== currentYear) options.year = "numeric";
  return date.toLocaleDateString(undefined, options);
}

export function HistoryPopover({ events, title }: {
  events: { status: ApplicationStatus; at: string }[];
  title: string;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return <div className="tr-history" ref={root}>
    <button className="tr-history-button" type="button" aria-expanded={open} aria-label={`${events.length} changes for ${title}`} onClick={() => setOpen((value) => !value)}>
      {events.length} changes
    </button>
    {open && <div className="tr-history-panel" role="dialog" aria-label={`Status history for ${title}`}>
      {events.length ? events.map((event, index) => <div className="tr-history-item" key={`${event.at}-${index}`}>
        <span>{statusLabel(event.status)}</span><time className="mono" dateTime={event.at}>{historyDate(event.at)}</time>
      </div>) : <p className="tr-history-empty">No status changes yet.</p>}
    </div>}
  </div>;
}
