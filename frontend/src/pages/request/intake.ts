import type { AnalyzeIn, Contract, LineSkill, Skill } from "../../types";
import type { LineValues } from "./LineFields";

/** Search only skills that have not already been set on this need. */
export function skillOptions(catalog: Skill[], chosen: LineSkill[]) {
  const added = new Set(chosen.map((skill) => skill.skill_id));
  return catalog.filter((skill) => !added.has(skill.skill_id))
    .map((skill) => ({ value: String(skill.skill_id), label: skill.name }));
}

/** Only submit a contract from the current customer's loaded list. */
export function selectedContractId(selection: string, contracts?: Contract[]): number | null {
  if (!selection && contracts?.length === 1) return contracts[0].contract_id;
  return contracts?.find((item) => String(item.contract_id) === selection)?.contract_id ?? null;
}

export function draftWarning(previous: AnalyzeIn | undefined, current: AnalyzeIn) {
  if (!previous) return null;
  if (previous.customer_id !== current.customer_id) return "This draft was made for a different customer.";
  if (previous.engagement_type !== current.engagement_type) return "The engagement has changed since analysis.";
  if (previous.contract_id !== current.contract_id) return "This draft was made for a different contract.";
  if (previous.raw_text !== current.raw_text) return "Your message has changed since analysis.";
  return null;
}

/** Name what a need still lacks, with the labels of the form. */
export function missingDetails(line: LineValues) {
  const fields: [unknown, string][] = [
    [line.headcount, "People"], [line.fte, "FTE each"], [line.start_date, "Start date"],
    [line.end_date, "End date"], [line.region_code, "Region"], [line.skills.length, "Skills"],
  ];
  return fields.filter(([value]) => !value).map(([, name]) => name);
}
