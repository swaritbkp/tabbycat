/**
 * The journal: what happened to a person's memory, kept in an Omega hash-chained event log. Each event holds the
 * operation and the key names it touched (age, spend, city, ...) and never a value, so the journal can be shown to
 * the person and to a judge without showing what they told us. A person's events are erased with them (Omega's
 * erase rewrites the chain and keeps an erasure anchor, so verifyChain still passes and the erase shows).
 *
 * The person id never goes in the log either: events are scoped by a keyed hash of it.
 */
import { createHmac } from "node:crypto";
import { OMEGA_MEMORY_SCOPE_REF_PROTOCOL, createMemoryEventLog, type MemoryEventLog } from "@future-agi/omega-memory";
import type { Journal, JournalEntry } from "./memory.ts";

const PRODUCER = { id: "hello60-memory", source: "conversation" as const };

export function createJournal(opts: { filePath?: string; key: string; now?: () => number }): Journal {
  const now = opts.now ?? Date.now;
  const log: MemoryEventLog = createMemoryEventLog({
    ...(opts.filePath ? { filePath: opts.filePath } : {}),
    now: () => new Date(now()).toISOString(),
  });
  const who = (pid: string) => createHmac("sha256", opts.key).update(`hello60-journal:${pid}`).digest("hex").slice(0, 32);
  const mine = (pid: string) => {
    const id = who(pid);
    return log.list().filter((e) => e.kind === "observe" && !e.erased && e.scope.userId === id);
  };
  return {
    append(pid, op, keys, extra) {
      const id = who(pid);
      log.append({
        kind: "observe", producer: PRODUCER, scope: { protocol: OMEGA_MEMORY_SCOPE_REF_PROTOCOL, id: `person:${id}`, scope: "user", userId: id },
        content: { data: { op, keys: [...keys], ...(extra ? { extra } : {}) } },
      });
    },
    list(pid): JournalEntry[] {
      return mine(pid).map((e) => {
        const d = (e.content?.data ?? {}) as { op?: unknown; keys?: unknown; extra?: unknown };
        return {
          at: e.recordedAt, op: String(d.op ?? ""), keys: Array.isArray(d.keys) ? d.keys.map(String) : [],
          ...(d.extra && typeof d.extra === "object" ? { extra: d.extra as Record<string, unknown> } : {}),
        };
      });
    },
    forget(pid) {
      const events = mine(pid);
      for (const e of events) log.erase?.(e.id, { reason: "forget me", producer: PRODUCER });
      return events.length;
    },
    verify() {
      const v = log.verifyChain();
      return { ok: v.ok, checked: v.checkedEvents };
    },
  };
}
