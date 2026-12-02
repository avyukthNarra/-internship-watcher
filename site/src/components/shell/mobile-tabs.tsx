"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { FeedIcon, SettingsIcon, SignInIcon, TrackerIcon } from "./icons";

export function MobileTabs({ signedIn }: { signedIn: boolean }) {
  const pathname = usePathname();
  const tabs = signedIn
    ? [{ href: "/", label: "Feed", icon: <FeedIcon /> }, { href: "/tracker", label: "Tracker", icon: <TrackerIcon /> }, { href: "/settings", label: "Settings", icon: <SettingsIcon /> }]
    : [{ href: "/", label: "Feed", icon: <FeedIcon /> }, { href: "/login", label: "Sign in", icon: <SignInIcon /> }];
  return <nav aria-label="Main" className="mobile-tabs">
    {tabs.map((tab) => <Link key={tab.href} href={tab.href} aria-current={pathname === tab.href ? "page" : undefined}>{tab.icon}{tab.label}</Link>)}
  </nav>;
}
