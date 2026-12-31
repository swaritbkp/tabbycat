/**
 * Hello60's memory of one person, kept in Omega Memory. Omega is the store of record: nothing else keeps these
 * facts between chats.
 *
 *   the answers    user-scoped records per person, owned by a random person id (ownerId), kind "semantic". Each
 *                  change writes revision N+1 that supersedes N (Omega's supersedes key and a bitemporal envelope:
 *                  when it became true, when we learned it) and carries Omega's provenance header. One earlier
 *                  revision is kept, so the host can see what changed since last time and the person can see the
 *                  old value; anything older is erased verifiably.
 *   per answer     when it was last told us (since), so "spend up since Dec 31" needs no guess
 *   a return code  one user-scoped record holding only the code's SHA-256, with Omega's own expiresAt
 *   a device       one user-scoped record holding only a device token's SHA-256: the same phone can come back
 *                  without typing the code (the chat still asks "is this you?" before using anything)
 *   forgetting     verifiablyDeleteMemories: each record, its links and its content in the store's log, re-checked;
 *                  a forgotten answer leaves every revision that held it, not just the newest
 *   the journal    a hash-chained Omega event log of what happened (remembered, changed, recalled, forgot), by key
 *                  name only, never a value; erased with the person
 *
 * Every read for a person goes through the store's tenant gate with identity { ownerId }, so a person id only
 * ever sees its own records. Only a code or device lookup reads across people: it compares hashes and returns one
 * owner. Records written before revisions (schema 1: the six answers only) load unchanged.
 */
import { createHash, randomBytes, randomInt } from "node:crypto";
import {
  createBitemporalEnvelope, createMemoryRecord, exportPortableMemoryBundle, memoryDeletionReceiptToJson,
  recheckMemoryDeletionReceipt, stampMemoryProvenance, verifiablyDeleteMemories, verifyPortableMemoryBundle, withBitemporalEnvelope,
  type MemoryRecord, type MemoryStore,
} from "@future-agi/omega-memory";
import {
  EXTRAS, SLOTS, describe, describeExtra, isExtra, isSlot, type ExtraKey, type Extras, type Fact, type Facts,
  type Key, type Slot,
} from "./facts.ts";

const FACT_TAG = "hello60-fact";
const CODE_TAG = "hello60-return-code";
const DEVICE_TAG = "hello60-device";
// Letters only, without I, L and O, which read like digits: no digit in a code, so it can't be mistaken for an amount.
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ";
const CODE_LETTERS = 20;                  // 23^20 is about 2^90 possible codes
const PERSON_ID = /^p_[0-9a-f]{32}$/;
const DEVICE_TOKEN = /^d_[A-Za-z0-9_-]{43}$/;
const SCHEMA = 2;

export interface JournalEntry { readonly at: string; readonly op: string; readonly keys: readonly string[]; readonly extra?: Record<string, unknown> }
export interface Journal {
  /** One event: what happened to which keys. Never a value. */
  append(personId: string, op: string, keys: readonly string[], extra?: Record<string, string | number | boolean>): void;
  /** This person's events, oldest first. */
  list(personId: string): JournalEntry[];
  /** Erase this person's events for good (the chain is rebuilt and an erasure anchor is kept). */
  forget(personId: string): number;
  /** Re-hash the whole chain. */
  verify(): { ok: boolean; checked: number };
}

export interface MemoryOptions {
  readonly codeTtlMs: number;
  readonly now?: () => number;
  /** Called with each erasure receipt (ids, counts and a keyed digest; never the content), for the audit log. */
  readonly onReceipt?: (receipt: Record<string, unknown>) => void;
  readonly journal?: Journal;
}
export interface Erased { readonly slot: Key; readonly found: boolean; readonly verified: boolean }
export interface Version {
  readonly facts: Facts;
  readonly extras: Extras;
  /** When each kept key was last told us (ISO). */
  readonly since: Partial<Record<Key, string>>;
  readonly revision: number;
  readonly at: string;
}
export interface Profile extends Version {
  /** The revision before this one, kept so a change can be shown old beside new. Null when there is none. */
  readonly previous: Version | null;
}
export type Found = { personId: string } & Profile;

export function isPersonId(x: unknown): x is string {
  return typeof x === "string" && PERSON_ID.test(x);
}

