import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createMemoryRecord, readBitemporalEnvelope, readMemoryProvenance } from "@future-agi/omega-memory";
import { ASHA, tempStore } from "./helpers.ts";
import { PersonMemory } from "../src/memory.ts";
import { createJournal } from "../src/journal.ts";
import { BadInput, parseExtras } from "../src/facts.ts";

const EXTRAS = {
  dependants: { count: 2, youngest_age: 4 },
  city: { tier: "metro", name: "Pune" },
  goals: [{ kind: "child_education", cost: 2500000, years: 14 }],
  pledge: { pct: 0.1, month: "Apr" },
  risk: { name: "balanced" },
  holdings: ["equity_funds"],
  topics: ["term_cover", "sip_step_up"],
} as const;

function setup(clock = { t: Date.parse("2026-12-31T10:00:00Z") }) {
  const t = tempStore();
  const store = t.open();
  const journal = createJournal({ filePath: join(t.dir, "journal.jsonl"), key: t.key, now: () => clock.t });
  const m = new PersonMemory(store, { codeTtlMs: 30 * 86400_000, now: () => clock.t, journal });
  return { t, store, m, clock, journal };
}

test("extras are structured only: numbers, short ids and choices; anything else is refused", () => {
  assert.deepEqual(parseExtras(EXTRAS), EXTRAS);
  for (const bad of [
    { name: "Asha" }, { city: { tier: "metro", name: "asha@example.com" } }, { city: { tier: "village" } },
    { goals: [{ kind: "a house", cost: 1, years: 1 }] }, { goals: [{ kind: "home", cost: 1, years: 1, note: "x" }] },
    { topics: ["call me on 98765"] }, { pledge: { pct: 0.9, month: "Apr" } }, { dependants: { count: 3, phone: 1 } },
    { holdings: Array.from({ length: 13 }, (_, i) => `kind_${i}`) },
    { holdings: [{ category: "equity_funds", amount: 400000 }] },
  ]) assert.throws(() => parseExtras(bad), BadInput, JSON.stringify(bad));
});

test("a saved record carries Omega's provenance header and a bitemporal envelope, and per-key times", async () => {
  const { t, store, m, clock } = setup();
  const { personId } = await m.save(undefined, ASHA, EXTRAS);
  clock.t += 86400_000;
  await m.save(personId, { spend: { value: 70000, period: "month" } });
  const p = await m.profile(personId);
  assert.equal(p.since.spend, "2027-01-01T10:00:00.000Z", "spend was told again a day later");
  assert.equal(p.since.age, "2026-12-31T10:00:00.000Z", "age keeps the day it was first told");
  assert.deepEqual(p.extras.city, EXTRAS.city);
  const newest = (await store.list("user", { identity: { ownerId: personId } })).find((r) => r.metadata?.revision === 2)!;
  assert.equal(readMemoryProvenance(newest)?.source, "conversation");
  const env = readBitemporalEnvelope(newest.metadata);
  assert.equal(env?.coverage, "asserted");
  assert.equal(env?.supersedes, p.previous && (await store.list("user", { identity: { ownerId: personId } })).find((r) => r.metadata?.revision === 1)!.id);
  t.done();
});

test("saving what is already kept writes nothing and says nothing changed", async () => {
  const { t, store, m } = setup();
  const { personId } = await m.save(undefined, ASHA);
  const before = await store.list("user");
  const r = await m.save(personId, { age: ASHA.age });
  assert.deepEqual(r.saved, []);
  assert.equal((await store.list("user")).length, before.length);
  t.done();
});

test("forgetting an extra erases it from every revision, the earlier one included", async () => {
  const { t, store, m } = setup();
  const { personId } = await m.save(undefined, ASHA, EXTRAS);
  await m.save(personId, { spend: { value: 70000, period: "month" } });
  const r = await m.forget(personId, "city");
  assert.deepEqual(r, { slot: "city", found: true, verified: true });
  const p = await m.profile(personId);
  assert.equal(p.extras.city, undefined);
  assert.equal(p.previous, null, "after a forget no earlier revision is left to hold it");
  assert.ok(!JSON.stringify(await store.list("user")).includes("Pune"));
  assert.ok(!JSON.stringify(await store.listOperations()).includes("Pune"), "scrubbed from the store's own log too");
  t.done();
});

test("a device token brings the same person back; a new one replaces it, and forgetting it keeps the answers", async () => {
  const { t, m } = setup();
  const { personId } = await m.save(undefined, ASHA);
  const first = await m.issueDevice(personId);
  assert.match(first.token, /^d_[A-Za-z0-9_-]{43}$/);
  assert.equal((await m.recallDevice(first.token))?.personId, personId);
  const second = await m.issueDevice(personId);
  assert.equal(await m.recallDevice(first.token), null, "the older device stops working");
  assert.equal((await m.recallDevice(second.token))?.personId, personId);
  assert.equal(await m.recallDevice("d_" + "A".repeat(43)), null);
  assert.equal((await m.forgetDevice(personId)).verified, true);
  assert.equal(await m.recallDevice(second.token), null);
  assert.deepEqual((await m.facts(personId)).age, ASHA.age);
  t.done();
});

