import assert from "node:assert/strict";
import test from "node:test";
import { draftWarning, selectedContractId } from "../src/pages/request/intake.ts";

test("delivery accepts the first or newly selected contract only from the loaded customer", () => {
  const pilot = { contract_id: 90 };
  const renewal = { contract_id: 91 };
  assert.equal(selectedContractId("", []), null);
  assert.equal(selectedContractId("", [pilot]), 90);
  assert.equal(selectedContractId("", [pilot, renewal]), null);
  assert.equal(selectedContractId("91", [pilot, renewal]), 91);
  assert.equal(selectedContractId("91", undefined), null);
  assert.equal(selectedContractId("91", [pilot]), null);
});

test("a draft stays editable and flags a change to its customer, engagement, contract or message", () => {
  const input = { customer_id: 39, engagement_type: "delivery", contract_id: 90, raw_text: "Claims search" };
  assert.equal(draftWarning(undefined, input), null);
  assert.equal(draftWarning(input, { ...input }), null);
  assert.match(draftWarning(input, { ...input, customer_id: 43, contract_id: null }), /customer/);
  assert.match(draftWarning(input, { ...input, engagement_type: "pre_sales", contract_id: null }), /engagement/);
  assert.match(draftWarning(input, { ...input, contract_id: 91 }), /contract/);
  assert.match(draftWarning(input, { ...input, raw_text: "Search and retrieval" }), /message/);
});