export function isDeviceToken(x: unknown): x is string {
  return typeof x === "string" && DEVICE_TOKEN.test(x);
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

function hashDevice(token: string): string {
  return createHash("sha256").update(`hello60-device:${token}`).digest("hex");
}

function newCode(): string {
  let s = "";
  for (let i = 0; i < CODE_LETTERS; i++) s += ALPHABET[randomInt(ALPHABET.length)];
  return s.match(/.{5}/g)!.join("-");
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

function revisionOf(r: MemoryRecord): number {
  return typeof r.metadata?.revision === "number" ? r.metadata.revision : 1;
}

type Index = Map<string, { ownerId: string; expiresAt: number }>;
type Which = "codes" | "devices";
const KIND: Record<Which, { tag: string; field: "codeHash" | "deviceHash" }> = {
  codes: { tag: CODE_TAG, field: "codeHash" },
  devices: { tag: DEVICE_TAG, field: "deviceHash" },
};

export class PersonMemory {
  private readonly store: MemoryStore;
  private readonly ttl: number;
  private readonly now: () => number;
  private readonly onReceipt: ((r: Record<string, unknown>) => void) | undefined;
  private readonly journal: Journal | undefined;
  /**
   * Code and device hashes -> owner, built once from the store and kept in step with every write and erase, so a
   * return code or device is found without reading every record. The store stays the record: rebuilt on start.
   */
  private index: Record<Which, Index> | undefined;

  constructor(store: MemoryStore, opts: MemoryOptions) {
    this.store = store;
    this.ttl = opts.codeTtlMs;
    this.now = opts.now ?? Date.now;
    this.onReceipt = opts.onReceipt;
    this.journal = opts.journal;
  }

  private iso(): string {
    return new Date(this.now()).toISOString();
  }

  private async indexes(): Promise<Record<Which, Index>> {
    if (!this.index) {
      const index: Record<Which, Index> = { codes: new Map(), devices: new Map() };
      for (const r of await this.store.list("user")) {
        for (const which of ["codes", "devices"] as const) {
          const h = r.metadata?.[KIND[which].field];
          if (r.tags.includes(KIND[which].tag) && typeof h === "string" && r.ownerId) {
            index[which].set(h, { ownerId: r.ownerId, expiresAt: Date.parse(String(r.metadata?.expiresAt ?? "")) });
          }
        }
      }
      this.index = index;
    }
    return this.index;
  }

  /** How many people and records the store holds, for /metrics. */
  async stats(): Promise<{ people: number; records: number }> {
    const all = (await this.store.list("user")).filter((r) => [FACT_TAG, CODE_TAG, DEVICE_TAG].some((t) => r.tags.includes(t)));
    return { people: new Set(all.map((r) => r.ownerId)).size, records: all.length };
  }

  private async own(personId: string): Promise<MemoryRecord[]> {
    if (!isPersonId(personId)) throw new Error("bad person id");
    return this.store.list("user", { identity: { ownerId: personId } });
  }

  /**
   * Erases records as one request. Revisions overlap: a later one names the earlier (supersedes) and repeats its
   * unchanged answers, so while the set is being erased one by one, an earlier receipt can read "residual" because a
   * later revision, not yet erased, still holds that text. So every receipt that read residual is checked again
   * against the store once the whole set is gone (Omega's recheck: the id is absent, no live record or log entry
   * holds its content or digest). Only that second check can clear it; anything still found stays a failure.
   */
  private async erase(records: readonly MemoryRecord[], reason: string): Promise<boolean> {
    if (!records.length) return true;
    const receipts = await verifiablyDeleteMemories(this.store, records.map((r) => r.id), { reason, requestedBy: "the person, in the chat" });
    let ok = true;
    for (const [i, first] of receipts.entries()) {
      let receipt = first as typeof first & { recheckedAfterSet?: true };
      if (receipt.found && receipt.deleted && !receipt.verified) {
        const again = await recheckMemoryDeletionReceipt(this.store, {
          recordId: receipt.recordId, found: true, contentSha256: receipt.contentSha256, verified: true });
        if (again.verified) receipt = { ...receipt, verified: true, auditContentResidual: false, recheckedAfterSet: true };
      }
      ok &&= receipt.found && receipt.verified && !receipt.auditContentResidual;
      const r = records[i]!;
      for (const which of ["codes", "devices"] as const) {
        const h = r.metadata?.[KIND[which].field];
        if (typeof h === "string") this.index?.[which].delete(h);
      }
      this.onReceipt?.(memoryDeletionReceiptToJson(receipt) as Record<string, unknown>);
    }
    return ok;
  }

  /** One revision read back. A schema-1 record holds only the six answers; its time is when it was written. */
  private static read(r: MemoryRecord): Version {
    const facts: Partial<Record<Slot, Fact>> = {};
    const kept = r.metadata?.facts;
    if (typeof kept === "object" && kept !== null && !Array.isArray(kept)) {
      for (const [slot, f] of Object.entries(kept)) {
        if (!isSlot(slot) || typeof f !== "object" || f === null || Array.isArray(f)) continue;
        if (slot === "equity" ? typeof f.value !== "string" : typeof f.value !== "number") continue;
        const value = f.value as number | string;
        facts[slot] = f.period === "month" || f.period === "year" ? { value, period: f.period } : { value };
      }
    }
    const extras: Record<string, unknown> = {};
    const ex = r.metadata?.extras;
    if (typeof ex === "object" && ex !== null && !Array.isArray(ex)) {
      for (const [k, v] of Object.entries(ex)) if (isExtra(k) && v !== null && v !== undefined) extras[k] = v;
    }
    const s = r.metadata?.since;
    const times = typeof s === "object" && s !== null && !Array.isArray(s) ? (s as Record<string, unknown>) : {};
    const since: Partial<Record<Key, string>> = {};
    for (const k of [...Object.keys(facts), ...Object.keys(extras)] as Key[]) {
      since[k] = typeof times[k] === "string" ? (times[k] as string) : r.createdAt;
    }
    return { facts, extras: extras as Extras, since, revision: revisionOf(r), at: r.createdAt };
  }

  /** The person's answer records, oldest revision first. */
  private async factRecords(personId: string): Promise<MemoryRecord[]> {
    return (await this.own(personId)).filter((r) => r.tags.includes(FACT_TAG))
      .sort((a, b) => revisionOf(a) - revisionOf(b) || a.createdAt.localeCompare(b.createdAt));
  }

  private static keys(v: { facts: Facts; extras: Extras }): Key[] {
    return [...SLOTS.filter((k) => v.facts[k]), ...EXTRAS.filter((k) => v.extras[k] !== undefined)];
  }

  private static content(v: { facts: Facts; extras: Extras }): string {
    const parts: string[] = SLOTS.filter((k) => v.facts[k]).map((k) => describe(k, v.facts[k]!));
    for (const k of EXTRAS) if (v.extras[k] !== undefined) parts.push(describeExtra(k, v.extras[k]));
    return parts.join(" ");
  }

  private static value(v: { facts: Facts; extras: Extras }, k: Key): unknown {
    return isSlot(k) ? v.facts[k] : v.extras[k as ExtraKey];
  }

  /**
   * Writes revision N+1 and erases what it no longer needs. The new record is stored before anything goes, so a
   * crash in between never loses an answer; reads take the newest revision. keep is the one earlier record still
   * kept for "what changed" (null after a forget, so a forgotten value leaves every revision).
   */
  private async write(pid: string, v: { facts: Facts; extras: Extras; since: Partial<Record<Key, string>> },
    records: readonly MemoryRecord[], keep: MemoryRecord | null, reason: string): Promise<boolean> {
    const keys = PersonMemory.keys(v);
    let fresh: MemoryRecord | undefined;
    if (keys.length) {
      const newest = records[records.length - 1];
      const at = this.iso();
      const envelope = createBitemporalEnvelope({ validFrom: at, recordedAt: at, coverage: "asserted", ...(newest ? { supersedes: newest.id } : {}) });
      const metadata = withBitemporalEnvelope({
        schema: SCHEMA, revision: (newest ? revisionOf(newest) : 0) + 1,
        facts: { ...v.facts } as never, extras: { ...v.extras } as never, since: { ...v.since } as never,
        ...(newest ? { supersedes: [newest.id] } : {}),
      }, envelope);
      fresh = await this.store.put(stampMemoryProvenance(createMemoryRecord({
        scope: "user", ownerId: pid, kind: "semantic", tags: [FACT_TAG, ...keys], importance: 0.8,
        // Each revision says which it is: the answers as kept at that revision. So a later revision that keeps the
        // same answers never holds an earlier one's exact text, and a forget's checks can tell "still kept" from a copy.
        content: `Revision ${(newest ? revisionOf(newest) : 0) + 1}. ${PersonMemory.content(v)}`, metadata,
      }), { source: "conversation", note: "confirmed by the person in the chat", now: () => this.iso() }));
    }
    return this.erase(records.filter((r) => r.id !== fresh?.id && r.id !== keep?.id), reason);
  }

  /**
   * Saves confirmed answers and extras, replacing any earlier value for the same key. A new person gets a new random
   * id. Nothing is written when nothing changed. Returns the keys that changed.
   */
  async save(personId: string | undefined, facts: Facts, extras: Extras = {}): Promise<{ personId: string; saved: Key[] }> {
    const pid = personId ?? `p_${randomBytes(16).toString("hex")}`;
    const records = personId ? await this.factRecords(pid) : [];
    const newest = records[records.length - 1];
    const before: Version | null = newest ? PersonMemory.read(newest) : null;
    const merged = { facts: { ...before?.facts, ...facts }, extras: { ...before?.extras, ...extras } as Extras };
    const changed = PersonMemory.keys(merged).filter((k) => !before || !same(PersonMemory.value(before, k), PersonMemory.value(merged, k)));
    if (!changed.length) return { personId: pid, saved: [] };
    const since = { ...before?.since };
    for (const k of changed) since[k] = this.iso();
    await this.write(pid, { ...merged, since }, records, newest ?? null, `replaced ${changed.join(", ")}`);
    this.journal?.append(pid, before ? "changed" : "remembered", changed);
    return { personId: pid, saved: changed };
  }

  /** The person's remembered answers (the six), from their newest revision. */
  async facts(personId: string): Promise<Facts> {
    return (await this.profile(personId)).facts;
  }

  /** Everything kept for the person: the newest revision, with the one before it for "what changed". */
  async profile(personId: string): Promise<Profile> {
    const records = await this.factRecords(personId);
    const newest = records[records.length - 1];
    if (!newest) return { facts: {}, extras: {}, since: {}, revision: 0, at: "", previous: null };
    const prev = records.length > 1 ? PersonMemory.read(records[records.length - 2]!) : null;
    return { ...PersonMemory.read(newest), previous: prev };
  }

  /** The person's journal (by key name only) and whether the whole chain still verifies. */
  history(personId: string): { events: JournalEntry[]; chain: { ok: boolean; checked: number } | null } {
    if (!isPersonId(personId)) throw new Error("bad person id");
    return this.journal ? { events: this.journal.list(personId), chain: this.journal.verify() } : { events: [], chain: null };
  }

  /**
   * What we keep for the person, as an Omega portable bundle anyone can verify offline (DPDP access). The answer
   * records only: never the code or device hash, which would open the memory.
   */
  async export(personId: string): Promise<{ bundle: unknown; verified: boolean; violations: number; records: number }> {
    const records = await this.factRecords(personId);
    const bundle = exportPortableMemoryBundle(records, { exporterId: "hello60-memory" });
    const v = verifyPortableMemoryBundle(bundle);
    this.journal?.append(personId, "exported", []);
    return { bundle, verified: v.ok, violations: v.violations.length, records: records.length };
  }

  private async issue(personId: string, which: Which, hash: string, content: string): Promise<string> {
    const { tag, field } = KIND[which];
    const old = (await this.own(personId)).filter((r) => r.tags.includes(tag));
    const expiresAt = new Date(this.now() + this.ttl).toISOString();
    const index = await this.indexes();
    await this.store.put(createMemoryRecord({
      scope: "user", ownerId: personId, kind: "procedural", tags: [tag], importance: 0.1, content, metadata: { [field]: hash, expiresAt },
    }));
    index[which].set(hash, { ownerId: personId, expiresAt: Date.parse(expiresAt) });
    await this.erase(old, which === "codes" ? "new return code" : "new device");
    return expiresAt;
  }

  /** A new return code for this person. Any older code stops working. Only the code's hash is stored. */
  async issueCode(personId: string): Promise<{ code: string; expiresAt: string }> {
    const code = newCode();
    const expiresAt = await this.issue(personId, "codes", hashCode(normaliseCode(code)!), "Return code for Hello60 (stored as a hash).");
    this.journal?.append(personId, "code_issued", []);
    return { code, expiresAt };
  }

  /** A device token for this phone, so it can come back without the code. Any older one stops working. Hash only. */
  async issueDevice(personId: string): Promise<{ token: string; expiresAt: string }> {
    const token = `d_${randomBytes(32).toString("base64url")}`;
    const expiresAt = await this.issue(personId, "devices", hashDevice(token), "A phone that may come back to Hello60 (stored as a hash).");
    this.journal?.append(personId, "device_saved", []);
    return { token, expiresAt };
  }

  private async lookup(which: Which, hash: string): Promise<Found | null> {
    const { tag, field } = KIND[which];
    const entry = (await this.indexes())[which].get(hash);
    if (!entry) return null;
    // Confirm against the store itself, through the owner's own tenant gate: the index only says where to look.
    const record = (await this.own(entry.ownerId)).find((r) => r.tags.includes(tag) && r.metadata?.[field] === hash);
    if (!record) {
      this.index?.[which].delete(hash);
      return null;
    }
    if (!(Date.parse(String(record.metadata?.expiresAt ?? "")) > this.now())) {
      await this.erase([record], which === "codes" ? "return code expired" : "device expired");
      return null;
    }
    this.journal?.append(entry.ownerId, which === "codes" ? "recalled_by_code" : "recalled_by_device", []);
    return { personId: entry.ownerId, ...(await this.profile(entry.ownerId)) };
  }

  /** The person a code belongs to and all that is kept, or null for a wrong, old or expired code. */
  async recall(raw: string): Promise<Found | null> {
    const canonical = normaliseCode(raw);
    return canonical ? this.lookup("codes", hashCode(canonical)) : null;
  }

  /** The person a device token belongs to, or null for a wrong, replaced or expired one. */
  async recallDevice(token: string): Promise<Found | null> {
    return isDeviceToken(token) ? this.lookup("devices", hashDevice(token)) : null;
  }

  /** Forgets this phone: its device token stops working. The answers stay. */
  async forgetDevice(personId: string): Promise<{ erased: number; verified: boolean }> {
    const records = (await this.own(personId)).filter((r) => r.tags.includes(DEVICE_TAG));
    const verified = await this.erase(records, "forget this phone");
    if (records.length) this.journal?.append(personId, "device_forgot", []);
    return { erased: records.length, verified };
  }

  /**
   * Forgets one answer or extra: the rest go into a new revision and every earlier revision, each of which held it,
   * is erased verifiably (record, links and its content in the store's own log). found is false when there was
   * nothing to forget.
   */
  async forget(personId: string, key: Key): Promise<Erased> {
    const records = await this.factRecords(personId);
    const newest = records[records.length - 1];
    const v = newest ? PersonMemory.read(newest) : null;
    if (!v || PersonMemory.value(v, key) === undefined) return { slot: key, found: false, verified: true };
    const facts: Partial<Record<Slot, Fact>> = { ...v.facts };
    const extras: Record<string, unknown> = { ...v.extras };
    const since = { ...v.since };
    if (isSlot(key)) delete facts[key]; else delete extras[key];
    delete since[key];
    const erased = await this.write(personId, { facts, extras: extras as Extras, since }, records, null, `forget ${key}`);
    // And read the store back: none of this person's live records holds the forgotten answer, by tag or by its words
    // (the receipts already checked the log for each erased record).
    const words = isSlot(key) ? describe(key, v.facts[key]!) : describeExtra(key as ExtraKey, v.extras[key as ExtraKey]);
    const live = await this.factRecords(personId);
    const verified = erased && live.every((r) => !r.tags.includes(key) && !r.content.includes(words));
    this.journal?.append(personId, "forgot", [key], { verified });
    return { slot: key, found: true, verified };
  }

  /**
   * Erases everyone whose return code and device have both run out (or who never got either), so no answers are
   * left that nobody can reach. Records younger than graceMs are left alone, so a save that is about to get its code
   * is never swept.
   */
  async sweep(graceMs = 10 * 60_000): Promise<number> {
    const byOwner = new Map<string, MemoryRecord[]>();
    for (const r of await this.store.list("user")) {
      if (r.ownerId && isPersonId(r.ownerId) && [FACT_TAG, CODE_TAG, DEVICE_TAG].some((t) => r.tags.includes(t))) {
        byOwner.set(r.ownerId, [...(byOwner.get(r.ownerId) ?? []), r]);
      }
    }
    let erased = 0;
    for (const [owner, records] of byOwner) {
      const live = records.some((r) => (r.tags.includes(CODE_TAG) || r.tags.includes(DEVICE_TAG)) && Date.parse(String(r.metadata?.expiresAt ?? "")) > this.now());
      const fresh = records.some((r) => this.now() - Date.parse(r.createdAt) < graceMs);
      if (live || fresh) continue;
      await this.erase(records, "return code ran out");
      this.journal?.forget(owner);
      erased += records.length;
    }
    return erased;
  }

  /** Forgets the person: every answer, every revision, the return code, the device and their journal. */
  async forgetAll(personId: string): Promise<{ erased: number; verified: boolean; events: number }> {
    const records = await this.own(personId);
    const verified = await this.erase(records, "forget me");
    const events = this.journal?.forget(personId) ?? 0;
    return { erased: records.length, verified, events };
  }
}
