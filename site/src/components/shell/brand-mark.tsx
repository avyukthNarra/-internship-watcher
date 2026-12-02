import { BRAND } from "@/lib/brand";

export function BrandMark({ size = 28 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
    <path d="M3 30h8l5-10 5 6 6-14 5 8h5" stroke="var(--accent)" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M27 12l-3-3h6z" fill="var(--accent)" />
  </svg>;
}

export function BrandWord() {
  return <span className="brand-word">{BRAND}<span aria-hidden="true"> ▲</span></span>;
}
