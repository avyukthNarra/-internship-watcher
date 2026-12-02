"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";
import { initials } from "@/lib/classify";

export function UserMenu({ name, email }: { name: string; email: string }) {
  const router = useRouter();
  const ref = useRef<HTMLDetailsElement>(null);
  const [error, setError] = useState("");
  async function signOut() {
    const { error: signOutError } = await createClient().auth.signOut();
    if (signOutError) { console.error(signOutError); setError("Couldn’t sign out. Try again."); return; }
    ref.current?.removeAttribute("open");
    router.push("/");
    router.refresh();
  }
  return <details className="user-menu desktop-only" ref={ref}>
    <summary aria-label={`Account menu for ${name}`}><span className="avatar" aria-hidden="true">{initials(name)}</span><span className="user-name">{name}</span></summary>
    <div className="menu">
      {email && <div className="menu-meta">{email}</div>}
      <button type="button" className="menu-item" onClick={signOut}>Sign out</button>
      {error && <p className="error-text" role="alert" style={{ margin: "6px 10px" }}>{error}</p>}
    </div>
  </details>;
}
