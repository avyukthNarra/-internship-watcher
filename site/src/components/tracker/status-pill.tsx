"use client";

import { statuses } from "@/lib/utils";
import type { ApplicationStatus } from "@/lib/database.types";

const labels: Record<ApplicationStatus, string> = {
  saved: "Saved",
  applied: "Applied",
  interviewing: "Interviewing",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};

export function StatusPill({ title, status, onChange }: {
  title: string;
  status: ApplicationStatus;
  onChange: (status: ApplicationStatus) => void;
}) {
  return <span className={`tr-status tr-status-${status}`}>
    <select aria-label={`Status for ${title}`} value={status} onChange={(event) => onChange(event.target.value as ApplicationStatus)}>
      {statuses.map((value) => <option value={value} key={value}>{labels[value]}</option>)}
    </select>
  </span>;
}

export function statusLabel(status: ApplicationStatus) {
  return labels[status];
}
