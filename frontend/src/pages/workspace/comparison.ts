import type { StaffingOption } from "../../types";

/** Compare the same roster even if a recommendation has moved it to another position. */
export function scheduleDifference(options: StaffingOption[]) {
  const rosters = new Map<string, StaffingOption[]>();
  for (const team of options) {
    const ids = new Set(team.assignments.map((a) => a.person_id));
    if (ids.size < 2) continue;
    const key = [...ids].sort().join(",");
    const group = rosters.get(key) ?? [];
    group.push(team);
    rosters.set(key, group);
  }
  for (const group of rosters.values()) {
    if (group.length < 2) continue;
    group.sort((a, b) => a.key.localeCompare(b.key));
    // Prefer the incoming person's actual start over the previous person's last day.
    for (const field of ["start_date", "end_date", "fte"] as const) {
      for (const person of group[0].assignments) {
        const slots = group.map((team) => team.assignments.filter((a) => a.person_id === person.person_id));
        if (slots.some((s) => s.length !== 1)) continue;
        const values = slots.map(([slot]) => slot[field]);
        if (new Set(values).size > 1) {
          return { name: person.full_name, field, keys: group.map((team) => team.key), values };
        }
      }
    }
  }
  return null;
}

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
