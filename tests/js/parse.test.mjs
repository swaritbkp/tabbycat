// Unit tests for the chat's reading of amounts and ages (hello60/static/parse.js). Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const P = require("../../hello60/static/parse.js");
const { readMoney, readAge, QUESTIONY } = P;

const cases = [
  ["45k", 45000, true, null],
  ["about 45k a month", 45000, true, "month"],
  ["₹30,000", 30000, true, null],
  ["Rs. 1,20,000 per month", 120000, true, "month"],
  ["1.5L", 150000, true, null],
  ["1.5 lakh", 150000, true, null],
  ["2.5 lakhs", 250000, true, null],
  ["dedh lakh", 150000, true, null],
  ["dhai lakh", 250000, true, null],
  ["sava lakh", 125000, true, null],
  ["15 thousand", 15000, true, null],
  ["1 crore", 1e7, true, null],
  ["2 cr", 2e7, true, null],
  ["18 LPA", 1800000, true, "year"],
  ["6 lakh a year", 600000, true, "year"],
  ["50000 yearly", 50000, true, "year"],
  ["2 kids and we spend 40k", 40000, true, null],
  ["nil", 0, true, null],
  ["nothing yet", 0, true, null],
  ["none", 0, true, null],
  ["0", 0, true, null],
  ["my CTC is 18 lakh", 1800000, true, "year"],
  ["20-25k", 22500, true, null],
  ["40 to 50 thousand a month", 45000, true, "month"],
];
for (const [text, value, sure, period] of cases) {
  test(`reads "${text}"`, () => {
    const r = readMoney(text);
    assert.ok(r, "no amount found");
    assert.equal(r.value, value);
    assert.equal(r.sure, sure);
    assert.equal(r.period, period);
  });
}

test("a bare small number asks thousand or lakh", () => {
  const r = readMoney("30");
  assert.equal(r.sure, false);
  assert.equal(r.value, 30);
});

test("no idea is not zero, and words alone are not an amount", () => {
  assert.equal(readMoney("no idea"), null);
  assert.equal(readMoney("what is a good SIP?"), null);
});

test("the text sent to the server keeps the unit in words", () => {
  assert.equal(readMoney("45k").text, "45 thousand");
  assert.equal(readMoney("1.5L").text, "1.5 lakh");
  assert.equal(readMoney("dedh lakh").text, "1.5 lakh");
});

test("ages", () => {
  assert.equal(readAge("I'm 29"), 29);
  assert.equal(readAge("29yrs"), 29);
  assert.equal(readAge("about 55 maybe"), 55);
  assert.equal(readAge("not sure"), null);
  assert.equal(readAge("1985"), null);
});

test("questions are spotted", () => {
  assert.ok(QUESTIONY.test("what is a good SIP amount"));
  assert.ok(QUESTIONY.test("should I prepay my loan?"));
  assert.ok(!QUESTIONY.test("45k"));
});

test("a range is marked so the chat can say it took the middle", () => {
  assert.equal(readMoney("20-25k").range, true);
  assert.equal(readMoney("45k").range, undefined);
});

// Pankaj 2: income is noticed so it is never saved as spending or saving
test("income is not spending", () => {
  for (const t of ["CTC 18 lakh", "I earn 30 to 40k", "salary is 1.2 lakh", "take home 85k", "18 LPA", "main 50k kamata hoon"]) assert.ok(P.isIncome(t), t);
  for (const t of ["45k", "we spend about 60k", "1.5 lakh on everything"]) assert.ok(!P.isIncome(t), t);
});

// Pankaj 7: typed skip / no idea / nothing, and corrections
test("skip words stay unknown, nothing is zero", () => {
  for (const t of ["skip", "no idea", "Not sure", "don't know", "pata nahi", "idk"]) assert.ok(P.SKIP.test(t), t);
  assert.equal(P.readMoney("nothing").value, 0);
  assert.equal(P.readMoney("nothing yet").value, 0);
  assert.ok(!P.SKIP.test("nothing"));
});
test("corrections name the answer they change", () => {
  assert.deepEqual(P.readCorrection("actually I spend 60k"), { field: "spend", raw: "actually I spend 60k" });
  assert.equal(P.readCorrection("sorry, I save 25k a month").field, "save");
  assert.equal(P.readCorrection("actually savings so far are 4 lakh").field, "saved");
  assert.equal(P.readCorrection("sorry I'm 32").field, "age");
  assert.equal(P.readCorrection("actually I want to retire at 50").field, "stop");
  assert.equal(P.readCorrection("I spend 60k"), null);          // no correction word: a normal answer
  assert.equal(P.readCorrection("actually I spend a lot"), null);  // no amount: nothing to change
});
