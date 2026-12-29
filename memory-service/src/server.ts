/**
 * The HTTP face of Hello60's memory. Only the Python app calls it, with a shared secret token; it is not meant to
 * be reachable from the internet. JSON in, JSON out, small bodies, no other routes.
 *
 *   GET  /health          {ok, store}                                    no token
 *   POST /v1/facts        {person_id?, facts}      -> {person_id, saved}  save or replace confirmed answers
 *   POST /v1/codes        {person_id}              -> {code, expires_at}  a new return code; older ones stop working
 *   POST /v1/recall       {code, client}           -> {person_id, facts}  404 wrong or expired, 429 too many tries
 *   POST /v1/forget       {person_id, slot}        -> {slot, found, verified}
 *   POST /v1/forget-all   {person_id}              -> {erased, verified}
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

  blocked(client: string): boolean {
    return this.recent(client).length >= this.perClient || this.global.length >= this.globalPerMinute;
  }

  wrong(client: string): void {
    const t = this.now();
    this.byClient.set(client, [...this.recent(client), t]);
    this.global.push(t);
  }
}

function digest(s: string): Buffer {
  return createHash("sha256").update(s).digest();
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

export function createMemoryServer(mem: PersonMemory, o: { token: string; tries: WrongTries }): Server {
  const want = digest(o.token);
  const authorised = (req: IncomingMessage): boolean => {
    const h = req.headers.authorization ?? "";
    return h.startsWith("Bearer ") && timingSafeEqual(digest(h.slice(7)), want);
  };

  const routes: Record<string, (body: Record<string, unknown>) => Promise<[number, unknown]>> = {
    "/v1/facts": async (b) => {
      const r = await mem.save(personId(b, false), parseFacts(b.facts));
      return [200, { person_id: r.personId, saved: r.saved }];
    },
    "/v1/codes": async (b) => {
      const r = await mem.issueCode(personId(b, true));
      return [200, { code: r.code, expires_at: r.expiresAt }];
    },
    "/v1/recall": async (b) => {
      const client = typeof b.client === "string" && b.client.length <= 128 ? b.client : "";
      if (!client || typeof b.code !== "string") throw new BadInput("code and client are needed");
      if (o.tries.blocked(client)) return [429, { error: "too_many_tries" }];
      const hit = await mem.recall(b.code);
      if (!hit) {
        o.tries.wrong(client);
        return [404, { error: "no_match" }];
      }
      return [200, { person_id: hit.personId, facts: hit.facts }];
    },
    "/v1/forget": async (b) => {
      if (!isSlot(b.slot)) throw new BadInput("slot must be one of age, spend, save, saved, stop");
      return [200, await mem.forget(personId(b, true), b.slot)];
    },
    "/v1/forget-all": async (b) => [200, await mem.forgetAll(personId(b, true))],
  };

  return createServer(async (req, res) => {
    try {
      const path = (req.url ?? "/").split("?")[0] ?? "/";
      if (req.method === "GET" && path === "/health") return send(res, 200, { ok: true, store: "omega-memory" });
      if (!authorised(req)) return send(res, 401, { error: "unauthorised" });
      const route = req.method === "POST" ? routes[path] : undefined;
      if (!route) return send(res, 404, { error: "not_found" });
      const [status, body] = await route(await readJson(req));
      return send(res, status, body);
    } catch (e) {
      if (e instanceof BadInput) return send(res, 400, { error: "bad_input", why: e.message });
      // Never echo the error: it could name a file path. The Python app treats this as "memory is down".
      console.error(JSON.stringify({ event: "memory_error", kind: e instanceof Error ? e.name : "unknown" }));
      return send(res, 503, { error: "store_unavailable" });
    }
  });
}
