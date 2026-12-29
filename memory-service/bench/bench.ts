/**
 * How far one memory service goes: N people remember, get a code, come back, change one answer, forget one.
 * Reports milliseconds per operation (p50, p95) on a sealed FileMemoryStore. No network: this measures the store.
 *
 *     node bench/bench.ts 2000
 */
import { mkdtempSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes } from "node:crypto";
import { FileMemoryStore } from "@future-agi/omega-memory";
import { PersonMemory } from "../src/memory.ts";

const n = Number(process.argv[2] ?? "1000");
const dir = mkdtempSync(join(tmpdir(), "h60-bench-"));
const file = join(dir, "m.json");
const mem = new PersonMemory(new FileMemoryStore(file, { encryption: { key: randomBytes(32) } }), { codeTtlMs: 86_400_000 });
const times: Record<string, number[]> = { save: [], code: [], recall: [], update: [], forget: [] };
const timed = async <T>(op: string, f: () => Promise<T>): Promise<T> => {
  const t = performance.now();
  const r = await f();
  times[op]!.push(performance.now() - t);
  return r;
};
const people: { pid: string; code: string }[] = [];
for (let i = 0; i < n; i++) {
  const facts = { age: { value: 25 + (i % 40) }, spend: { value: 40000 + i, period: "month" as const }, save: { value: 10000, period: "month" as const }, saved: { value: 500000 + i }, stop: { value: 58 } };
  const { personId } = await timed("save", () => mem.save(undefined, facts));
  const { code } = await timed("code", () => mem.issueCode(personId));
  people.push({ pid: personId, code });
}
for (const p of people.slice(-200)) {
  await timed("recall", () => mem.recall(p.code));
  await timed("update", () => mem.save(p.pid, { spend: { value: 70000, period: "month" } }));
  await timed("forget", () => mem.forget(p.pid, "saved"));
}
const q = (xs: number[], p: number) => [...xs].sort((a, b) => a - b)[Math.min(xs.length - 1, Math.floor(p * xs.length))]!;
console.log(`people ${n}, store file ${(statSync(file).size / 1e6).toFixed(1)} MB (sealed)`);
for (const [op, xs] of Object.entries(times)) console.log(`${op.padEnd(7)} p50 ${q(xs, 0.5).toFixed(1)} ms  p95 ${q(xs, 0.95).toFixed(1)} ms  (${xs.length} runs)`);
rmSync(dir, { recursive: true, force: true });
