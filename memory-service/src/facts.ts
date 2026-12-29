/**
 * The only things Hello60 may remember: the six answers a person confirmed on the read-back card.
 * Anything else (a name, an email, a phone, free text) is refused here, before it can reach the store.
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
    if (!isSlot(slot)) throw new BadInput(`"${slot.slice(0, 20)}" is not one of the five answers Hello60 may remember`);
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
