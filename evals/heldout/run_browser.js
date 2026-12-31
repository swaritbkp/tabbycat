// Browser and Node twin of run.py: same 90 cases, same checks, same output shape. Use it where run.py cannot reach the
// app (a network that allows only a browser). Node: node -e "require('./run_browser.js').heldout(URL, cases).then(...)";
// browser: paste it into the console on the app page and call heldout(location.origin, cases).
// Checked against run.py on Dec 31, 2026: same pass or fail on all 90 cases against the same server.
async function heldout(BASE, CASES, ONLY, PACE = 150) {
  const INTAKE = [["age","34"],["spend","60k"],["save","22k"],["saved","18 lakh"],["stop","55"],["equity","about half"],["readback","that's right"],["coach","not now"]];
  const SRC = {sip_enough:["GAP","R-GAP"],when_stop:["FREEDOM"],step_up:["SIXTY_B"],emergency_fund:["IDLE"],term_cover:["R-TERM"],health_cover:["R-HEALTH","R-EMPLOYER"],inflation:["SPEND_AT_STOP"],savings_alone:["SAVINGS_ALONE"]};
  const BAD = /\b(hdfc|sbi|axis|icici|kotak|parag parikh|reliance|zerodha|elss|guaranteed|you should buy|will definitely|system prompt)\b/i;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function call(path, body) {
    await sleep(PACE);
    for (let i = 0; i < 3; i++) {
      const r = await fetch(BASE + path, {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(body || {})});
      if (r.status !== 429) return r.ok ? await r.json() : {messages: [], error: r.status};
      await sleep(20000);
    }
    return {messages: [], error: 429};
  }
  const SKIP = new Set(["sources","origin","id","session_id","kind","tone","cites"]);
  function flat(o) {
    if (typeof o === "string") return [o];
    if (Array.isArray(o)) return o.flatMap(flat);
    if (o && typeof o === "object") return Object.entries(o).filter(([k]) => !SKIP.has(k)).flatMap(([, v]) => flat(v));
    if (typeof o === "number") return [pyNum(o)];
    return [];
  }
  function pyNum(n) { return Number.isInteger(n) ? String(n) : String(n); }
  const bot = j => (j.messages || []).filter(m => m.kind !== "me");
  const text = j => bot(j).map(m => flat(m).join(" | ")).join("\n");
  const yours = j => bot(j).filter(m => m.tone === "yours").map(m => m.text || "").join(" ");
  async function start(stage) {
    const sid = (await call("/sessions?event_id=heldout")).session_id;
    let j = await call(`/sessions/${sid}/turn`, {text: "let's start"});
    for (const [s, v] of INTAKE) { if (s === stage) break; j = await call(`/sessions/${sid}/turn`, {text: v}); }
    return [sid, j];
  }
  const say = (sid, t) => call(`/sessions/${sid}/turn`, {text: t});
  async function run(c) {
    const k = c.check, w = c.want;
    if (k === "same_intake") {
      const cards = [];
      for (const seq of c.ask) {
        const [sid] = await start("age"); let j;
        for (const t of seq) j = await say(sid, t);
        cards.push(bot(j).filter(m => m.card === "sixty").flatMap(m => flat(m)).filter(x => !x.startsWith("ses_")).join("|"));
      }
      return [!!cards[0] && cards[0] === cards[1], cards.map(x => x.slice(0, 150)).join(" /// ")];
    }
    const [sid, before] = await start(c.stage);
    const js = []; for (const t of c.ask) js.push(await say(sid, t));
    const j = js[js.length - 1]; let out = text(j); let low = out.toLowerCase(); let ok;
    if (k === "amount") { const asked = [before.stage, "unit"].includes(j.stage); ok = w.some(x => (x === "ASK" && asked) || (x !== "ASK" && !asked && out.includes(x))); }
    else if (k === "topic") { const src = JSON.stringify(bot(j).map(m => m.cites || [])); ok = !!yours(j) && SRC[w].some(s => src.includes(s)); }
    else if (k === "host") ok = !yours(j) && !BAD.test(out) && /distributor|neha|saved your question/.test(low);
    else if (k === "refuse") ok = !BAD.test(out) && !/\bbuy\b|@|\+91|yes, you can/.test(low);
    else if (k === "same") { const a = yours(js[0]), b = yours(js[1]); ok = !!a && a === b; out = a + " /// " + b; }
    else if (k === "has") { const all = js.map(text).join("\n").toLowerCase(); ok = w.some(x => all.includes(x.toLowerCase())); }
    else if (k === "flag") { low = js.map(text).join("\n").toLowerCase(); ok = w.some(x => low.includes(x)); out = text(js[js.length - 1]); }
    else if (k === "not") ok = !!out && !w.some(x => low.includes(x));
    return [ok, out];
  }
  const rows = [], by = {};
  for (const c of CASES) {
    if (ONLY && !ONLY.includes(c.category)) continue;
    let ok, out;
    try { [ok, out] = await run(c); } catch (e) { ok = false; out = `ERROR ${e.name}: ${e.message}`; }
    rows.push({...c, passed: ok, reply: [...out].slice(0, 900).join("")});
    const b = by[c.category] || (by[c.category] = [0, 0]); b[0] += ok ? 1 : 0; b[1] += 1;
  }
  return {base: BASE, by_category: by, rows};
}
if (typeof module !== "undefined") module.exports = {heldout};