test("the device token, like the code, is kept only as a hash and expires", async () => {
  const { t, m, clock } = setup();
  const { personId } = await m.save(undefined, ASHA);
  const { token } = await m.issueDevice(personId);
  assert.ok(!readFileSync(t.file, "utf8").includes(token.slice(2)));
  clock.t += 31 * 86400_000;
  assert.equal(await m.recallDevice(token), null);
  t.done();
});

test("the export is one person's Omega portable bundle, verifies offline, and never holds a code or device hash", async () => {
  const { t, m } = setup();
  const { personId } = await m.save(undefined, ASHA, EXTRAS);
  await m.issueCode(personId);
  await m.issueDevice(personId);
  const other = await m.save(undefined, { age: { value: 50 } });
  const e = await m.export(personId);
  assert.equal(e.verified, true);
  assert.equal(e.violations, 0);
  assert.equal(e.records, 1);
  const text = JSON.stringify(e.bundle);
  assert.ok(!text.includes("codeHash") && !text.includes("deviceHash"));
  assert.ok(!text.includes(other.personId), "nobody else's records");
  t.done();
});

test("the journal shows what happened by key name only, verifies, and is erased with the person", async () => {
  const { t, m } = setup();
  const { personId } = await m.save(undefined, ASHA, EXTRAS);
  await m.save(personId, { spend: { value: 70000, period: "month" } });
  await m.forget(personId, "saved");
  const { code } = await m.issueCode(personId);
  await m.recall(code);
  const h = m.history(personId);
  assert.deepEqual(h.events.map((e) => e.op), ["remembered", "changed", "forgot", "code_issued", "recalled_by_code"]);
  assert.deepEqual(h.events[1]!.keys, ["spend"]);
  assert.equal(h.chain?.ok, true);
  const file = readFileSync(join(t.dir, "journal.jsonl"), "utf8");
  for (const v of ["70000", "60000", "800000", "Pune", personId]) assert.ok(!file.includes(v), `no ${v} in the journal`);
  const r = await m.forgetAll(personId);
  assert.equal(r.verified, true);
  assert.equal(r.events, 5);
  assert.deepEqual(m.history(personId).events, []);
  assert.equal(m.history(personId).chain?.ok, true, "the chain still verifies after the erase");
  t.done();
});

test("a record written before revisions (schema 1) loads unchanged and upgrades on the next save", async () => {
  const { t, store, m } = setup();
  const pid = "p_" + "a".repeat(32);
  await store.put(createMemoryRecord({
    scope: "user", ownerId: pid, kind: "semantic", tags: ["hello60-fact", "age", "spend"], importance: 0.8,
    content: "Age 34.", metadata: { facts: { age: { value: 34 }, spend: { value: 60000, period: "month" } } },
  }));
  const p = await m.profile(pid);
  assert.deepEqual(p.facts, { age: { value: 34 }, spend: { value: 60000, period: "month" } });
  assert.equal(p.revision, 1);
  assert.ok(p.since.age);
  await m.save(pid, { spend: { value: 65000, period: "month" } });
  const q = await m.profile(pid);
  assert.equal(q.revision, 2);
  assert.deepEqual(q.previous?.facts.spend, { value: 60000, period: "month" });
  t.done();
});

test("the sweep keeps someone whose device still works, though the code ran out", async () => {
  const { t, m, clock } = setup();
  const { personId } = await m.save(undefined, ASHA);
  await m.issueCode(personId);
  clock.t += 20 * 86400_000;
  await m.issueDevice(personId);
  clock.t += 15 * 86400_000;
  assert.equal(await m.sweep(), 0);
  assert.deepEqual((await m.facts(personId)).age, ASHA.age);
  clock.t += 20 * 86400_000;
  assert.ok((await m.sweep()) > 0);
  assert.deepEqual(await m.facts(personId), {});
  t.done();
});

test("Pankaj's three orders: a detail added, then forget me, forget the detail or forget an answer, all verify", async () => {
  for (const [extra, key] of [[{ dependants: { count: 1, youngest_age: 5 } }, "*"], [{ city: { tier: "metro", name: "Pune" } }, "city"],
    [{ dependants: { count: 1, youngest_age: 5 } }, "saved"]] as const) {
    const { t, m, store } = setup();
    const other = await m.save(undefined, ASHA, { city: { tier: "metro", name: "Pune" } });   // the same words, another owner
    const { personId } = await m.save(undefined, ASHA);
    await m.save(personId, {}, extra as never);
    await m.save(personId, { spend: { value: 70000, period: "month" } });
    const r = key === "*" ? await m.forgetAll(personId) : await m.forget(personId, key as never);
    assert.equal(r.verified, true, `order ending in forget ${key}`);
    if (key === "*") assert.deepEqual(await store.list("user", { identity: { ownerId: personId } }), []);
    assert.deepEqual((await m.facts(other.personId)).saved, ASHA.saved, "nobody else's answers are touched");
    t.done();
  }
});

test("a real copy still fails the forget: the recheck clears overlap between revisions, never a kept copy", async () => {
  const { t, m, store } = setup();
  const { personId } = await m.save(undefined, ASHA);
  const rec = (await store.list("user", { identity: { ownerId: personId } }))[0]!;
  await store.put(createMemoryRecord({ scope: "user", ownerId: personId, kind: "semantic", tags: ["a-copy"],
    importance: 0.1, content: rec.content }));
  const r = await m.forget(personId, "saved");
  assert.equal(r.found, true);
  assert.equal(r.verified, false, "a live copy of the erased text is reported, not cleared");
  t.done();
});
