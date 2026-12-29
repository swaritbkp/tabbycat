/**
 * Hello60's memory of one person, kept in Omega Memory. Omega is the store of record: nothing else keeps these
 * facts between chats.
 *
 *   the answers    one user-scoped record per person holding the answers they asked us to keep, owned by a random
 *                  person id (ownerId), kind "semantic"; a change writes a new record and erases the old one
 *   a return code  one user-scoped record holding only the code's SHA-256, with Omega's own expiresAt
 *   forgetting     verifiablyDeleteMemory: the record, its links and its content in the store's log, re-checked
 *
 * Every read for a person goes through the store's tenant gate with identity { ownerId }, so a person id only
 * ever sees its own records. Only a code lookup reads across people, and it compares hashes and returns one owner.
 */
import { createHash, randomBytes, randomInt } from "node:crypto";
import { createMemoryRecord, memoryDeletionReceiptToJson, verifiablyDeleteMemory, type MemoryRecord, type MemoryStore } from "@future-agi/omega-memory";
import { SLOTS, describe, isSlot, type Fact, type Facts, type Slot } from "./facts.ts";

const FACT_TAG = "hello60-fact";
const CODE_TAG = "hello60-return-code";
// Letters only, without I, L and O, which read like digits: no digit in a code, so it can't be mistaken for an amount.
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ";
const CODE_LETTERS = 20;                  // 23^20 is about 2^90 possible codes
const PERSON_ID = /^p_[0-9a-f]{32}$/;

