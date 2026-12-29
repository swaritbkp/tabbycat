/**
 * Hello60's memory of one person, kept in Omega Memory. Omega is the store of record: nothing else keeps these
 * facts between chats.
 *
 *   a fact         one user-scoped record per answer, owned by a random person id (ownerId), kind "semantic"
 *   a return code  one user-scoped record holding only the code's SHA-256, with Omega's own expiresAt
 *   forgetting     verifiablyDeleteMemory: the record, its links and its content in the store's log, re-checked
 *
 * Every read for a person goes through the store's tenant gate with identity { ownerId }, so a person id only
 * ever sees its own records. Only a code lookup reads across people, and it compares hashes and returns one owner.
 */
import { createHash, randomBytes, randomInt } from "node:crypto";
import { createMemoryRecord, verifiablyDeleteMemory, type MemoryRecord, type MemoryStore } from "@future-agi/omega-memory";
import { SLOTS, describe, isSlot, type Fact, type Facts, type Slot } from "./facts.ts";

const FACT_TAG = "hello60-fact";
const CODE_TAG = "hello60-return-code";
// Letters only, without I, L and O, which read like digits: no digit in a code, so it can't be mistaken for an amount.
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ";
const CODE_LETTERS = 20;                  // 23^20 is about 2^90 possible codes
const PERSON_ID = /^p_[0-9a-f]{32}$/;

export interface MemoryOptions { readonly codeTtlMs: number; readonly now?: () => number }
export interface Erased { readonly slot: Slot; readonly found: boolean; readonly verified: boolean }

export function isPersonId(x: unknown): x is string {
  return typeof x === "string" && PERSON_ID.test(x);
}

/** A typed code in its canonical form: capitals, no spaces or dashes. Undefined if it can't be a code. */
export function normaliseCode(raw: string): string | undefined {
  if (typeof raw !== "string" || raw.length > 64) return undefined;
  const s = raw.toUpperCase().replace(/[\s-]/g, "");
  return s.length === CODE_LETTERS && [...s].every((c) => ALPHABET.includes(c)) ? s : undefined;
}

function hashCode(canonical: string): string {
  return createHash("sha256").update(`hello60-return-code:${canonical}`).digest("hex");
}

function newCode(): string {
  let s = "";
  for (let i = 0; i < CODE_LETTERS; i++) s += ALPHABET[randomInt(ALPHABET.length)];
  return s.match(/.{5}/g)!.join("-");
}

export class PersonMemory {
  private readonly store: MemoryStore;
  private readonly ttl: number;
  private readonly now: () => number;

  constructor(store: MemoryStore, opts: MemoryOptions) {
    this.store = store;
    this.ttl = opts.codeTtlMs;
    this.now = opts.now ?? Date.now;
  }

  private async own(personId: string): Promise<MemoryRecord[]> {
    if (!isPersonId(personId)) throw new Error("bad person id");
    return this.store.list("user", { identity: { ownerId: personId } });
  }

  private async erase(records: readonly MemoryRecord[], reason: string): Promise<boolean> {
    let ok = true;
    for (const r of records) {
      const receipt = await verifiablyDeleteMemory(this.store, r.id, { reason, requestedBy: "the person, in the chat" });
      ok &&= receipt.found && receipt.verified && !receipt.auditContentResidual;
    }
    return ok;
  }

  /** Saves confirmed answers, replacing any earlier value for the same answer. A new person gets a new random id. */
  async save(personId: string | undefined, facts: Facts): Promise<{ personId: string; saved: Slot[] }> {
    const pid = personId ?? `p_${randomBytes(16).toString("hex")}`;
    const before = personId ? await this.own(pid) : [];
    const saved: Slot[] = [];
    for (const slot of SLOTS) {
      const f = facts[slot];
      if (!f) continue;
      await this.store.put(createMemoryRecord({
        scope: "user", ownerId: pid, kind: "semantic", tags: [FACT_TAG, slot], importance: 0.8,
        content: describe(slot, f), metadata: { slot, value: f.value, ...(f.period ? { period: f.period } : {}) },
      }));
      // The new value is stored before the old one goes, so a crash in between never loses the answer.
      await this.erase(before.filter((r) => r.tags.includes(FACT_TAG) && r.tags.includes(slot)), `replaced ${slot}`);
      saved.push(slot);
    }
    return { personId: pid, saved };
  }

