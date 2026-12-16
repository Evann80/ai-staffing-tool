import assert from "node:assert/strict";
import test from "node:test";
import { draftWarning, missingDetails, selectedContractId, skillOptions } from "../src/pages/request/intake.ts";
import { matchingOptions } from "../src/pages/search.ts";

test("customer and contract searches ignore accents and keep dates out of name matches", () => {
  const customer = { value: "40", label: "Élan Céramique" };
  assert.deepEqual(matchingOptions([customer], "Ceram  ELAN"), [customer]);
  const contract = { value: "90", label: "Prévision lot 27", detail: "2027" };
  const other = { value: "91", label: "Prévision lot 60", detail: "2027" };
  assert.deepEqual(matchingOptions([other, contract], "prev 27"), [contract]);
});

test("a skill can only be picked once per need and becomes available again on removal", () => {
  const forecast = { skill_id: 6, name: "Forecasting" };
  const catalog = [forecast, { skill_id: 21, name: "Use-case discovery" }];
  const selected = { ...forecast, required: false, min_level: 2 };
  assert.deepEqual(skillOptions(catalog, [selected]), [{ value: "21", label: "Use-case discovery" }]);
  assert.deepEqual(matchingOptions(skillOptions(catalog, [selected]), "fore"), []);
  assert.deepEqual(matchingOptions(skillOptions(catalog, []), "fore"), [{ value: "6", label: "Forecasting" }]);
});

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

test("an incomplete need names each missing detail and a complete one names none", () => {
  const complete = {
    label: "Scoping", headcount: 1, fte: 0.5, start_date: "2027-01-04", end_date: "2027-01-29",
    region_code: "FR", remote_ok: false, skills: [{ skill_id: 6, name: "Forecasting" }],
  };
  assert.deepEqual(missingDetails(complete), []);
  assert.deepEqual(missingDetails({ ...complete, fte: null, end_date: null, skills: [] }), ["FTE each", "End date", "Skills"]);
});
