import assert from "node:assert/strict";
import test from "node:test";
import { matchingOptions, searchPeople } from "../src/pages/search.ts";

const paris = { person_id: 90, full_name: "Anaïs Nguyen", city: "Paris" };
const lyon = { person_id: 91, full_name: "Anaïs Nguyen", city: "Lyon" };
const people = [paris, lyon, { person_id: 92, full_name: "Hélène Carpentier", city: "Paris" }];

test("matches partial names with or without accents and keeps namesakes distinct", () => {
  assert.deepEqual(searchPeople(people, " ngU   Anais "), [paris, lyon]);
  assert.deepEqual(searchPeople(people, "héLÈne"), [people[2]]);
  assert.deepEqual(searchPeople(people, "helene"), [people[2]]);
});

test("does not list everyone before two characters or match by city", () => {
  for (const query of ["", " a ", "Paris", "Nguyen Hélène"]) {
    assert.deepEqual(searchPeople(people, query), []);
  }
});

test("queue filters find a lead among 100 by partial name and match region codes", () => {
  const leads = Array.from({ length: 100 }, (_, i) => ({ value: String(i), label: `Lead ${i}` }));
  leads[98].label = "Zoé Marchand";
  assert.deepEqual(matchingOptions(leads, "  marc   ZOE "), [leads[98]]);
  assert.equal(matchingOptions(leads, "").length, 100);
  assert.deepEqual(matchingOptions(leads, "no match"), []);
  const region = { value: "NA", code: "NA", label: "North America" };
  assert.deepEqual(matchingOptions([region], "na"), [region]);
});