  /** The person's remembered answers, newest per answer. */
  async facts(personId: string): Promise<Facts> {
    const out: Partial<Record<Slot, Fact>> = {};
    const records = (await this.own(personId)).filter((r) => r.tags.includes(FACT_TAG));
    records.sort((a, b) => a.updatedAt.localeCompare(b.updatedAt));
    for (const r of records) {
      const m = r.metadata ?? {};
      const slot = m.slot;
      if (!isSlot(slot) || typeof m.value !== "number") continue;
      out[slot] = m.period === "month" || m.period === "year" ? { value: m.value, period: m.period } : { value: m.value };
    }
    return out;
  }

  /** A new return code for this person. Any older code stops working. Only the code's hash is stored. */
  async issueCode(personId: string): Promise<{ code: string; expiresAt: string }> {
    const old = (await this.own(personId)).filter((r) => r.tags.includes(CODE_TAG));
    const code = newCode();
    const expiresAt = new Date(this.now() + this.ttl).toISOString();
    await this.store.put(createMemoryRecord({
      scope: "user", ownerId: personId, kind: "procedural", tags: [CODE_TAG], importance: 0.1,
      content: "Return code for Hello60 (stored as a hash).", metadata: { codeHash: hashCode(normaliseCode(code)!), expiresAt },
    }));
    await this.erase(old, "new return code");
    return { code, expiresAt };
  }

  /** The person a code belongs to and their facts, or null for a wrong, old or expired code. */
  async recall(raw: string): Promise<{ personId: string; facts: Facts } | null> {
    const canonical = normaliseCode(raw);
    if (!canonical) return null;
    const hash = hashCode(canonical);
    // The one read across people: the administrator's list, filtered to code records with this exact hash.
    const hits = (await this.store.list("user")).filter((r) => r.tags.includes(CODE_TAG) && r.metadata?.codeHash === hash);
    const hit = hits[0];
    if (!hit || !hit.ownerId || hits.length !== 1) return null;
    const expires = Date.parse(String(hit.metadata?.expiresAt ?? ""));
    if (!(expires > this.now())) {
      await this.erase([hit], "return code expired");
      return null;
    }
    return { personId: hit.ownerId, facts: await this.facts(hit.ownerId) };
  }

  /** Forgets one answer. found is false when there was nothing to forget. */
  async forget(personId: string, slot: Slot): Promise<Erased> {
    const records = (await this.own(personId)).filter((r) => r.tags.includes(FACT_TAG) && r.tags.includes(slot));
    if (records.length === 0) return { slot, found: false, verified: true };
    return { slot, found: true, verified: await this.erase(records, `forget ${slot}`) };
  }

  /**
   * Erases everyone whose return code has run out (or who never got one), so no answers are left that nobody can
   * reach. Records younger than graceMs are left alone, so a save that is about to get its code is never swept.
   */
  async sweep(graceMs = 10 * 60_000): Promise<number> {
    const byOwner = new Map<string, MemoryRecord[]>();
    for (const r of await this.store.list("user")) {
      if (r.ownerId && isPersonId(r.ownerId) && (r.tags.includes(FACT_TAG) || r.tags.includes(CODE_TAG))) {
        byOwner.set(r.ownerId, [...(byOwner.get(r.ownerId) ?? []), r]);
      }
    }
    let erased = 0;
    for (const records of byOwner.values()) {
      const live = records.some((r) => r.tags.includes(CODE_TAG) && Date.parse(String(r.metadata?.expiresAt ?? "")) > this.now());
      const fresh = records.some((r) => this.now() - Date.parse(r.createdAt) < graceMs);
      if (live || fresh) continue;
      await this.erase(records, "return code ran out");
      erased += records.length;
    }
    return erased;
  }

  /** Forgets the person: every answer and the return code. */
  async forgetAll(personId: string): Promise<{ erased: number; verified: boolean }> {
    const records = await this.own(personId);
    return { erased: records.length, verified: await this.erase(records, "forget me") };
  }
}
