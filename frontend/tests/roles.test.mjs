import assert from "node:assert/strict";
import test from "node:test";
import { demoDestination, demoUsers } from "../src/roles.ts";

const users = [
  { role: "account_lead", user_id: 4, full_name: "Rachel Stein" },
  { role: "account_lead", user_id: 3, full_name: "Claire Vasseur" },
  { role: "staffing_manager", user_id: 1, full_name: "Sofia Lindqvist" },
  { role: "leadership", user_id: 2, full_name: "Marc Aubry" },
];
const [lead, manager, reporting] = demoUsers(users, 3);
const request = { id: "102", ownerId: 4, source: manager.id, search: "?region=FR" };

test("the header follows the actual owner even after visiting the dashboard", () => {
  for (const current of [manager, reporting]) {
    const target = demoDestination(lead, current.id, request);
    assert.equal(target.person.user_id, request.ownerId);
    assert.equal(target.to, "/requests/102");
  }
  assert.equal(demoDestination(manager, reporting.id, request).to, "/queue/102?region=FR");
  assert.equal(demoDestination(reporting, manager.id, request).to, "/overview");
});

test("a missing owner never opens a request under the previous identity", () => {
  for (const ownerId of [undefined, 99]) {
    const target = demoDestination(lead, manager.id, { ...request, ownerId });
    assert.equal(target.to, "/requests");
    assert.equal(target.requestId, undefined);
  }
  assert.equal(demoDestination(manager, reporting.id).to, "/queue");
  assert.equal(demoDestination(lead, reporting.id).to, "/requests");
});
