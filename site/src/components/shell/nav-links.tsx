"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export function NavLinks({ signedIn }: { signedIn: boolean }) {
  const pathname = usePathname();
  const links = [{ href: "/", label: "Feed" }, ...(signedIn ? [{ href: "/tracker", label: "Tracker" }, { href: "/settings", label: "Settings" }] : [])];
  return <nav aria-label="Main" className="main-nav desktop-only">
    {links.map((link) => <Link key={link.href} href={link.href} aria-current={pathname === link.href ? "page" : undefined}>{link.label}</Link>)}
  </nav>;
}
