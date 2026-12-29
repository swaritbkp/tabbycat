/**
 * The HTTP face of Hello60's memory. Only the Python app calls it, with a shared secret token; it is not meant to
 * be reachable from the internet. JSON in, JSON out, small bodies, no other routes.
 *
 *   GET  /health          {ok, store}; 503 when a real write fails       no token
 *   POST /v1/facts        {person_id?, facts}      -> {person_id, saved}  save or replace confirmed answers
 *   POST /v1/codes        {person_id}              -> {code, expires_at}  a new return code; older ones stop working
 *   POST /v1/recall       {code, client}           -> {person_id, facts}  404 wrong or expired, 429 too many tries
 *   POST /v1/facts/get    {person_id}              -> {facts}             what is remembered now, read from the store
 *   POST /v1/forget       {person_id, slot}        -> {slot, found, verified}
 *   POST /v1/forget-all   {person_id}              -> {erased, verified}
 *   GET  /metrics         Prometheus text: requests by route and status, latency, people and records kept
 *
 * Every request writes one JSON log line: route, status and milliseconds. Never a body, an id or a code.
 */
import { createHash, timingSafeEqual } from "node:crypto";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { BadInput, isSlot, parseFacts } from "./facts.ts";
import { isPersonId, type PersonMemory } from "./memory.ts";

const MAX_BODY = 8 * 1024;

/** Wrong return codes: a few per chat in a window, and a ceiling across all chats, so codes can't be guessed. */
export class WrongTries {
  private readonly perClient: number;
  private readonly windowMs: number;
  private readonly globalPerMinute: number;
  private readonly now: () => number;
  private readonly byClient = new Map<string, number[]>();
  private global: number[] = [];

  constructor(o: { perClient: number; windowMs: number; globalPerMinute: number; now?: () => number }) {
    this.perClient = o.perClient;
    this.windowMs = o.windowMs;
    this.globalPerMinute = o.globalPerMinute;
    this.now = o.now ?? Date.now;
  }

  private recent(client: string): number[] {
    const t = this.now();
    this.global = this.global.filter((x) => t - x < 60_000);
    const mine = (this.byClient.get(client) ?? []).filter((x) => t - x < this.windowMs);
    if (mine.length) this.byClient.set(client, mine); else this.byClient.delete(client);
    return mine;
  }

  blockedClient(client: string): boolean {
    return this.recent(client).length >= this.perClient;
  }

  blockedGlobal(): boolean {
    this.recent("");
    return this.global.length >= this.globalPerMinute;
  }

  wrong(client: string): void {
    const t = this.now();
    this.byClient.set(client, [...this.recent(client), t]);
    this.global.push(t);
  }
}

/** A ceiling on new people a minute, so a flood of saves can't grow the store without limit. */
export class NewPeople {
  private readonly perMinute: number;
  private readonly now: () => number;
  private seen: number[] = [];

  constructor(perMinute: number, now: () => number = Date.now) {
    this.perMinute = perMinute;
    this.now = now;
  }

  take(): boolean {
    const t = this.now();
    this.seen = this.seen.filter((x) => t - x < 60_000);
    if (this.seen.length >= this.perMinute) return false;
    this.seen.push(t);
    return true;
  }
}

/** Request counts and latency by route and status, for GET /metrics. */
export class Metrics {
  private readonly counts = new Map<string, number>();
  private readonly ms = new Map<string, { sum: number; n: number }>();

  observe(route: string, status: number, ms: number): void {
    const k = `route="${route}",status="${status}"`;
    this.counts.set(k, (this.counts.get(k) ?? 0) + 1);
    const m = this.ms.get(route) ?? { sum: 0, n: 0 };
    this.ms.set(route, { sum: m.sum + ms, n: m.n + 1 });
  }

  render(extra: Record<string, number>): string {
    const out = ["# TYPE memory_requests_total counter"];
    for (const [k, v] of this.counts) out.push(`memory_requests_total{${k}} ${v}`);
    out.push("# TYPE memory_request_ms summary");
    for (const [r, m] of this.ms) out.push(`memory_request_ms_sum{route="${r}"} ${m.sum.toFixed(1)}`, `memory_request_ms_count{route="${r}"} ${m.n}`);
    for (const [name, v] of Object.entries(extra)) out.push(`# TYPE ${name} gauge`, `${name} ${v}`);
    return out.join("\n") + "\n";
  }
}

function digest(s: string): Buffer {
  return createHash("sha256").update(s).digest();
}

function reply(res: ServerResponse, status: number, body: unknown): number {
  send(res, status, body);
  return status;
}

function send(res: ServerResponse, status: number, body: unknown): void {
  const text = JSON.stringify(body);
  res.writeHead(status, { "content-type": "application/json", "cache-control": "no-store", "content-length": Buffer.byteLength(text) });
  res.end(text);
}

async function readJson(req: IncomingMessage): Promise<Record<string, unknown>> {
  let size = 0;
  const parts: Buffer[] = [];
  for await (const chunk of req) {
    size += (chunk as Buffer).length;
    if (size > MAX_BODY) throw new BadInput("body too large");
    parts.push(chunk as Buffer);
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(Buffer.concat(parts).toString("utf8") || "{}");
  } catch {
    throw new BadInput("body is not JSON");
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) throw new BadInput("body must be an object");
  return parsed as Record<string, unknown>;
}

