import type { StaffingOption } from "../../types";

/** A name search may point to a team but cannot add a person to its schedule. */
export function teamsWithPerson(options: StaffingOption[], personId: number) {
  return options.map((team) => ({
    team,
    slots: team.assignments.filter((a) => a.person_id === personId),
  })).filter(({ slots }) => slots.length > 0);
}

/** Re-ranking may change the display order, wording and evidence. Only keep the same schedule. */
export function selectedTeam(selected: StaffingOption, options: StaffingOption[]) {
  const team = options.find((option) => option.key === selected.key);
  if (!team || team.assignments.length !== selected.assignments.length) return undefined;
  const unchanged = selected.assignments.every((a) => team.assignments.some((b) =>
    a.person_id === b.person_id && a.start_date === b.start_date &&
    a.end_date === b.end_date && a.fte === b.fte,
  ));
  return unchanged ? team : undefined;
}
