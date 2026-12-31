/**
 * Starts the memory service. Settings come from the environment only:
 *
 *   MEMORY_SERVICE_TOKEN   shared with the Python app; at least 24 characters (required)
 *   OMEGA_MEMORY_FILE_KEY  the 32-byte data key, base64 or hex, that seals the store at rest (required)
 *   MEMORY_DIR             where the sealed store lives; mount a volume here so it survives a restart (default ./data)
 *   MEMORY_CODE_TTL_DAYS   how long a return code works (default 30)
 *   MEMORY_NEW_PEOPLE_PER_MINUTE  ceiling on new people a minute (default 120)
 *   PORT, HOST             default 8787 on :: (IPv6 and IPv4)
 */
import { appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { FileMemoryStore } from "@future-agi/omega-memory";
import { createJournal } from "./journal.ts";
import { PersonMemory } from "./memory.ts";
import { cachedProbe, probeStore } from "./health.ts";
import { NewPeople, WrongTries, createMemoryServer } from "./server.ts";

function fail(why: string): never {
  console.error(`memory service not started: ${why}`);
  process.exit(1);
}

const token = process.env.MEMORY_SERVICE_TOKEN ?? "";
const key = process.env.OMEGA_MEMORY_FILE_KEY ?? "";
if (token.length < 24) fail("set MEMORY_SERVICE_TOKEN to at least 24 characters");
if (!key) fail("set OMEGA_MEMORY_FILE_KEY; facts are never stored unsealed");
const dir = process.env.MEMORY_DIR ?? "./data";
const days = Number(process.env.MEMORY_CODE_TTL_DAYS ?? "30");
if (!(days > 0 && days <= 365)) fail("MEMORY_CODE_TTL_DAYS must be between 1 and 365");

mkdirSync(dir, { recursive: true });
const store = new FileMemoryStore(join(dir, "hello60-memory.json"), { encryption: { key } });
// Erasure receipts (ids, counts and a keyed digest, never the content) go to an append-only log beside the store,
// so a forget can be shown to have happened without keeping what was forgotten (cookbook 30).
const receipts = join(dir, "erasure-receipts.jsonl");
const mem = new PersonMemory(store, {
  codeTtlMs: days * 24 * 3600 * 1000,
  onReceipt: (r) => appendFileSync(receipts, `${JSON.stringify(r)}\n`, { mode: 0o600 }),
  // What happened to each person's memory, by key name only, hash-chained; scoped by a keyed hash of the person id.
  journal: createJournal({ filePath: join(dir, "hello60-journal.jsonl"), key }),
});
const server = createMemoryServer(mem, {
  token,
  tries: new WrongTries({ perClient: 5, windowMs: 15 * 60_000, globalPerMinute: 60 }),
  newPeople: new NewPeople(Number(process.env.MEMORY_NEW_PEOPLE_PER_MINUTE ?? "120")),
  health: cachedProbe(() => probeStore(dir, key)),
});
// Answers whose return code has run out are erased on start and every hour.
const sweep = () => mem.sweep().then((n) => n && console.log(JSON.stringify({ event: "memory_swept", records: n })),
  (e: unknown) => console.error(JSON.stringify({ event: "memory_sweep_failed", kind: e instanceof Error ? e.name : "unknown" })));
void sweep();
setInterval(sweep, 3600_000).unref();
const port = Number(process.env.PORT ?? "8787");
// "::" answers on IPv6 and IPv4 (Railway's private network is IPv6).
server.listen(port, process.env.HOST ?? "::", () => console.log(JSON.stringify({ event: "memory_ready", port })));
for (const sig of ["SIGTERM", "SIGINT"] as const) process.on(sig, () => server.close(() => process.exit(0)));
