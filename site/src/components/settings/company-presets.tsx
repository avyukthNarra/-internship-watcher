"use client";

import { COMPANY_TIERS, tierLabel, type CompanyTier } from "@/lib/company-tiers";

type CompanyPresetsProps = {
  effectiveCompanies: string[];
  busy: boolean;
  onToggleTier: (tier: CompanyTier, turnOn: boolean) => void;
};

export function CompanyPresets({ effectiveCompanies, busy, onToggleTier }: CompanyPresetsProps) {
  const effectiveLower = new Set(effectiveCompanies.map((c) => c.toLowerCase()));

  return (
    <div className="st-subsection">
      <span className="group-label">Presets</span>
      <div className="st-presets-grid">
        {COMPANY_TIERS.map((tier) => {
          const isOn = tier.companies.every((c) => effectiveLower.has(c.toLowerCase()));
          const switchId = `st-preset-${tier.slug}`;
          return (
            <div className="st-preset-row" key={tier.slug}>
              <label className="st-preset-name" htmlFor={switchId}>
                {tierLabel(tier)}
              </label>
              <button
                id={switchId}
                type="button"
                role="switch"
                aria-checked={isOn}
                disabled={busy}
                className="st-switch"
                onClick={() => onToggleTier(tier, !isOn)}
              >
                <span className="st-switch-thumb" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
