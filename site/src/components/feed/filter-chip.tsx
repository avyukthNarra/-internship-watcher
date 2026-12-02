"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ChevronIcon } from "@/components/shell/icons";

/** A chip button that opens a small popover. Closes on outside click and Escape. */
export function FilterChip({ label, value, active, children }: { label: string; value: string; active: boolean; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  useEffect(() => {
    if (!open) return;
    const onDown = (event: PointerEvent) => { if (!wrap.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);
  const close = () => { setOpen(false); button.current?.focus(); };
  return <div className="chip-wrap" ref={wrap} onKeyDown={(event) => { if (event.key === "Escape" && open) { event.stopPropagation(); close(); } }}>
    <button ref={button} type="button" className={`chip${active ? " active" : ""}`} aria-expanded={open} aria-controls={open ? panelId : undefined} onClick={() => setOpen(!open)}>
      {label} <span className="value">{value}</span><ChevronIcon />
    </button>
    {open && <div className="popover" id={panelId} role="dialog" aria-label={`${label} filter`}>{children(close)}</div>}
  </div>;
}
