import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ASHA, RAVI, memoryAt, tempStore } from "./helpers.ts";
import { PersonMemory, normaliseCode } from "../src/memory.ts";
import { probeStore } from "../src/health.ts";
import { writeFileSync } from "node:fs";
import { join } from "node:path";

test("remembers, gives a return code, and the code brings the facts back", async () => {
  const t = tempStore();
  const m = memoryAt(t.open());
  const { personId, saved } = await m.save(undefined, ASHA);
  assert.match(personId, /^p_[0-9a-f]{32}$/);
  assert.deepEqual([...saved].sort(), ["age", "save", "saved", "spend", "stop"]);
  const { code } = await m.issueCode(personId);
  assert.match(code, /^[A-Z]{5}(-[A-Z]{5}){3}$/);
  const back = await m.recall(code.toLowerCase().replaceAll("-", " "));
  assert.equal(back?.personId, personId);
  assert.deepEqual(back?.facts, ASHA);
  t.done();
});

test("an update supersedes the old amount: one earlier revision is kept for what changed, older ones are erased", async () => {
  const t = tempStore();
  const store = t.open();
  const m = memoryAt(store);
  const { personId } = await m.save(undefined, ASHA);
  await m.save(personId, { spend: { value: 70000, period: "month" } });
  const p = await m.profile(personId);
  assert.deepEqual(p.facts.spend, { value: 70000, period: "month" });
  assert.deepEqual(p.facts.age, ASHA.age);
  assert.equal(p.revision, 2);
  assert.deepEqual(p.previous?.facts.spend, ASHA.spend, "the value before the change, for the host's what-changed line");
  const kept = (await store.list("user", { identity: { ownerId: personId } })).filter((r) => r.tags.includes("hello60-fact"));
  assert.equal(kept.length, 2, "the newest and the one it supersedes");
  const newest = kept.find((r) => r.metadata?.revision === 2)!;
  const older = kept.find((r) => r.metadata?.revision === 1)!;
  assert.deepEqual(newest.metadata?.supersedes, [older.id], "Omega's supersedes key names the earlier revision");
  await m.save(personId, { spend: { value: 75000, period: "month" } });
  const now = (await store.list("user", { identity: { ownerId: personId } })).filter((r) => r.tags.includes("hello60-fact"));
  assert.equal(now.length, 2, "never more than two revisions");
  assert.ok(!JSON.stringify(await store.listOperations()).includes("60000"), "the oldest amount is erased from the log too");
  t.done();
});

test("forgetting one fact erases it verifiably and keeps the rest", async () => {
  const t = tempStore();
  const store = t.open();
  const m = memoryAt(store);
  const { personId } = await m.save(undefined, ASHA);
  const r = await m.forget(personId, "saved");
  assert.deepEqual(r, { slot: "saved", found: true, verified: true });
  const facts = await m.facts(personId);
  assert.equal(facts.saved, undefined);
  assert.deepEqual(facts.spend, ASHA.spend);
  assert.equal((await m.forget(personId, "saved")).found, false);
  const ops = JSON.stringify(await store.listOperations());
  assert.ok(!ops.includes("800000"), "the forgotten amount is scrubbed from the store's own log too");
  t.done();
});

test("forget me erases every fact and the return code", async () => {
  const t = tempStore();
  const m = memoryAt(t.open());
  const { personId } = await m.save(undefined, ASHA);
  const { code } = await m.issueCode(personId);
  const r = await m.forgetAll(personId);
  assert.equal(r.verified, true);
  assert.equal(r.erased, 2, "the answers record and the code record");
  assert.deepEqual(await m.facts(personId), {});
  assert.equal(await m.recall(code), null);
  t.done();
});