export interface MemoryOptions {
  readonly codeTtlMs: number;
  readonly now?: () => number;
  /** Called with each erasure receipt (ids, counts and a keyed digest; never the content), for the audit log. */
  readonly onReceipt?: (receipt: Record<string, unknown>) => void;
}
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
  private readonly onReceipt: ((r: Record<string, unknown>) => void) | undefined;
  /**
   * Code hash -> owner, built once from the store and kept in step with every code write and erase, so a return
   * code is found without reading every record. The store stays the record: this is rebuilt from it on start.
   */
  private codeIndex: Map<string, { ownerId: string; expiresAt: number }> | undefined;

  constructor(store: MemoryStore, opts: MemoryOptions) {
    this.store = store;
    this.ttl = opts.codeTtlMs;
    this.now = opts.now ?? Date.now;
    this.onReceipt = opts.onReceipt;
  }

  private async codes(): Promise<Map<string, { ownerId: string; expiresAt: number }>> {
    if (!this.codeIndex) {
      const index = new Map<string, { ownerId: string; expiresAt: number }>();
      for (const r of await this.store.list("user")) {
        const h = r.metadata?.codeHash;
        if (r.tags.includes(CODE_TAG) && typeof h === "string" && r.ownerId) {
          index.set(h, { ownerId: r.ownerId, expiresAt: Date.parse(String(r.metadata?.expiresAt ?? "")) });
        }
      }
      this.codeIndex = index;
    }
    return this.codeIndex;
  }

  /** How many people and records the store holds, for /metrics. */
  async stats(): Promise<{ people: number; records: number }> {
    const all = (await this.store.list("user")).filter((r) => r.tags.includes(FACT_TAG) || r.tags.includes(CODE_TAG));
    return { people: new Set(all.map((r) => r.ownerId)).size, records: all.length };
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
      const h = r.metadata?.codeHash;
      if (r.tags.includes(CODE_TAG) && typeof h === "string") this.codeIndex?.delete(h);
      this.onReceipt?.(memoryDeletionReceiptToJson(receipt) as Record<string, unknown>);
    }
    return ok;
  }

  private static read(r: MemoryRecord): Partial<Record<Slot, Fact>> {
    const out: Partial<Record<Slot, Fact>> = {};
    const kept = r.metadata?.facts;
    if (typeof kept !== "object" || kept === null || Array.isArray(kept)) return out;
    for (const [slot, f] of Object.entries(kept)) {
      if (!isSlot(slot) || typeof f !== "object" || f === null || Array.isArray(f)) continue;
      if (slot === "equity" ? typeof f.value !== "string" : typeof f.value !== "number") continue;
      const value = f.value as number | string;
      out[slot] = f.period === "month" || f.period === "year" ? { value, period: f.period } : { value };
    }
    return out;
  }

  /**
   * Writes the person's answers as one record and erases the earlier one. The new record is stored before the old one
   * goes, so a crash in between never loses an answer; facts() reads the newest.
   */
  private async replace(pid: string, facts: Facts, before: readonly MemoryRecord[], reason: string): Promise<boolean> {
    const slots = SLOTS.filter((k) => facts[k]);
    if (slots.length) {
      await this.store.put(createMemoryRecord({
        scope: "user", ownerId: pid, kind: "semantic", tags: [FACT_TAG, ...slots], importance: 0.8,
        content: slots.map((k) => describe(k, facts[k]!)).join(" "), metadata: { facts: { ...facts } as never },
      }));
    }
    return this.erase(before, reason);
  }

  private async factRecords(personId: string): Promise<MemoryRecord[]> {
    return (await this.own(personId)).filter((r) => r.tags.includes(FACT_TAG)).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  }

  /** Saves confirmed answers, replacing any earlier value for the same answer. A new person gets a new random id. */
  async save(personId: string | undefined, facts: Facts): Promise<{ personId: string; saved: Slot[] }> {
    const pid = personId ?? `p_${randomBytes(16).toString("hex")}`;
    const before = personId ? await this.factRecords(pid) : [];
    const merged = { ...(before.length ? PersonMemory.read(before[before.length - 1]!) : {}), ...facts };
    await this.replace(pid, merged, before, `replaced ${SLOTS.filter((k) => facts[k]).join(", ")}`);
    return { personId: pid, saved: SLOTS.filter((k) => facts[k]) };
  }

  /** The person's remembered answers, from their newest record. */
  async facts(personId: string): Promise<Facts> {
    const records = await this.factRecords(personId);
    return records.length ? PersonMemory.read(records[records.length - 1]!) : {};
  }

  /** A new return code for this person. Any older code stops working. Only the code's hash is stored. */
  async issueCode(personId: string): Promise<{ code: string; expiresAt: string }> {
    const old = (await this.own(personId)).filter((r) => r.tags.includes(CODE_TAG));
    const code = newCode();
    const expiresAt = new Date(this.now() + this.ttl).toISOString();
    const codeHash = hashCode(normaliseCode(code)!);
    const index = await this.codes();
    await this.store.put(createMemoryRecord({
      scope: "user", ownerId: personId, kind: "procedural", tags: [CODE_TAG], importance: 0.1,
      content: "Return code for Hello60 (stored as a hash).", metadata: { codeHash, expiresAt },
    }));
    index.set(codeHash, { ownerId: personId, expiresAt: Date.parse(expiresAt) });
    await this.erase(old, "new return code");
    return { code, expiresAt };
  }

  /** The person a code belongs to and their facts, or null for a wrong, old or expired code. */
  async recall(raw: string): Promise<{ personId: string; facts: Facts } | null> {
    const canonical = normaliseCode(raw);
    if (!canonical) return null;
    const hash = hashCode(canonical);
    const entry = (await this.codes()).get(hash);
    if (!entry) return null;
    // Confirm against the store itself, through the owner's own tenant gate: the index only says where to look.
    const record = (await this.own(entry.ownerId)).find((r) => r.tags.includes(CODE_TAG) && r.metadata?.codeHash === hash);
    if (!record) {
      this.codeIndex?.delete(hash);
      return null;
    }
    if (!(Date.parse(String(record.metadata?.expiresAt ?? "")) > this.now())) {
      await this.erase([record], "return code expired");
      return null;
    }
    return { personId: entry.ownerId, facts: await this.facts(entry.ownerId) };
  }

  /**
   * Forgets one answer: the rest are written to a new record and the old one, which held it, is erased verifiably
   * (record, links and its content in the store's own log). found is false when there was nothing to forget.
   */
  async forget(personId: string, slot: Slot): Promise<Erased> {
    const records = await this.factRecords(personId);
    const kept: Partial<Record<Slot, Fact>> = records.length ? PersonMemory.read(records[records.length - 1]!) : {};
    if (!kept[slot]) return { slot, found: false, verified: true };
    delete kept[slot];
    const erased = await this.replace(personId, kept, records, `forget ${slot}`);
    return { slot, found: true, verified: erased && (await this.factRecords(personId)).every((r) => !r.tags.includes(slot)) };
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
