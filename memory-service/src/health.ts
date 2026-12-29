/**
 * The health check's write: a real Omega write in the store's own folder, so a volume the service can't write to
 * (Railway mounts volumes as root; this image runs as "node") shows as down, not as ok while every save fails.
 * It uses a throwaway sealed store beside the real one, so the people's store and its log never grow from it.
 */
import { randomBytes } from "node:crypto";
import { rmSync } from "node:fs";
import { join } from "node:path";
import { FileMemoryStore, createMemoryRecord } from "@future-agi/omega-memory";

export async function probeStore(dir: string, key: string | Uint8Array): Promise<boolean> {
  const file = join(dir, `.health-${randomBytes(6).toString("hex")}.json`);
  try {
    const store = new FileMemoryStore(file, { encryption: { key } });
    const r = await store.put(createMemoryRecord({ scope: "global", content: "health probe", tags: ["health"], importance: 0 }));
    return (await store.list()).some((x) => x.id === r.id);
  } catch {
    return false;
  } finally {
    for (const f of [file, `${file}.key`, `${file}.lock`, `${file}.tmp`]) {
      try {
        rmSync(f, { force: true });
      } catch {
        /* the folder itself is the problem; the probe already said so */
      }
    }
  }
}

/** Probe at most every ttlMs; health checks come every few seconds. */
export function cachedProbe(probe: () => Promise<boolean>, ttlMs = 10_000): () => Promise<boolean> {
  let at = 0;
  let last = true;
  return async () => {
    if (Date.now() - at > ttlMs) {
      last = await probe();
      at = Date.now();
    }
    return last;
  };
}
