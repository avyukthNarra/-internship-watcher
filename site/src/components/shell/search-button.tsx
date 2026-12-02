"use client";

import { usePathname, useRouter } from "next/navigation";
import { SearchIcon } from "./icons";

/** Mobile only: the feed's search box is hidden until this button opens it. */
export function SearchButton() {
  const pathname = usePathname();
  const router = useRouter();
  function open() {
    if (pathname !== "/") { router.push("/?search=1"); return; }
    const opened = document.body.toggleAttribute("data-search-open");
    if (opened) requestAnimationFrame(() => document.getElementById("feed-search")?.focus());
  }
  return <button type="button" className="icon-btn header-search mobile-only" onClick={open} aria-label="Search roles"><SearchIcon size={18} /></button>;
}
