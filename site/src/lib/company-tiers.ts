// TODO: move to company_tiers table

export type CompanyTier = {
  slug: string;
  name: string;
  companies: string[];
};

export const COMPANY_TIERS: CompanyTier[] = [
  {
    slug: "big-tech",
    name: "Big Tech",
    companies: [
      "Google",
      "Meta",
      "Apple",
      "Microsoft",
      "Amazon",
      "NVIDIA",
      "Netflix",
      "Salesforce",
      "Adobe",
      "Oracle",
      "IBM",
      "Intel",
      "Uber",
      "Airbnb",
      "LinkedIn",
      "Spotify",
      "Stripe",
      "Snowflake",
    ],
  },
  {
    slug: "quant",
    name: "Quant",
    companies: [
      "Jane Street",
      "Citadel",
      "Hudson River Trading",
      "Two Sigma",
      "Jump Trading",
      "Optiver",
      "IMC Trading",
      "DRW",
      "Five Rings",
      "Akuna Capital",
      "Susquehanna",
      "Tower Research",
      "Virtu Financial",
      "Belvedere Trading",
      "Chicago Trading Co.",
      "Old Mission",
      "PDT Partners",
      "Point72",
      "Squarepoint",
      "WorldQuant",
      "XTX Markets",
      "D. E. Shaw",
    ],
  },
  {
    slug: "ai-labs",
    name: "AI labs",
    companies: [
      "OpenAI",
      "Anthropic",
      "xAI",
      "Cohere",
      "Perplexity",
      "Scale AI",
      "Hugging Face",
      "Together AI",
      "Character.AI",
      "Runway",
      "ElevenLabs",
      "Poolside",
      "Physical Intelligence",
      "World Labs",
    ],
  },
  {
    slug: "texas",
    name: "Texas",
    companies: [
      "Tesla",
      "Apptronik",
      "Saronic",
      "Oracle",
      "AMD",
      "Applied Materials",
      "NXP Semiconductors",
      "Arm",
      "Lockheed Martin",
      "L3Harris Technologies",
      "SpaceX",
    ],
  },
];

export function tierLabel(t: CompanyTier): string {
  return `${t.name} · ${t.companies.length}`;
}
