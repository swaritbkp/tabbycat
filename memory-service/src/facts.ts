/**
 * The only things Hello60 may remember: the six answers a person confirmed on the read-back card, and (v2, same
 * consent) a few structured extras the chat worked out with them: dependants, city, goals, the pledge, a risk band,
 * holdings by category and the topics they asked about. Every value is a number, a short id or a choice.
 * Anything else (a name, an email, a phone, any free text) is refused here, before it can reach the store.
 */
export const SLOTS = ["age", "spend", "save", "saved", "stop", "equity"] as const;
export type Slot = (typeof SLOTS)[number];
export type Period = "month" | "year";
/** The shares answer is one of the chat's own choices, never free text. */
export const EQUITY = ["hardly_any", "about_a_quarter", "about_half", "most", "not_sure"] as const;
export interface Fact { readonly value: number | string; readonly period?: Period }
export type Facts = { readonly [K in Slot]?: Fact };

const AGE: Record<"age" | "stop", [number, number]> = { age: [18, 70], stop: [30, 75] };
const MAX_RUPEES = 1_000_000_000_000;      // one lakh crore: far above any answer, small enough to stay exact
const PERIOD_SLOTS = new Set<Slot>(["spend", "save"]);

export class BadInput extends Error {}

export function isSlot(x: unknown): x is Slot {
  return typeof x === "string" && (SLOTS as readonly string[]).includes(x);
}

function plain(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x) && Object.getPrototypeOf(x) === Object.prototype;
}

/** Checks one request's facts and returns a clean copy. Throws BadInput with a reason a developer can act on. */
export function parseFacts(input: unknown): Facts {
  if (!plain(input)) throw new BadInput("facts must be an object");
  const out: Partial<Record<Slot, Fact>> = {};
  for (const [slot, raw] of Object.entries(input)) {
    if (!isSlot(slot)) throw new BadInput(`"${slot.slice(0, 20)}" is not one of the six answers Hello60 may remember`);
    if (!plain(raw)) throw new BadInput(`${slot} must be an object`);
    const keys = Object.keys(raw);
    if (keys.some((k) => k !== "value" && k !== "period")) throw new BadInput(`${slot} takes only value and period`);
    const value = raw.value;
    if (slot === "equity") {
      if (typeof value !== "string" || !(EQUITY as readonly string[]).includes(value) || "period" in raw) {
        throw new BadInput(`equity must be one of ${EQUITY.join(", ")}`);
      }
      out.equity = { value };
      continue;
    }
    if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
      throw new BadInput(`${slot} needs a whole number`);
    }
    if (slot === "age" || slot === "stop") {
      const [lo, hi] = AGE[slot];
      if (value < lo || value > hi) throw new BadInput(`${slot} must be between ${lo} and ${hi}`);
    } else if (value > MAX_RUPEES) {
      throw new BadInput(`${slot} is too large`);
    }
    if (PERIOD_SLOTS.has(slot)) {
      if (raw.period !== "month" && raw.period !== "year") throw new BadInput(`${slot} needs a period: month or year`);
      out[slot] = { value, period: raw.period };
    } else {
      if ("period" in raw) throw new BadInput(`${slot} has no period`);
      out[slot] = { value };
    }
  }
  if (Object.keys(out).length === 0) throw new BadInput("nothing to remember");
  return out;
}

/** What the record says, in words, so a person reading an export sees what is kept. The numbers live in metadata. */
export function describe(slot: Slot, f: Fact): string {
  const per = f.period ? ` a ${f.period}` : "";
  if (slot === "equity") return `Share of savings in shares or equity funds: ${String(f.value).replaceAll("_", " ")}.`;
  return {
    age: `Age ${f.value}.`,
    spend: `Home spend of ${f.value} rupees${per}.`,
    save: `Saves ${f.value} rupees${per}.`,
    saved: `Savings so far of ${f.value} rupees.`,
    stop: `Would like work to be optional from age ${f.value}.`,
  }[slot];
}

