"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

const YEAR = 60 * 60 * 24 * 365;
const SESSION = 60 * 30; // the "since your last visit" baseline holds while you keep browsing

function readCookie(name: string) {
  return document.cookie.split("; ").find((part) => part.startsWith(`${name}=`))?.slice(name.length + 1);
}
function writeCookie(name: string, value: string, maxAge: number) {
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=${maxAge}; samesite=lax`;
}

/**
 * Remembers when you last looked at the feed (cookies, so the server can draw the divider) and your time zone
 * (so "Yesterday" is your yesterday). The visit is recorded after 10 seconds on the page or when you leave it.
 * TODO: store last_feed_visit_at on profiles for signed-in users once that column exists.
 */
export function VisitTracker({ serverTz }: { serverTz: string }) {
  const router = useRouter();
  useEffect(() => {
    const baseline = readCookie("intrn_lv_s") ?? readCookie("intrn_lv") ?? "0";
    writeCookie("intrn_lv_s", baseline, SESSION);
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (tz && readCookie("intrn_tz") !== encodeURIComponent(tz)) {
      writeCookie("intrn_tz", tz, YEAR);
      if (tz !== serverTz) router.refresh();
    }
    const mark = () => { writeCookie("intrn_lv", String(Date.now()), YEAR); writeCookie("intrn_lv_s", baseline, SESSION); };
    const timer = window.setTimeout(mark, 10_000);
    const onVisibility = () => { if (document.visibilityState === "hidden") mark(); };
    document.addEventListener("visibilitychange", onVisibility);
    return () => { window.clearTimeout(timer); document.removeEventListener("visibilitychange", onVisibility); };
  }, [router, serverTz]);
  return null;
}
