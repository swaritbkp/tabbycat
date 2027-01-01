import { test } from "node:test";
import assert from "node:assert/strict";
import type { AddressInfo } from "node:net";
import { ASHA, memoryAt, tempStore } from "./helpers.ts";
import { Metrics, NewPeople, WrongTries, createMemoryServer } from "../src/server.ts";

const TOKEN = "test-token-for-this-run-only-0123456789";

async function serve(tries = new WrongTries({ perClient: 5, windowMs: 15 * 60_000, globalPerMinute: 100 }),
  newPeople = new NewPeople(1000), health?: () => Promise<boolean>) {
  const t = tempStore();
  const lines: Record<string, unknown>[] = [];
  const server = createMemoryServer(memoryAt(t.open()), { token: TOKEN, tries, newPeople, metrics: new Metrics(), log: (l) => lines.push(l), ...(health ? { health } : {}) });
  await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  const call = async (path: string, body?: unknown, token: string | null = TOKEN) => {
    const r = await fetch(base + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: r.status, json: (await r.json()) as Record<string, any> };
  };
  const text = async (path: string, token: string | null = TOKEN) =>
    (await fetch(base + path, { headers: token ? { authorization: `Bearer ${token}` } : {} })).text();
  return { call, text, lines, close: () => { server.close(); t.done(); } };
}

test("health needs no token and says the store is Omega Memory", async () => {
  const s = await serve();
  const r = await s.call("/health", undefined, null);
  assert.equal(r.status, 200);
  assert.equal(r.json.store, "omega-memory");
  s.close();
});

test("every other call needs the app's token", async () => {
  const s = await serve();
  for (const token of [null, "wrong", TOKEN + "x"]) {
    const r = await s.call("/v1/facts", { facts: ASHA }, token);
    assert.equal(r.status, 401);
  }
  s.close();
});

test("bad input is refused with a reason, never stored", async () => {
  const s = await serve();
  assert.equal((await s.call("/v1/facts", { facts: { name: { value: 1 } } })).status, 400);
  assert.equal((await s.call("/v1/facts", { person_id: "../etc", facts: ASHA })).status, 400);
  assert.equal((await s.call("/v1/forget", { person_id: "p_" + "0".repeat(32), slot: "email" })).status, 400);
  assert.equal((await s.call("/v1/nope", {})).status, 404);
  s.close();
});

test("full round trip over HTTP: remember, code, update, recall, forget one, forget all", async () => {
  const s = await serve();
  const saved = await s.call("/v1/facts", { facts: ASHA });
  assert.equal(saved.status, 200);
  const pid = saved.json.person_id as string;
  const code = (await s.call("/v1/codes", { person_id: pid })).json.code as string;
  await s.call("/v1/facts", { person_id: pid, facts: { spend: { value: 70000, period: "month" } } });
  let back = await s.call("/v1/recall", { code, client: "chat-2" });
  assert.equal(back.status, 200);
  assert.equal(back.json.person_id, pid);
  assert.deepEqual(back.json.facts.spend, { value: 70000, period: "month" });
  const f = await s.call("/v1/forget", { person_id: pid, slot: "saved" });
  assert.deepEqual(f.json, { slot: "saved", found: true, verified: true });
  back = await s.call("/v1/recall", { code, client: "chat-3" });
  assert.equal(back.json.facts.saved, undefined);
  const all = await s.call("/v1/forget-all", { person_id: pid });
  assert.equal(all.json.verified, true);
  assert.equal((await s.call("/v1/recall", { code, client: "chat-4" })).status, 404);
  s.close();
});

test("wrong codes are limited per chat, and a right code after the limit is still refused", async () => {
  const s = await serve();
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  const code = (await s.call("/v1/codes", { person_id: pid })).json.code as string;
  for (let i = 0; i < 5; i++) {
    assert.equal((await s.call("/v1/recall", { code: "ABCDE-FGHJK-MNPQR-STUVW", client: "chat-x" })).status, 404);
  }
  assert.equal((await s.call("/v1/recall", { code, client: "chat-x" })).status, 429);
  assert.equal((await s.call("/v1/recall", { code, client: "chat-y" })).status, 200, "another chat is not locked");
  s.close();
});

test("wrong tries across all chats have a ceiling, but a right code still gets through", async () => {
  const s = await serve(new WrongTries({ perClient: 5, windowMs: 60_000, globalPerMinute: 3 }));
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  const code = (await s.call("/v1/codes", { person_id: pid })).json.code as string;
  for (let i = 0; i < 3; i++) await s.call("/v1/recall", { code: "ABCDE-FGHJK-MNPQR-STUVW", client: `c${i}` });
  assert.equal((await s.call("/v1/recall", { code: "ABCDE-FGHJK-MNPQR-STUVW", client: "fresh" })).status, 429);
  assert.equal((await s.call("/v1/recall", { code, client: "someone-else" })).status, 200, "one person can't lock everyone out");
  s.close();
});

test("health is down when the store can't be written", async () => {
  const ok = await serve(undefined, undefined, async () => true);
  assert.equal((await ok.call("/health", undefined, null)).status, 200);
  ok.close();
  const bad = await serve(undefined, undefined, async () => false);
  const r = await bad.call("/health", undefined, null);
  assert.equal(r.status, 503);
  assert.equal(r.json.ok, false);
  bad.close();
});