/** The extras a person may also ask us to keep (schema 2). Structured only: numbers, short ids and choices. */
export const EXTRAS = ["dependants", "city", "goals", "pledge", "risk", "holdings", "topics"] as const;
export type ExtraKey = (typeof EXTRAS)[number];
export type Extras = { readonly [K in ExtraKey]?: unknown };
export type Key = Slot | ExtraKey;
export const TIERS = ["metro", "tier2", "tier3"] as const;
export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;
const ID = /^[a-z][a-z0-9_]{0,31}$/;
const CITY = /^[A-Za-z][A-Za-z .'-]{1,39}$/;

export function isExtra(x: unknown): x is ExtraKey {
  return typeof x === "string" && (EXTRAS as readonly string[]).includes(x);
}

export function isKey(x: unknown): x is Key {
  return isSlot(x) || isExtra(x);
}

function int(x: unknown, lo: number, hi: number, what: string): number {
  if (typeof x !== "number" || !Number.isSafeInteger(x) || x < lo || x > hi) throw new BadInput(`${what} must be a whole number from ${lo} to ${hi}`);
  return x;
}

function id(x: unknown, what: string): string {
  if (typeof x !== "string" || !ID.test(x)) throw new BadInput(`${what} must be a short id`);
  return x;
}

function only(o: Record<string, unknown>, keys: readonly string[], what: string): void {
  const extra = Object.keys(o).find((k) => !keys.includes(k));
  if (extra !== undefined) throw new BadInput(`${what} takes only ${keys.join(", ")}`);
}

function list(x: unknown, max: number, what: string): unknown[] {
  if (!Array.isArray(x) || x.length > max) throw new BadInput(`${what} must be a list of at most ${max}`);
  return x;
}

/** Checks one request's extras and returns a clean copy. Throws BadInput with a reason a developer can act on. */
export function parseExtras(input: unknown): Extras {
  if (!plain(input)) throw new BadInput("extras must be an object");
  const out: Record<string, unknown> = {};
  for (const [k, raw] of Object.entries(input)) {
    if (!isExtra(k)) throw new BadInput(`"${k.slice(0, 20)}" is not something Hello60 may remember`);
    if (k === "topics") {
      out.topics = [...new Set(list(raw, 12, "topics").map((t) => id(t, "a topic")))];
      continue;
    }
    if (k === "goals" || k === "holdings") {
      out[k] = list(raw, k === "goals" ? 3 : 12, k).map((g) => {
        if (!plain(g)) throw new BadInput(`each of ${k} must be an object`);
        if (k === "goals") {
          only(g, ["kind", "cost", "years"], "a goal");
          return { kind: id(g.kind, "a goal's kind"), cost: int(g.cost, 1, MAX_RUPEES, "a goal's cost"), years: int(g.years, 1, 40, "a goal's years") };
        }
        only(g, ["category", "amount"], "a holding");
        return { category: id(g.category, "a holding's category"), amount: int(g.amount, 0, MAX_RUPEES, "a holding's amount") };
      });
      continue;
    }
    if (!plain(raw)) throw new BadInput(`${k} must be an object`);
    if (k === "dependants") {
      only(raw, ["count", "youngest_age"], "dependants");
      const d: Record<string, number> = { count: int(raw.count, 0, 10, "dependants' count") };
      if (raw.youngest_age !== undefined) d.youngest_age = int(raw.youngest_age, 0, 30, "the youngest dependant's age");
      out.dependants = d;
    } else if (k === "city") {
      only(raw, ["tier", "name"], "city");
      if (typeof raw.tier !== "string" || !(TIERS as readonly string[]).includes(raw.tier)) throw new BadInput(`city tier must be one of ${TIERS.join(", ")}`);
      if (raw.name !== undefined && (typeof raw.name !== "string" || !CITY.test(raw.name))) throw new BadInput("a city name is letters only");
      out.city = raw.name === undefined ? { tier: raw.tier } : { tier: raw.tier, name: raw.name };
    } else if (k === "pledge") {
      only(raw, ["pct", "month"], "pledge");
      if (typeof raw.pct !== "number" || !(raw.pct > 0 && raw.pct <= 0.5)) throw new BadInput("pledge pct must be above 0 and at most 0.5");
      if (typeof raw.month !== "string" || !(MONTHS as readonly string[]).includes(raw.month)) throw new BadInput("pledge month must be Jan to Dec");
      out.pledge = { pct: raw.pct, month: raw.month };
    } else if (k === "risk") {
      only(raw, ["name"], "risk");
      out.risk = { name: id(raw.name, "a risk band") };
    }
  }
  return out as Extras;
}

/** What an extra says, in words, for the record's content (an export or the panel). The values live in metadata. */
export function describeExtra(k: ExtraKey, v: unknown): string {
  const o = v as Record<string, unknown>;
  switch (k) {
    case "dependants": return `Dependants: ${o.count}${o.youngest_age !== undefined ? `, youngest aged ${o.youngest_age}` : ""}.`;
    case "city": return `City: ${o.name ?? "not named"} (${o.tier}).`;
    case "goals": return `Goals: ${(v as { kind: string; cost: number; years: number }[]).map((g) => `${g.kind.replaceAll("_", " ")} of ${g.cost} rupees in ${g.years} years`).join("; ")}.`;
    case "pledge": return `Pledge: raise saving by ${Math.round(Number(o.pct) * 100)}% each ${o.month}.`;
    case "risk": return `Risk profile: ${String(o.name).replaceAll("_", " ")}.`;
    case "holdings": return `Holdings: ${(v as { category: string; amount: number }[]).map((h) => `${h.category.replaceAll("_", " ")} ${h.amount} rupees`).join("; ")}.`;
    case "topics": return `Asked about: ${(v as string[]).map((t) => t.replaceAll("_", " ")).join(", ")}.`;
  }
}
