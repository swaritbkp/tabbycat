import { test } from "node:test";
import assert from "node:assert/strict";
import { BadInput, parseFacts } from "../src/facts.ts";

test("keeps only the five confirmed answers", () => {
  const f = parseFacts({ age: { value: 34 }, spend: { value: 60000, period: "month" }, save: { value: 15000, period: "year" },
    saved: { value: 0 }, stop: { value: 55 } });
  assert.deepEqual(Object.keys(f).sort(), ["age", "save", "saved", "spend", "stop"]);
  assert.equal(f.save?.period, "year");
});

test("never takes a name, email, phone or anything else", () => {
  for (const extra of ["name", "email", "phone", "equity", "notes"]) {
    assert.throws(() => parseFacts({ age: { value: 34 }, [extra]: { value: 1 } }), BadInput, extra);
  }
  assert.throws(() => parseFacts({ age: { value: 34, note: "Asha" } }), BadInput);
});

test("refuses values outside what Hello60 asks", () => {
  assert.throws(() => parseFacts({ age: { value: 12 } }), BadInput);
  assert.throws(() => parseFacts({ stop: { value: 90 } }), BadInput);
  assert.throws(() => parseFacts({ age: { value: 34.5 } }), BadInput);
  assert.throws(() => parseFacts({ spend: { value: -1, period: "month" } }), BadInput);
  assert.throws(() => parseFacts({ spend: { value: 60000 } }), BadInput, "spend needs a period");
  assert.throws(() => parseFacts({ saved: { value: 5, period: "month" } }), BadInput, "savings have no period");
  assert.throws(() => parseFacts({ spend: { value: 60000, period: "week" } }), BadInput);
  assert.throws(() => parseFacts({ spend: { value: "60k", period: "month" } }), BadInput);
  assert.throws(() => parseFacts([]), BadInput);
  assert.throws(() => parseFacts({}), BadInput, "nothing to remember");
});

test("the shares answer is the sixth, and only its four choices or not sure", () => {
  assert.deepEqual(parseFacts({ equity: { value: "about_half" } }), { equity: { value: "about_half" } });
  for (const v of ["most", "hardly_any", "about_a_quarter", "not_sure"]) assert.ok(parseFacts({ equity: { value: v } }).equity);
  assert.throws(() => parseFacts({ equity: { value: "all of it, I am Asha" } }), BadInput);
  assert.throws(() => parseFacts({ equity: { value: 50 } }), BadInput);
  assert.throws(() => parseFacts({ age: { value: "about_half" } }), BadInput);
});
