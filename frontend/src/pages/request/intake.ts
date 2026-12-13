import type { AnalyzeIn, Contract } from "../../types";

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
