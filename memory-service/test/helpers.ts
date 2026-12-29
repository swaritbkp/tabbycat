import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes } from "node:crypto";
import { FileMemoryStore } from "@future-agi/omega-memory";
import { PersonMemory } from "../src/memory.ts";

/** A sealed Omega store in a fresh folder, with a test-only data key made here (never a real one). */
export function tempStore(): { dir: string; file: string; key: string; open: () => FileMemoryStore; done: () => void } {
  const dir = mkdtempSync(join(tmpdir(), "h60-mem-"));
  const file = join(dir, "hello60-memory.json");
  const key = randomBytes(32).toString("base64");
  return { dir, file, key, open: () => new FileMemoryStore(file, { encryption: { key } }), done: () => rmSync(dir, { recursive: true, force: true }) };
}

export function memoryAt(store: FileMemoryStore, now = () => Date.now()): PersonMemory {
  return new PersonMemory(store, { codeTtlMs: 30 * 24 * 3600 * 1000, now });
}

export const ASHA = { age: { value: 34 }, spend: { value: 60000, period: "month" }, save: { value: 15000, period: "month" },
  saved: { value: 800000 }, stop: { value: 55 } } as const;
export const RAVI = { age: { value: 41 }, spend: { value: 90000, period: "month" }, save: { value: 30000, period: "month" },
  saved: { value: 2500000 }, stop: { value: 58 } } as const;
