import { test } from "node:test";
import assert from "node:assert/strict";
import type { AddressInfo } from "node:net";
import { ASHA, memoryAt, tempStore } from "./helpers.ts";
import { WrongTries, createMemoryServer } from "../src/server.ts";

const TOKEN = "test-token-for-this-run-only-0123456789";

async function serve(tries = new WrongTries({ perClient: 5, windowMs: 15 * 60_000, globalPerMinute: 100 })) {
  const t = tempStore();
  const server = createMemoryServer(memoryAt(t.open()), { token: TOKEN, tries });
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
  return { call, close: () => { server.close(); t.done(); } };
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

test("wrong tries across all chats have a ceiling too", async () => {
  const s = await serve(new WrongTries({ perClient: 5, windowMs: 60_000, globalPerMinute: 3 }));
  for (let i = 0; i < 3; i++) await s.call("/v1/recall", { code: "ABCDE-FGHJK-MNPQR-STUVW", client: `c${i}` });
  assert.equal((await s.call("/v1/recall", { code: "ABCDE-FGHJK-MNPQR-STUVW", client: "fresh" })).status, 429);
  s.close();
});