test("what is remembered now can be read back, and only by the app", async () => {
  const s = await serve();
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  const r = await s.call("/v1/facts/get", { person_id: pid });
  assert.deepEqual(r.json.facts, ASHA);
  assert.equal((await s.call("/v1/facts/get", { person_id: pid }, null)).status, 401);
  assert.deepEqual((await s.call("/v1/facts/get", { person_id: "p_" + "a".repeat(32) })).json.facts, {}, "a stranger's id sees nothing");
  s.close();
});

test("new people a minute have a ceiling; updates for someone known don't count", async () => {
  const s = await serve(undefined, new NewPeople(2));
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  await s.call("/v1/facts", { facts: ASHA });
  assert.equal((await s.call("/v1/facts", { facts: ASHA })).status, 429);
  assert.equal((await s.call("/v1/facts", { person_id: pid, facts: { age: { value: 35 } } })).status, 200);
  s.close();
});

test("metrics need the token, and logs carry no ids, codes or amounts", async () => {
  const s = await serve();
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  const code = (await s.call("/v1/codes", { person_id: pid })).json.code as string;
  await s.call("/v1/recall", { code, client: "chat-1" });
  assert.match(await s.text("/metrics", null), /unauthorised/);
  const m = await s.text("/metrics");
  assert.match(m, /memory_requests_total\{route="\/v1\/recall",status="200"\} 1/);
  assert.match(m, /memory_people 1/);
  const logged = JSON.stringify(s.lines);
  for (const secret of [pid, code, "60000", "chat-1"]) assert.ok(!logged.includes(secret), secret);
  assert.ok(s.lines.every((l) => l.event === "memory_request" && typeof l.ms === "number"));
  s.close();
});

test("v2 over HTTP: extras, profile with what changed, device return, history and export", async () => {
  const s = await serve();
  const pid = (await s.call("/v1/facts", { facts: ASHA, extras: { city: { tier: "metro", name: "Pune" }, topics: ["term_cover"] } })).json.person_id as string;
  const upd = await s.call("/v1/facts", { person_id: pid, facts: { spend: { value: 70000, period: "month" } } });
  assert.deepEqual(upd.json.saved, ["spend"]);
  const got = (await s.call("/v1/facts/get", { person_id: pid })).json;
  assert.equal(got.revision, 2);
  assert.deepEqual(got.previous.facts.spend, ASHA.spend);
  assert.deepEqual(got.extras.city, { tier: "metro", name: "Pune" });
  const dev = (await s.call("/v1/devices", { person_id: pid })).json;
  const back = await s.call("/v1/devices/recall", { token: dev.token, client: "c1" });
  assert.equal(back.status, 200);
  assert.equal(back.json.person_id, pid);
  assert.equal((await s.call("/v1/devices/recall", { token: "d_" + "B".repeat(43), client: "c1" })).status, 404);
  assert.equal((await s.call("/v1/devices/recall", { token: dev.token })).status, 400);
  assert.deepEqual((await s.call("/v1/history", { person_id: pid })).json.events.map((e: { op: string }) => e.op), []);
  const ex = (await s.call("/v1/export", { person_id: pid })).json;
  assert.equal(ex.verified, true);
  assert.equal((await s.call("/v1/forget", { person_id: pid, slot: "city" })).json.verified, true);
  assert.equal((await s.call("/v1/devices/forget", { person_id: pid })).json.verified, true);
  assert.equal((await s.call("/v1/devices/recall", { token: dev.token, client: "c2" })).status, 404);
  assert.equal((await s.call("/v1/facts", { person_id: pid })).status, 400, "nothing to remember");
  assert.equal((await s.call("/v1/facts", { person_id: pid, extras: { note: "call me" } })).status, 400);
  for (const l of s.lines) assert.ok(!JSON.stringify(l).includes(pid) && !JSON.stringify(l).includes("Pune"));
  s.close();
});

test("wrong device tokens count toward the same lock as wrong codes", async () => {
  const s = await serve(new WrongTries({ perClient: 2, windowMs: 60_000, globalPerMinute: 100 }));
  for (let i = 0; i < 2; i++) assert.equal((await s.call("/v1/devices/recall", { token: "d_" + "C".repeat(43), client: "x" })).status, 404);
  assert.equal((await s.call("/v1/devices/recall", { token: "d_" + "C".repeat(43), client: "x" })).status, 429);
  s.close();
});

test("Pankaj's direct test: six answers, then extras only, then forget-all is verified", async () => {
  const s = await serve();
  const pid = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  await s.call("/v1/facts", { person_id: pid, extras: { dependants: { count: 1, youngest_age: 5 } } });
  const r = await s.call("/v1/forget-all", { person_id: pid });
  assert.equal(r.json.verified, true);
  const q = (await s.call("/v1/facts", { facts: ASHA })).json.person_id as string;
  await s.call("/v1/facts", { person_id: q, extras: { city: { tier: "metro", name: "Pune" } } });
  assert.equal((await s.call("/v1/forget", { person_id: q, slot: "city" })).json.verified, true);
  s.close();
});
