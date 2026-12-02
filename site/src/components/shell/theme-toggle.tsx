"use client";

import { useEffect, useState } from "react";
import { MoonIcon, SunIcon } from "./icons";

export type Theme = "dark" | "light";

export function ThemeToggle({ initial }: { initial: Theme }) {
  const [theme, setTheme] = useState<Theme>(initial);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  function toggle() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=lax`;
    setTheme(next);
  }
  return <button type="button" className="icon-btn theme-toggle" onClick={toggle} aria-label="Toggle light and dark mode" title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
    {theme === "dark" ? <MoonIcon /> : <SunIcon />}
  </button>;
}