test("one person never sees another person's facts", async () => {
  const t = tempStore();
  const m = memoryAt(t.open());
  const a = await m.save(undefined, ASHA);
  const b = await m.save(undefined, RAVI);
  const ca = (await m.issueCode(a.personId)).code;
  const cb = (await m.issueCode(b.personId)).code;
  assert.notEqual(ca, cb);
  assert.deepEqual((await m.recall(ca))?.facts, ASHA);
  assert.deepEqual((await m.recall(cb))?.facts, RAVI);
  await m.forget(a.personId, "spend");
  await m.forgetAll(a.personId);
  assert.deepEqual(await m.facts(b.personId), RAVI, "erasing one person leaves the other untouched");
  t.done();
});

test("the code is stored only as a hash, expires, and a new code replaces the old one", async () => {
  const t = tempStore();
  let now = Date.UTC(2026, 11, 29);
  const store = t.open();
  const m = memoryAt(store, () => now);
  const { personId } = await m.save(undefined, ASHA);
  const first = (await m.issueCode(personId)).code;
  const all = JSON.stringify(await store.list());
  assert.ok(!all.includes(normaliseCode(first) ?? "never") && !all.includes(first), "no plain code in the store");
  const second = (await m.issueCode(personId)).code;
  assert.equal(await m.recall(first), null, "an older code stops working");
  assert.ok(await m.recall(second));
  now += 31 * 24 * 3600 * 1000;
  assert.equal(await m.recall(second), null, "a code runs out after thirty days");
  t.done();
});

test("once a code runs out, the sweep erases that person's answers too", async () => {
  const t = tempStore();
  let now = Date.now();
  const m = memoryAt(t.open(), () => now);
  const old = await m.save(undefined, ASHA);
  await m.issueCode(old.personId);
  now += 31 * 24 * 3600 * 1000;
  const fresh = await m.save(undefined, RAVI);
  await m.issueCode(fresh.personId);
  assert.equal(await m.sweep(), 2);
  assert.deepEqual(await m.facts(old.personId), {});
  assert.deepEqual(await m.facts(fresh.personId), RAVI, "a person with a live code is kept");
  t.done();
});

test("facts are sealed on disk and survive a restart", async () => {
  const t = tempStore();
  const m = memoryAt(t.open());
  const { personId } = await m.save(undefined, ASHA);
  const { code } = await m.issueCode(personId);
  const raw = readFileSync(t.file, "utf8");
  assert.ok(!raw.includes("60000") && !raw.includes("800000") && !raw.includes(personId), "nothing readable on disk");
  const again = memoryAt(t.open());
  assert.deepEqual((await again.recall(code))?.facts, ASHA);
  t.done();
});

test("codes that are not codes are refused without a store read", async () => {
  const t = tempStore();
  const m = memoryAt(t.open());
  for (const bad of ["", "hello", "ABCDE-FGHJK", "1234-5678-9012-3456", "A".repeat(500)]) {
    assert.equal(await m.recall(bad), null);
  }
  t.done();
});

test("every erasure leaves a receipt that proves it without holding the content", async () => {
  const t = tempStore();
  const receipts: Record<string, unknown>[] = [];
  const m = new PersonMemory(t.open(), { codeTtlMs: 86_400_000, onReceipt: (r) => receipts.push(r) });
  const { personId } = await m.save(undefined, ASHA);
  await m.forget(personId, "saved");
  assert.equal(receipts.length, 1);
  assert.equal(receipts[0]?.verified, true);
  assert.ok(!JSON.stringify(receipts).includes("800000") && !JSON.stringify(receipts).includes("Savings"));
  t.done();
});

test("the code index is rebuilt from the store after a restart", async () => {
  const t = tempStore();
  const { personId } = await memoryAt(t.open()).save(undefined, ASHA);
  const { code } = await memoryAt(t.open()).issueCode(personId);
  assert.equal((await memoryAt(t.open()).recall(code))?.personId, personId);
  t.done();
});

test("the health probe makes a real Omega write, and fails where it can't", async () => {
  const t = tempStore();
  assert.equal(await probeStore(t.dir, t.key), true);
  const notADir = join(t.dir, "a-file");
  writeFileSync(notADir, "x");
  assert.equal(await probeStore(notADir, t.key), false);
  t.done();
});
