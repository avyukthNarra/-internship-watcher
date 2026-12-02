// Small stroke icons shared by the shell and feed. Decorative: callers supply the accessible label.
type Props = { size?: number };
const base = (size: number) => ({ width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true });

export const SearchIcon = ({ size = 16 }: Props) => <svg {...base(size)}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>;
export const MoonIcon = ({ size = 16 }: Props) => <svg {...base(size)}><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" /></svg>;
export const SunIcon = ({ size = 16 }: Props) => <svg {...base(size)}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>;
export const ChevronIcon = ({ size = 12 }: Props) => <svg {...base(size)}><path d="m6 9 6 6 6-6" /></svg>;
export const FeedIcon = ({ size = 20 }: Props) => <svg {...base(size)}><path d="M4 6h16M4 12h16M4 18h10" /></svg>;
export const TrackerIcon = ({ size = 20 }: Props) => <svg {...base(size)}><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M4 10h16M10 10v10" /></svg>;
export const SettingsIcon = ({ size = 20 }: Props) => <svg {...base(size)}><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></svg>;
export const SignInIcon = ({ size = 20 }: Props) => <svg {...base(size)}><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3" /></svg>;
