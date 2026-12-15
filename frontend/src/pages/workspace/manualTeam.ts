import type { ManualMemberPreview, ManualPreviewOut, ManualStageIn, ManualWarning } from "../../types";

/** Add a person to the manual team basket or remove them if already selected, preserving order. */
export function toggleManualPerson(ids: number[], personId: number): number[] {
  return ids.includes(personId) ? ids.filter((id) => id !== personId) : [...ids, personId];
}

/** Idempotently remove a person from the manual team basket (safe against double-clicks). */
export function removeManualPerson(ids: number[], personId: number): number[] {
  return ids.filter((id) => id !== personId);
}

/** Filter preview members to the active line and current basket so removed items vanish immediately. */
export function visibleManualMembers(
  preview: ManualPreviewOut | null,
  lineId: number,
  personIds: number[],
): ManualMemberPreview[] {
  if (!preview || preview.line_id !== lineId) return [];
  const active = new Set(personIds);
  return preview.members.filter((member) => active.has(member.person.person_id));
}

/** Short human badge label for a manual team warning. */
export function warningBadgeLabel(kind: ManualWarning["kind"]): string {
  switch (kind) {
    case "skill_gap":
      return "Skill gap";
    case "remote":
      return "Remote";
    case "partial":
      return "Partial";
    case "no_capacity":
      return "No capacity";
    case "redundant":
      return "Redundant";
  }
}

/** Styling classes for a manual team warning badge. Red marks what prevents staging. */
export function warningBadgeClass(kind: ManualWarning["kind"]): string {
  if (kind === "no_capacity" || kind === "skill_gap") return "bg-conflict-bg text-conflict";
  if (kind === "redundant") return "bg-subtle text-muted";
  return "bg-needs-info-bg text-needs-info";
}

/** Explicit committing label announcing replacement and/or remote enablement. */
export function stageButtonLabel(preview: ManualPreviewOut | null): string {
  const replaces = (preview?.replaces?.length ?? 0) > 0;
  const remote = !!preview?.enables_remote;
  if (replaces && remote) return "Replace & enable remote";
  if (remote) return "Stage & enable remote";
  if (replaces) return "Replace team";
  return "Stage manual team";
}

/** Build the POST /manual-stage request body from a reviewed server preview. */
export function buildManualStagePayload(preview: ManualPreviewOut): ManualStageIn {
  return {
    event_id: preview.event_id,
    include_remote: preview.enables_remote,
    assignments: preview.assignments.map((slot) => ({
      person_id: slot.person_id,
      start_date: slot.start_date,
      end_date: slot.end_date,
      fte: slot.fte,
    })),
  };
}