function personId(body: Record<string, unknown>, required: true): string;
function personId(body: Record<string, unknown>, required: false): string | undefined;
function personId(body: Record<string, unknown>, required: boolean): string | undefined {
  const p = body.person_id;
  if (p === undefined && !required) return undefined;
  if (!isPersonId(p)) throw new BadInput("person_id is missing or malformed");
  return p;
}

export interface ServerOptions {
  readonly token: string;
  readonly tries: WrongTries;
  readonly newPeople?: NewPeople;
  readonly metrics?: Metrics;
  readonly log?: (line: Record<string, unknown>) => void;
  /** A real write to the store's folder; /health is 503 when it fails, so a broken volume shows as down. */
  readonly health?: () => Promise<boolean>;
}

const KNOWN = new Set(["/health", "/metrics", "/v1/facts", "/v1/codes", "/v1/recall", "/v1/facts/get", "/v1/forget", "/v1/forget-all"]);

export function createMemoryServer(mem: PersonMemory, o: ServerOptions): Server {
  const want = digest(o.token);
  const newPeople = o.newPeople ?? new NewPeople(120);
  const metrics = o.metrics ?? new Metrics();
  const log = o.log ?? ((line) => console.log(JSON.stringify(line)));
  const authorised = (req: IncomingMessage): boolean => {
    const h = req.headers.authorization ?? "";
    return h.startsWith("Bearer ") && timingSafeEqual(digest(h.slice(7)), want);
  };

  const routes: Record<string, (body: Record<string, unknown>) => Promise<[number, unknown]>> = {
    "/v1/facts": async (b) => {
      const pid = personId(b, false);
      const facts = parseFacts(b.facts);
      if (pid === undefined && !newPeople.take()) return [429, { error: "busy" }];
      const r = await mem.save(pid, facts);
      return [200, { person_id: r.personId, saved: r.saved }];
    },
    "/v1/codes": async (b) => {
      const r = await mem.issueCode(personId(b, true));
      return [200, { code: r.code, expires_at: r.expiresAt }];
    },
    "/v1/recall": async (b) => {
      const client = typeof b.client === "string" && b.client.length <= 128 ? b.client : "";
      if (!client || typeof b.code !== "string") throw new BadInput("code and client are needed");
      // Five wrong codes lock that chat, even for a right one: that is the guard against guessing from one place.
      if (o.tries.blockedClient(client)) return [429, { error: "too_many_tries" }];
      // A right code always gets through the overall ceiling, so one person can't lock everyone else out.
      const hit = await mem.recall(b.code);
      if (hit) return [200, { person_id: hit.personId, facts: hit.facts }];
      const flooded = o.tries.blockedGlobal();
      o.tries.wrong(client);
      return flooded ? [429, { error: "too_many_tries" }] : [404, { error: "no_match" }];
    },
    "/v1/facts/get": async (b) => [200, { facts: await mem.facts(personId(b, true)) }],
    "/v1/forget": async (b) => {
      if (!isSlot(b.slot)) throw new BadInput("slot must be one of age, spend, save, saved, stop");
      return [200, await mem.forget(personId(b, true), b.slot)];
    },
    "/v1/forget-all": async (b) => [200, await mem.forgetAll(personId(b, true))],
  };

  const handle = async (req: IncomingMessage, res: ServerResponse, path: string): Promise<number> => {
    try {
      if (req.method === "GET" && path === "/health") {
        const ok = o.health ? await o.health() : true;
        return reply(res, ok ? 200 : 503, { ok, store: "omega-memory", ...(ok ? {} : { why: "the store can't be written" }) });
      }
      if (!authorised(req)) return reply(res, 401, { error: "unauthorised" });
      if (req.method === "GET" && path === "/metrics") {
        const st = await mem.stats();
        const text = metrics.render({ memory_people: st.people, memory_records: st.records });
        res.writeHead(200, { "content-type": "text/plain; version=0.0.4", "cache-control": "no-store" });
        res.end(text);
        return 200;
      }
      const route = req.method === "POST" ? routes[path] : undefined;
      if (!route) return reply(res, 404, { error: "not_found" });
      const [status, body] = await route(await readJson(req));
      return reply(res, status, body);
    } catch (e) {
      if (e instanceof BadInput) return reply(res, 400, { error: "bad_input", why: e.message });
      // Never echo the error: it could name a file path. The Python app treats this as "memory is down".
      log({ event: "memory_error", kind: e instanceof Error ? e.name : "unknown" });
      return reply(res, 503, { error: "store_unavailable" });
    }
  };

  return createServer(async (req, res) => {
    const started = performance.now();
    const raw = (req.url ?? "/").split("?")[0] ?? "/";
    const path = KNOWN.has(raw) ? raw : "other";
    const status = await handle(req, res, raw);
    const ms = Math.round((performance.now() - started) * 10) / 10;
    metrics.observe(path, status, ms);
    if (path !== "/health") log({ event: "memory_request", route: path, status, ms });
  });
}
