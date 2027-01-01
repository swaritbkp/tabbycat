/* Hello60 phone side: a thin screen over the agent on the server. Plain JS, no build step.
   The server decides everything (POST /sessions/{id}/turn): what was meant, what to say, which buttons to show.
   This file draws replies, cards and quick replies, sends what the person typed or tapped, and keeps a copy of the
   chat on the phone so a refresh or bad Wi-Fi loses nothing. It reads nothing itself: there is one reader, on the
   server. See docs/AGENT_DESIGN.md. */
(() => {
  "use strict";
  const BOOT = JSON.parse(document.getElementById("boot").textContent);
  const app = document.getElementById("app");
  const live = document.getElementById("live");
  const sheet = document.getElementById("sheet");
  const KEY = "hello60:chat2:" + BOOT.event_id;
  // A return code the person chose to keep on this phone (Omega Memory). Only ever set by their tap on Keep.
  const MEMKEY = "hello60:memory:" + BOOT.event_id;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const host = BOOT.host, first = host.split(" ")[0];

  // The page's security policy blocks inline style attributes, so layout values ride in data-css and are applied here.
  const applyCss = (root) => (root.matches?.("[data-css]") ? [root] : []).concat([...(root.querySelectorAll?.("[data-css]") || [])]).forEach((el) => {
    el.getAttribute("data-css").split(";").forEach((d) => { const i = d.indexOf(":"); if (i > 0) el.style.setProperty(d.slice(0, i).trim(), d.slice(i + 1).trim()); });
    el.removeAttribute("data-css");
  });
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && applyCss(n)))).observe(document.body, { childList: true, subtree: true });

  // ---------- the copy kept on this phone for 7 days: what was shown, and the server's last buttons ----------
  const fresh = () => ({ sid: null, log: [], last: null, savedAt: 0 });
  const KEEP_MS = 7 * 24 * 3600 * 1000;
  const store = (() => { try { localStorage.setItem("hello60:t", "1"); localStorage.removeItem("hello60:t"); return localStorage; } catch { return sessionStorage; } })();
  let S = load();
  function load() {
    try {
      const d = JSON.parse(store.getItem(KEY)) || {};
      if (d.savedAt && Date.now() - d.savedAt > KEEP_MS) { store.removeItem(KEY); return fresh(); }
      return Object.assign(fresh(), d);
    } catch { return fresh(); }
  }
  function save() { try { S.savedAt = Date.now(); store.setItem(KEY, JSON.stringify(S)); } catch { /* private mode */ } }

  // ---------- helpers ----------
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const wait = (ms) => new Promise((r) => setTimeout(r, reduced ? 0 : ms));
  const buzz = () => { if (!reduced && navigator.vibrate) navigator.vibrate(12); };
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  function inr(n) {
    const v = Math.round(Math.abs(n)); let s = String(v);
    if (s.length > 3) s = s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + s.slice(-3);
    return (n < 0 ? "-₹" : "₹") + s;
  }
  function words(n) {
    const a = Math.abs(n), f = (x) => (Math.round(x * 10) / 10).toString();
    if (a >= 1e7) return "₹" + f(n / 1e7) + " crore";
    if (a >= 1e5) return "₹" + f(n / 1e5) + " lakh";
    return inr(n);
  }
  const roundish = (n) => (n >= 1e5 ? n : Math.round(n / 1000) * 1000);
  const ICON = {
    send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
    menu: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
    mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
  };


  // ---------- API with timeout, one retry, a turn id per turn (a repeat gets the first reply) ----------
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  async function api(path, { method = "GET", body, key } = {}) {
    const opts = { method, headers: { Accept: "application/json" } };
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    if (method === "POST") opts.headers["Idempotency-Key"] = key || uuid();
    for (let attempt = 0; attempt < 3; attempt++) {
      const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 15000);
      try {
        const r = await fetch(path, { ...opts, signal: ctl.signal });
        clearTimeout(timer);
        const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
        if (r.status === 409 && r.headers.get("Retry-After") && attempt < 2) { await new Promise((res) => setTimeout(res, 400)); continue; }
        if (!r.ok) throw Object.assign(new Error(problem(data, r.status)), { status: r.status, data });
        return data;
      } catch (e) {
        clearTimeout(timer);
        if (e.status || attempt === 2) throw e.status ? e : Object.assign(new Error("The connection dropped. Your answers are safe on this phone."), { net: true });
        await new Promise((res) => setTimeout(res, 700));
      }
    }
  }
  function problem(data, status) {
    const d = data && (data.detail ?? data.error?.message ?? data.message);
    if (typeof d === "string") return d.charAt(0).toUpperCase() + d.slice(1);
    if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg).replace(/^Value error, /, "");
    if (status === 429) return "That was quick. Please wait a few seconds and try again.";
    return "Something went wrong on our side. Please try again.";
  }

  // ---------- the page: header, the conversation, quick replies and the composer ----------
  app.innerHTML = `
    <header class="head"><span class="mark" aria-hidden="true"><i></i></span><div class="who"><h1>Hello60</h1><span>${esc(BOOT.event_title || first + "'s money talk")}</span></div>
      <button class="ring" type="button" id="ring" aria-label="Your progress" hidden><svg viewBox="0 0 40 40" aria-hidden="true"><circle class="track" cx="20" cy="20" r="16"/><circle class="fill" cx="20" cy="20" r="16" pathLength="100"/></svg><b id="ring-pct">0</b></button>
      <button class="menu" type="button" id="menu" aria-label="Menu">${ICON.menu}</button></header>
    <div class="log" id="log" role="log" aria-live="polite" aria-relevant="additions"></div>
    <div class="dock" id="dock">
      <div class="replies" id="replies" role="group" aria-label="Quick replies"></div>
      <form class="composer" id="composer" autocomplete="off">
        <label class="sr" for="say">Your message</label>
        <textarea id="say" rows="1" maxlength="500" placeholder="Type here" enterkeyhint="send"></textarea>
        <button class="mic" type="button" id="mic" aria-label="Speak instead of typing" aria-pressed="false" hidden>${ICON.mic}</button>
        <button class="send" type="submit" aria-label="Send">${ICON.send}</button>
      </form>
    </div>`;
  const log = $("#log"), replies = $("#replies"), say = $("#say"), composer = $("#composer"), dock = $("#dock");

  // ---------- speak instead of type (where the browser can; the words land in the box to check before sending) ----------
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  const mic = $("#mic");
  if (Speech) {
    mic.hidden = false;
    let rec = null;
    const stop = () => { rec?.stop(); rec = null; mic.classList.remove("on"); mic.setAttribute("aria-pressed", "false"); };
    mic.addEventListener("click", () => {
      if (rec) return stop();
      rec = new Speech();
      rec.lang = "en-IN"; rec.interimResults = true; rec.maxAlternatives = 1;
      const before = say.value ? say.value.trimEnd() + " " : "";
      rec.onresult = (e) => { say.value = before + [...e.results].map((r) => r[0].transcript).join(" "); say.dispatchEvent(new Event("input")); };
      rec.onerror = (e) => { stop(); if (e.error === "not-allowed") local("I can't use the microphone here. Typing works just as well."); };
      rec.onend = () => { stop(); say.focus({ preventScroll: true }); };
      mic.classList.add("on"); mic.setAttribute("aria-pressed", "true");
      try { rec.start(); } catch { stop(); }
    });
  }

  const fitDock = () => document.documentElement.style.setProperty("--dock", dock.offsetHeight + "px");
  if (window.visualViewport) {          // keep the composer above the on-screen keyboard (iOS does not resize the page)
    const fit = () => {
      const vv = window.visualViewport, gap = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
      dock.style.setProperty("transform", gap ? `translateY(${-gap}px)` : "none");
    };
    visualViewport.addEventListener("resize", fit); visualViewport.addEventListener("scroll", fit); fit();
  }
  new ResizeObserver(fitDock).observe(dock);
  say.addEventListener("input", () => { say.style.height = "auto"; say.style.height = Math.min(say.scrollHeight, 120) + "px"; });
  say.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); composer.requestSubmit(); } });
  composer.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = say.value.trim(); if (!text || busy) return;
    say.value = ""; say.style.height = "auto";
    me(text); send({ text });
  });

  // ---------- drawing what the agent sent ----------
  const toBottom = () => requestAnimationFrame(() => scrollTo({ top: document.body.scrollHeight, behavior: reduced ? "auto" : "smooth" }));
  function draw(m) {
    const el = document.createElement("div");
    if (m.kind === "card") { el.className = "msg card-msg"; el.innerHTML = (CARDS[m.card] || (() => ""))(m.data || {}); }
    else {
      el.className = "msg " + (m.kind === "me" ? "me" : "bot") + (m.tone ? " " + m.tone : "");
      el.innerHTML = (m.label ? `<span class="lbl">${esc(m.label)}</span>` : "") + `<p>${esc(m.text)}</p>` +
        (m.cites?.length ? `<details class="src"><summary>Based on ${m.cites.length} checked source${m.cites.length > 1 ? "s" : ""}</summary>${esc(m.cites.join(", "))}</details>` : "");
    }
    log.appendChild(el); if (m.kind === "card") WIRE[m.card]?.(el, m); toBottom(); return el;
  }
  function push(m) { S.log.push(m); save(); return draw(m); }
  const me = (text) => push({ kind: "me", text });
  const local = (text, tone = "quiet") => push({ kind: "say", text, tone });
  async function typing(ms) {
    const dots = document.createElement("div");
    dots.className = "msg bot typing"; dots.setAttribute("aria-hidden", "true"); dots.innerHTML = "<i></i><i></i><i></i>";
    log.appendChild(dots); toBottom();
    await wait(ms); dots.remove();
  }
  // "Type my own" comes last whenever the person can also type: the buttons are shortcuts, never the only answers.
  const OWN = { label: "Type my own", client: "own", echo: false };
  function chips(list, { wide = false } = {}) {
    if (list.length && !say.disabled && !list.some((c) => c.client === "own")) list = [...list, OWN];
    replies.className = "replies" + (wide || list.length > 4 ? " scroll" : "");
    replies.innerHTML = list.map((c, i) => `<button class="qr${c.primary ? " primary" : ""}${c.client === "own" ? " own" : ""}" type="button" data-i="${i}">${esc(c.label)}</button>`).join("");
    $$(".qr", replies).forEach((b) => (b.onclick = () => { if (!busy) tap(list[Number(b.dataset.i)]); }));
    replies.scrollLeft = 0;                                  // a new set of buttons always starts at its first one
    fitDock();
  }
  function composerFor(input) {
    const kind = input?.kind || "text";
    say.disabled = kind === "none";
    say.setAttribute("inputmode", { age: "numeric", money: "decimal", email: "email" }[kind] || "text");
    say.placeholder = input?.placeholder || "Type here";
  }
  let busy = false;
  async function guard(fn) { busy = true; composer.classList.add("busy"); try { await fn(); } finally { busy = false; composer.classList.remove("busy"); } }

  // ---------- one turn: send, then draw replies with a short typing pause, then buttons ----------
  // Venue-proof: the turn keeps one id until it lands, so a retry after the network drops gets the first reply
  // (the server replays repeats) and is never answered twice. A turn that couldn't go waits in an outbox and is
  // sent as soon as the phone is back online, even after a reload.
  function send(body, key = uuid(), turn = S.last?.turn ?? null) {
    return guard(async () => {
      chips([]);
      try {
        if (!S.sid) { const r = await api("/sessions?event_id=" + encodeURIComponent(BOOT.event_id), { method: "POST" }); S.sid = r.session_id; save(); }
        if (body.action !== "resume") { S.outbox = { body, key, turn }; save(); }
        const out = await api(`/sessions/${S.sid}/turn`, { method: "POST", key, body: { ...body, turn, turn_id: key } });
        S.outbox = null; save();
        await render(out);
      } catch (e) {
        if (e.net && S.outbox) return waitOnline(S.outbox);
        S.outbox = null; save();
        await oops(e, () => send(body));
      }
    });
  }
  function waitOnline(o) {
    local("No connection just now. I'll send that as soon as you're back online.", "warn");
    one("Send it now", () => send(o.body, o.key, o.turn), true);
    addEventListener("online", () => { if (!busy && S.outbox?.key === o.key) send(o.body, o.key, o.turn); }, { once: true });
  }
  async function render(out) {
    S.last = { turn: out.turn, stage: out.stage, chips: out.chips, input: out.input }; save();
    for (const m of out.messages) {
      if (m.kind === "say") await typing(Math.min(850, 260 + (m.text || "").length * 5));
      push(m);
      if (m.kind === "say") speak(m.text);
    }
    if (out.receipt) push({ kind: "card", card: "receipt", data: out.receipt });
    if (out.messages.some((m) => ["sixty", "booked", "check", "risk", "portfolio"].includes(m.card))) buzz();
    await progress(out.progress);
    show();
  }

  // ---------- progress: the ring, a stamp for each badge, and confetti for the good moments ----------
  const ring = $("#ring");
  function drawRing(p) {
    if (!p || (!p.pct && !p.badges?.length)) return;
    ring.hidden = false;
    $(".fill", ring).style.setProperty("stroke-dasharray", `${p.pct} 100`);
    $("#ring-pct").textContent = p.pct; ring.classList.toggle("full", p.pct >= 100);
    ring.setAttribute("aria-label", `Your progress: ${p.pct}% done, ${p.badges.length} of ${p.all_badges} badges`);
  }
  async function progress(p) {
    if (!p) return;
    S.progress = p; save(); drawRing(p);
    if (p.new?.length) {
      await wait(250);
      p.new.forEach((b, i) => push({ kind: "card", card: "badge", data: { ...b, next: i === p.new.length - 1 ? p.next : null, pct: p.pct } }));
      live.textContent = `Badge earned: ${p.new.map((b) => b.name).join(", ")}. ${p.pct}% done.`;
      if (p.confetti) confetti();
    }
  }
  ring.onclick = () => {
    const p = S.progress; if (!p) return;
    const steps = p.steps.map((x) => `<li class="${x.done >= 1 ? "done" : x.done > 0 ? "part" : ""}"><i aria-hidden="true"></i><span>${esc(x.label)}</span><small>${x.done >= 1 ? "Done" : x.done > 0 ? Math.round(x.done * 100) + "%" : ""}</small></li>`).join("");
    const got = new Set(p.badges.map((b) => b.id));
    const all = [["sixty", "Sixty unlocked"], ["honest", "Honest answers"], ["safety", "Safety net checked"], ["know", "Know yourself"], ["xray", "Portfolio x-ray"], ["full", "Full picture"], ["pro", "Planned with a pro"], ["goal", "Goal mapped"], ["promise", "Promise to future me"]];
    openSheet(`${p.pct}% done`, `<ol class="steps">${steps}</ol>
      <h3 class="sheet-h">Badges, ${p.badges.length} of ${p.all_badges}</h3>
      <div class="stamps">${all.map(([id, name]) => `<div class="stamp mini${got.has(id) ? "" : " locked"}"><div class="in"><b>${esc(name)}</b><span class="sr">${got.has(id) ? "earned" : "not yet"}</span></div></div>`).join("")}</div>
      ${p.next ? `<p class="soft small">Next: ${esc(p.next.label)}${p.next.minutes ? `, about ${p.next.minutes} min` : ""}. Booking a call with ${esc(first)} isn't part of the 100%.</p>` : ""}`);
  };
  function confetti() {
    if (reduced) return;
    const c = document.createElement("canvas"); c.className = "confetti"; c.setAttribute("aria-hidden", "true");
    document.body.appendChild(c);
    const dpr = Math.min(2, devicePixelRatio || 1), W = innerWidth, H = innerHeight;
    c.width = W * dpr; c.height = H * dpr;
    const g = c.getContext("2d"); g.scale(dpr, dpr);
    const css = getComputedStyle(document.documentElement);
    const colours = ["--marigold", "--ink", "--leaf", "--marigold-wash"].map((v) => css.getPropertyValue(v).trim());
    const bits = Array.from({ length: 110 }, () => ({
      x: W / 2 + (Math.random() - 0.5) * 80, y: H * 0.32, vx: (Math.random() - 0.5) * 9, vy: -Math.random() * 9 - 3,
      w: 6 + Math.random() * 6, h: 3 + Math.random() * 4, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.3, c: pick(colours),
    }));
    const t0 = performance.now();
    (function frame(t) {
      const age = t - t0; g.clearRect(0, 0, W, H);
      bits.forEach((b) => { b.vy += 0.25; b.vx *= 0.99; b.x += b.vx; b.y += b.vy; b.r += b.vr;
        g.save(); g.globalAlpha = Math.max(0, 1 - age / 1800); g.translate(b.x, b.y); g.rotate(b.r); g.fillStyle = b.c; g.fillRect(-b.w / 2, -b.h / 2, b.w, b.h); g.restore(); });
      if (age < 1800) requestAnimationFrame(frame); else c.remove();
    })(t0);
  }

  // ---------- the optional CAS statement: sent straight to the server, never kept on this phone ----------
  async function sendStatement(form) {
    return guard(async () => {
      chips([]);
      const data = new FormData(form); data.append("turn", String(S.last?.turn ?? ""));
      form.querySelectorAll("input, button").forEach((x) => (x.disabled = true));
      try {
        const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 45000);
        const r = await fetch(`/sessions/${S.sid}/statement`, { method: "POST", body: data, signal: ctl.signal, headers: { Accept: "application/json" } });
        clearTimeout(timer);
        const body = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
        form.reset();
        if (!r.ok) throw Object.assign(new Error(r.status === 413 ? "That file is too large for a statement. Please upload the PDF as it came by email." : problem(body, r.status)), { status: r.status });
        form.outerHTML = `<p class="soft small">Sent. The file and password aren't kept, on this phone or on our side.</p>`;
        await render(body);
      } catch (e) {
        form.reset(); form.querySelectorAll("input, button").forEach((x) => (x.disabled = false));
        form.querySelector("button[type=submit]").disabled = true;
        local(e.name === "AbortError" ? "That took too long. Please try again, or tap what you own instead." : e.message, "warn"); show();
      }
    });
  }
  // ---------- what-if levers: the server recomputes with the calculators; nothing is saved ----------
  function whatIf() {
    const lever = (name, label, min, max, step, value) => `<label class="lever"><span>${label} <output data-out="${name}"></output></span><input type="range" name="${name}" min="${min}" max="${max}" step="${step}" value="${value}"></label>`;
    const seg = (name, legend, opts) => `<fieldset class="seg"><legend>${legend}</legend>${opts.map(([v, t], i) => `<button type="button" class="chip" data-seg="${name}" data-v="${v}" aria-pressed="${i === 0}">${t}</button>`).join("")}</fieldset>`;
    openSheet("What if…", '<p class="soft">Loading…</p>');
    api(`/sessions/${S.sid}/whatif`, { method: "POST", body: {} }).then((base) => {
      const v = { extra: 0, step_up: 0, stop_age: base.base_stop, delay: 0 };
      fillSheet("What if…", `<div class="wi">
        ${lever("extra", "Save more a month", 0, base.extra_max, 1000, 0)}
        ${seg("step_up", "Raise my saving every year", [[0, "No"], [0.05, "5%"], [0.1, "10%"], [0.15, "15%"]])}
        ${lever("stop_age", "Stop working at", Math.min(75, base.age + 1), 75, 1, base.base_stop)}
        ${seg("delay", "Start", [[0, "Now"], [1, "In 1 year"], [3, "In 3 years"], [5, "In 5 years"]])}
        <div class="wi-out" aria-live="polite"></div>
        <button class="btn" type="button" data-act="keep" hidden>Make the yearly rise a promise</button>
        <p class="soft small">Same calculators as your Sixty. Illustrations, not promises.</p></div>`);
      const box = sheet.querySelector(".wi"), out = box.querySelector(".wi-out"), keep = box.querySelector("[data-act=keep]");
      const label = () => { box.querySelector('[data-out=extra]').textContent = v.extra ? "+" + words(v.extra) : "no change"; box.querySelector('[data-out=stop_age]').textContent = v.stop_age; };
      const draw = (r) => {
        out.innerHTML = `<div class="figure"><div class="k">Work becomes optional at</div><div class="v">${esc(r.freedom)}</div></div>
          ${r.sooner_years > 0 ? `<p class="gain">${r.sooner_years} year${r.sooner_years > 1 ? "s" : ""} sooner than now</p>` : ""}
          <div class="figure"><div class="k">At 60, in today's money</div><div class="v sm">${esc(r.sixty)}</div></div>
          <div class="meter"><span>Money needed at ${r.stop_age} that you'd have</span><div class="bar"><i data-css="width:${Math.max(3, r.covered_pct)}%"></i></div><small>${r.covered_pct}%${r.gap ? `, short by ${esc(r.gap)} in today's money` : ""}</small></div>
          ${r.wait ? `<p class="wait">Waiting ${r.wait.wait} years to start this costs about <b>${r.wait.years} year${r.wait.years > 1 ? "s" : ""}</b> of freedom.</p>` : ""}`;
        applyCss(out);
        keep.hidden = !(v.step_up > 0 && v.delay === 0 && S.last?.chips?.some((c) => c.id === "promise_start"));
      };
      let timer = null, seq = 0;
      const run = () => { label(); clearTimeout(timer); timer = setTimeout(async () => { const n = ++seq; try { const r = await api(`/sessions/${S.sid}/whatif`, { method: "POST", body: v }); if (n === seq) draw(r); } catch (e) { out.innerHTML = `<p>${esc(e.message)}</p>`; } }, 180); };
      box.querySelectorAll("input[type=range]").forEach((x) => (x.oninput = () => { v[x.name] = Number(x.value); run(); }));
      box.querySelectorAll("[data-seg]").forEach((b) => (b.onclick = () => { box.querySelectorAll(`[data-seg=${b.dataset.seg}]`).forEach((x) => x.setAttribute("aria-pressed", String(x === b))); v[b.dataset.seg] = Number(b.dataset.v); run(); }));
      keep.onclick = () => { if (busy) return; closeSheet(); me(`Promise future me: ${Math.round(v.step_up * 100)}% a year`); send({ action: "promise", value: String(v.step_up) }); };
      label(); draw(base);
    }).catch((e) => fillSheet("What if…", `<p>${esc(e.message)}</p>`));
  }
  function show() {
    const L = S.last; if (!L) return;
    composerFor(L.input);
    chips(L.chips.map((c) => ({ ...c })));
    if (L.input?.kind && L.input.kind !== "none" && !L.chips.some((c) => c.primary)) say.focus({ preventScroll: true });
  }
  function tap(c) {
    if (c.client === "own") { say.focus(); say.placeholder = S.last?.input?.placeholder || "Type your own answer"; return; }
    if (c.client === "samples") return samplePicker();
    if (c.client === "whatif") return whatIf();
    if (c.echo !== false) me(c.label);
    if (c.client === "share") return shareFamily(c);
    if (c.id === "memory_code") {                         // a code this phone kept: no typing needed
      try { const kept = JSON.parse(store.getItem(MEMKEY) || "null"); if (kept?.code) return send({ action: "memory_code", value: kept.code }); } catch { /* none kept */ }
    }
    send({ action: c.id, value: c.value ?? null });
  }
  function one(label, go, primary = false) {
    replies.className = "replies";
    replies.innerHTML = `<button class="qr${primary ? " primary" : ""}" type="button">${esc(label)}</button>`;
    replies.querySelector(".qr").onclick = () => { if (!busy) go(); };
    fitDock();
  }
  async function oops(err, retry) {
    if (err.status === 404 && /session not found/i.test(err.message)) {     // removed on our side (deleted, or kept past 30 days)
      local("That conversation is no longer on our side, so let's start a fresh one.", "warn");
      return one("Start again", () => restart(), true);
    }
    local(err.message, "warn");
    one("Try again", retry);
  }

  // ---------- share with family: the share sheet must open inside the tap itself ----------
  function shareFamily(c) {
    const text = `${c.value} Try yours: ${location.origin}/e/${encodeURIComponent(BOOT.event_id)}`;
    const opened = navigator.share ? navigator.share({ text }).then(() => true, () => false) : Promise.resolve(false);
    send({ action: "share" }).then(async () => {
      if (await opened) return;
      chips([{ label: "Send on WhatsApp", primary: true }, { label: "Copy the message" }, ...S.last.chips]);
      const [wa, cp] = $$(".qr", replies);
      wa.onclick = () => { window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener"); show(); };
      cp.onclick = async () => { try { await navigator.clipboard.writeText(text); local("Copied."); } catch { local("Press and hold the message above to copy it."); } show(); };
    });
  }

  // ---------- booking ----------
  const tz = { timeZone: "Asia/Kolkata" };
  const fmt = (d, o) => new Intl.DateTimeFormat("en-IN", { ...o, ...tz }).format(d);
  const fmtTime = (d) => fmt(d, { hour: "numeric", minute: "2-digit", hour12: true }).toUpperCase();
  const fmtSlot = (iso) => { const d = new Date(iso); return `${fmt(d, { weekday: "short", day: "numeric", month: "short" })}, ${fmtTime(d)}`; };
  // ---------- cards ----------
  const amt = (n) => `<span class="amt">${words(n).replace(/ (lakh|crore)$/, " <small>$1</small>")}</span>`;
  function strip(sx, stepUp) {
    const age = Number(sx.age) || 30, span = 90 - age, pos = (x) => ((x - age) / span) * 100;
    const e = stepUp ? sx.freedom_step_up_earliest : sx.freedom_earliest, l = stepUp ? sx.freedom_step_up_latest : sx.freedom_latest;
    let band, cap;
    if (e == null) { band = `<div class="band faint" data-css="left:${pos(76)}%;width:${100 - pos(76)}%"></div>`; cap = `<span class="cap" data-css="left:${pos(76)}%">75+</span>`; }
    else {
      const left = pos(e), right = l != null ? pos(l + 1) : pos(76);
      band = `<div class="band${l == null ? " open" : ""}" data-css="left:${left}%;width:${Math.max(right - left, 1.2)}%"></div>`;
      cap = `<span class="cap" data-css="left:${left}%">${e === l ? e : e + "–" + (l == null ? "75+" : l)}</span>`;
    }
    const goal = Number(sx.stop_age);
    const goalAt = goal > age && goal < 90 && goal !== 60 ? `<div class="flag goal" data-css="left:${pos(goal)}%"></div>` : "";
    const goalLabel = goalAt && pos(goal) > 20 && pos(goal) < 86 ? `<span class="goal-l" data-css="left:${pos(goal)}%">goal ${goal}</span>` : "";
    const show60 = age < 56 && !(goalLabel && Math.abs(goal - 60) < 6);
    const sentence = e == null ? `From age ${age} to 90: work becomes optional only after 75 at today's saving.` : `From age ${age} to 90: work could become optional between ${e} and ${l == null ? "after 75" : l}.`;
    return `<div class="strip draw" data-css="--tick:calc(100% / ${span})" role="img" aria-label="${esc(sentence)}">${cap}<div class="track">${band}${age < 60 ? `<div class="flag sixty" data-css="left:${pos(60)}%"></div>` : ""}${goalAt}<div class="flag now" data-css="left:0"></div></div>
      <div class="labels" aria-hidden="true"><span class="l" data-css="left:0">${age} now</span>${show60 ? `<span data-css="left:${pos(60)}%">60</span>` : ""}${goalLabel}<span class="r" data-css="left:100%">90</span></div></div>`;
  }
  const CARDS = {
    memory_code: (d) => `<div class="card"><h2>Your return code</h2><p class="code" translate="no">${esc(d.code)}</p>
      <p class="soft small">Works until ${esc(d.until)}. Only your answers and the details named in the offer are kept, never your name, email or phone. Tap What I keep to see them.</p>
      <div class="actions"><button class="btn" type="button" data-mem="copy">Copy code</button>
      <button class="btn quiet" type="button" data-mem="phone">Not on this phone</button>
      <button class="btn quiet" type="button" data-mem="link">Send me a return link</button></div></div>`,
    memory_forgotten: () => "",
    memory_panel: (d) => `<div class="card"><h2>What I keep</h2><p class="soft small">Read now from Omega Memory. Say forget, and what, any time.</p>
      <dl class="rows">${d.rows.map(([k, v, since, was]) => `<div class="row"><dt>${esc(k)}</dt><dd>${esc(v)}${since ? ` <span class="soft small">since ${esc(since)}</span>` : ""}${was ? ` <span class="soft small">(was ${esc(was)})</span>` : ""}</dd></div>`).join("")}</dl>
      ${d.events.length ? `<h3>What happened</h3><ul class="checks">${d.events.map(([when, op, keys, ok]) => `<li>${esc(when)}: ${esc(op)}${keys ? ` ${esc(keys)}` : ""}${ok ? `, ${esc(ok)}` : ""}</li>`).join("")}</ul>
      <p class="soft small">${d.chain_ok ? `This history is hash-chained, and all ${esc(String(d.checked))} entries check out.` : "This history couldn't be checked just now."} It holds names of answers, never their values.</p>` : ""}
      <div class="actions"><button class="btn quiet" type="button" data-mem="download">Download what you keep</button></div></div>`,
    readback: (d) => `<div class="card"><h2>${d.remembered ? "Here's what I remember" : "Here's what I heard"}</h2>${d.remembered ? `<p class="soft small">From your last visit, kept in Omega Memory</p>` : ""}<dl class="rows">${d.rows.map(([k, v]) => `<div class="row"><dt>${esc(k)}</dt><dd>${esc(v)}${d.was?.[k] ? ` <span class="soft small">(was ${esc(d.was[k])})</span>` : ""}</dd></div>`).join("")}</dl></div>`,
    sixty: (d) => {
      const sx = d.sx, st = !!d.stepUp, r = st ? sx.sixty_b : sx.sixty_a;
      const e = st ? sx.freedom_step_up_earliest : sx.freedom_earliest, l = st ? sx.freedom_step_up_latest : sx.freedom_latest;
      const freedom = e == null ? "75+" : e === l ? String(e) : `${e} to ${l == null ? "75+" : l}`;
      return `<div class="card sixty"><h2>${d.name ? esc(d.name) + "'s Sixty" : "Your Sixty"}</h2>${strip(sx, st)}
        <div class="figure"><div class="k">Work becomes optional at</div><div class="v">${esc(freedom)}</div></div>
        <div class="figure"><div class="k">At 60 you'd have, in today's money</div><div class="v sm">${amt(r.low)} <small>to</small> ${amt(r.high)}</div></div>
        <div class="switch"><span id="su-${d.id || 0}"><b>Raise my saving 10% a year</b><br><span class="soft small">As your pay grows</span></span>
          <button class="toggle" type="button" role="switch" aria-checked="${st}" aria-labelledby="su-${d.id || 0}" data-act="stepup"></button></div>
        <div class="card-links">${d.name ? "" : `<button class="link small" type="button" data-act="whatif">Try what-ifs</button>`}<button class="link small" type="button" data-act="how">How is this worked out?</button></div>
        <p class="caveat">${esc(sx.caveat)}</p></div>`;
    },
    check: (d) => {
      const groups = [["keep", BOOT.lists.keep], ["review", BOOT.lists.review], ["ask", BOOT.lists.ask]];
      return `<div class="card"><h2>${esc(BOOT.check_name)}</h2>${groups.map(([k, t]) => { const items = d.items.filter((i) => i.list === k); return items.length ? `<div class="list ${k}"><h3><i aria-hidden="true"></i>${esc(t)}</h3><ul>${items.map((i) => `<li>${esc(i.text)}</li>`).join("")}</ul></div>` : ""; }).join("")}</div>`;
    },
    slots: (d) => {
      const days = [];
      d.slots.forEach((s) => { const k = fmt(new Date(s), { year: "numeric", month: "2-digit", day: "2-digit" }); let g = days.find((x) => x.k === k); if (!g) days.push((g = { k, s: [] })); g.s.push(s); });
      return `<div class="card"><h2>Free times with ${esc(first)}</h2>
        <div class="days" role="group" aria-label="Day">${days.map((g, i) => { const dt = new Date(g.s[0]); return `<button class="day" type="button" data-day="${i}" aria-pressed="${i === 0}"><small>${fmt(dt, { weekday: "short" })}</small><b>${fmt(dt, { day: "numeric" })}</b><small>${fmt(dt, { month: "short" })}</small></button>`; }).join("")}</div>
        ${days.map((g, i) => `<div class="times" data-times="${i}"${i ? " hidden" : ""} role="group" aria-label="Time, India time">${g.s.map((s) => `<button class="chip" type="button" data-slot="${esc(s)}">${fmtTime(new Date(s))}</button>`).join("")}</div>`).join("")}
        <p class="soft small">India time, ${d.minutes} minutes each.</p></div>`;
    },
    contact: (d) => `<div class="card"><h2>${d.mode === "book" ? "One last thing" : "Where should I send them?"}</h2>
      <form class="contact" data-act="form" novalidate>
        ${d.mode === "book" ? `<label class="field"><span>Your name</span><input name="name" autocomplete="name" maxlength="80" required></label>` : ""}
        <label class="field"><span>Your email</span><input name="email" type="email" inputmode="email" autocomplete="email" maxlength="254" required></label>
        <label class="consent"><input type="checkbox" name="consent"><span>${esc(BOOT.consent)}</span></label>
        ${d.mode === "book" ? "" : `<label class="consent"><input type="checkbox" name="followup"><span>One follow-up email from ${esc(first)} later is fine. Optional.</span></label>`}
        <label class="field"><span>Mobile for WhatsApp (optional)</span><input name="phone" type="tel" inputmode="numeric" autocomplete="tel-national" maxlength="14" placeholder="98765 43210"></label>
        <label class="consent"><input type="checkbox" name="whatsapp"><span>${esc(first)} may WhatsApp me about this. Optional.</span></label>
        <button class="btn" type="submit" disabled>${d.mode === "book" ? `Book ${esc(fmtSlot(d.slot))}` : "Email me my numbers"}</button>
        <p class="soft small">Your name, email and mobile go only to ${esc(first)}, never into this chat.</p>
      </form></div>`,
    badge: (d) => `<div class="stamp" role="status"><div class="in"><span class="pct">${d.pct}%</span><b>${esc(d.name)}</b><p>${esc(d.means)}</p>${d.next ? `<p class="next">Next: ${esc(d.next.label)}${d.next.minutes ? `, about ${d.next.minutes} min` : ""}</p>` : ""}</div></div>`,
    risk: (d) => `<div class="card risk"><h2>${esc(d.name)}</h2><p class="soft">${esc(d.means)}</p>
      <div class="meter"><span>What your plan can absorb</span><div class="bar"><i data-css="width:${Math.max(3, d.capacity)}%"></i></div></div>
      <div class="meter"><span>What you're comfortable with</span><div class="bar"><i data-css="width:${Math.max(3, d.willingness)}%"></i></div></div>
      <p class="soft small">The lower of the two sets your profile${d.set_by === "both" ? "; here they agree" : ""}.</p></div>`,
    portfolio: (d) => {
      const names = { equity: "Equity", debt: "Debt and deposits", gold: "Gold", other: "Other", mixed: "Mix not known" };
      const order = Object.entries(d.share || {}).sort((a, b) => b[1] - a[1]);
      return `<div class="card portfolio"><h2>What you own</h2>${d.total ? `<p class="total">${amt(d.total)}</p>` : ""}
        ${order.length ? `<div class="mix" role="img" aria-label="${esc(order.map(([k, v]) => `${names[k]} ${Math.round(v * 100)}%`).join(", "))}">${order.map(([k, v]) => `<i class="a-${k}" data-css="flex:${v}"></i>`).join("")}</div>
        <ul class="legend">${order.map(([k, v]) => `<li><i class="a-${k}" aria-hidden="true"></i>${esc(names[k])} <b>${Math.round(v * 100)}%</b></li>`).join("")}</ul>` : ""}
        <dl class="rows">${d.rows.map(([k, v]) => `<div class="row"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
        ${d.more ? `<p class="soft small">And ${d.more} more.</p>` : ""}${d.as_of ? `<p class="soft small">From your statement dated ${esc(d.as_of)}.</p>` : ""}</div>`;
    },
    holdings_pick: (d) => `<div class="card"><h2>What do you have?</h2><div class="picks" role="group" aria-label="What you own">${d.kinds.map((k) => `<button class="chip" type="button" aria-pressed="false" data-kind="${esc(k.id)}">${esc(k.label)}</button>`).join("")}</div>
      <button class="btn" type="button" data-act="done" disabled>Done</button></div>`,
    statement: (d) => `<div class="card"><h2>Your CAS statement</h2>
      <form class="contact" data-act="cas" novalidate>
        <label class="field"><span>The PDF, up to ${d.max_mb} MB</span><input name="file" type="file" accept="application/pdf,.pdf" required></label>
        <label class="field"><span>Its password</span><input name="password" type="password" autocomplete="off" maxlength="64" spellcheck="false"></label>
        <label class="consent"><input type="checkbox" name="ok"><span>Read it once to show me what I own. Keep only fund names, categories and values; delete the file and password straight away.</span></label>
        <button class="btn" type="submit" disabled>Read my statement</button>
        <p class="soft small">CAMS and KFintech: the password you chose when asking for it. NSDL and CDSL: your PAN in capitals, then your birth date as DDMMYYYY.</p>
      </form></div>`,
    receipt: () => `<button class="link small receipt" type="button">How I got this</button>`,
    goal: (d) => `<div class="card goal"><h2>${esc(d.label)}</h2>
      <div class="pair"><div><span class="k">Today</span><b>${esc(d.today)}</b></div><i aria-hidden="true"></i><div><span class="k">In ${d.years} years</span><b>${esc(d.then)}</b></div></div>
      <div class="figure"><div class="k">Saving a month to get there</div><div class="v sm">${esc(d.low)} <small>to</small> ${esc(d.high)}</div></div>
      <p class="soft small">${d.safe ? "Close goals assume fixed income only. " : ""}The lower figure is if returns go well. Illustration, not a promise.</p></div>`,
    promise: (d) => `<div class="card promise"><h2>My promise to future me</h2>
      <p class="vow">From <b>${esc(d.month)}</b>, I raise my monthly saving <b>${d.pct}%</b> at every pay rise.</p>
      <dl class="rows"><div class="row"><dt>Work optional, before</dt><dd>${esc(d.before)}</dd></div><div class="row"><dt>With the promise</dt><dd class="up">${esc(d.after)}</dd></div>
      <div class="row"><dt>At 60, in today's money</dt><dd>${esc(d.low)} to ${esc(d.high)}</dd></div></dl>
      <a class="btn line" href="/sessions/${encodeURIComponent(S.sid || "")}/promise.ics" download="promise-to-future-me.ics">Add yearly reminder</a>
      <button class="link small" type="button" data-act="drop">Drop my promise</button></div>`,
    letter: (d) => `<div class="card letter"><div class="paper">${d.text.split(/\n\n/).map((para) => `<p>${para.split("\n").map(esc).join("<br>")}</p>`).join("")}</div>
      <div class="card-links"><a class="link small" href="/sessions/${encodeURIComponent(S.sid || "")}/summary" target="_blank" rel="noopener">My take-home page</a><button class="link small" type="button" data-act="share">Share my letter</button><button class="link small" type="button" data-act="checked">How this was checked</button></div></div>`,
    booked: (d) => `<div class="card booked"><h2>You're booked</h2><p class="when">${esc(fmtSlot(d.slot))}</p>
      <p>${esc({ call: "Phone call", video: "Video call", in_person: "In person" }[d.mode] || "Call")} with ${esc(host)}, ${esc(BOOT.host_label)}.</p>
      <a class="btn line" href="/sessions/${encodeURIComponent(S.sid || "")}/booking.ics" download="hello60-call.ics">Add to calendar</a></div>`,
  };
  const WIRE = {
    memory_code: (el, m) => {
      const code = m.data?.code || "";
      if (!/^[A-Z]{5}(-[A-Z]{5}){3}$/.test(code)) { el.querySelector(".actions")?.remove(); return; }   // an old copy
      const link = `${location.origin}/e/${encodeURIComponent(BOOT.event_id)}#memory=${code}`;
      el.querySelector('[data-mem="copy"]').onclick = async () => { try { await navigator.clipboard.writeText(code); local("Copied."); } catch { local("Press and hold the code to copy it."); } };
      // This phone already knows them through a sealed cookie the page can't read; this makes it forget.
      el.querySelector('[data-mem="phone"]').onclick = (e) => { e.target.disabled = true; try { store.removeItem(MEMKEY); } catch { /* private mode */ } send({ action: "device_forget" }); };
      el.querySelector('[data-mem="link"]').onclick = async () => {
        const text = `My Hello60 return link (keep it private): ${link}`;
        try { if (navigator.share) { await navigator.share({ text }); return; } } catch { return; }
        try { await navigator.clipboard.writeText(link); local("Link copied. Paste it to yourself somewhere private."); } catch { local("Press and hold the code to copy it."); }
      };
    },
    memory_panel: (el) => {
      el.querySelector('[data-mem="download"]').onclick = async (e) => {
        e.target.disabled = true;
        try {
          const r = await fetch(`/sessions/${encodeURIComponent(S.sid || "")}/memory/export`);
          if (!r.ok) throw new Error(String(r.status));
          const url = URL.createObjectURL(await r.blob());
          const a = Object.assign(document.createElement("a"), { href: url, download: "hello60-memory.json" });
          document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
          local("Downloaded. It's an Omega Memory bundle anyone can check, holding only what you asked me to keep.");
        } catch { local("I couldn't download it just now. Please try again in a minute."); }
        e.target.disabled = false;
      };
    },
    memory_forgotten: (el) => { try { store.removeItem(MEMKEY); } catch { /* private mode */ } el.remove(); },
    receipt: (el, m) => {
      const d = m.data, li = (xs) => `<ul class="checks">${xs.join("")}</ul>`;
      const jobs = { read_reply: "read your reply", route_message: "understand your message", classify_question: "sort your question", answer_wording: "reword a checked answer", letter_wording: "polish your letter" };
      const outcome = { ok: "used, after our checks", no_call: "not used", breaker_open: "skipped", budget_spent: "skipped", all_failed: "unavailable, so I didn't use it" };
      const names = { detect_hallucination: "Nothing made up (Future AGI)", is_harmful_advice: "No harmful advice (Future AGI)" };
      el.querySelector("button").onclick = () => openSheet("How I got this", `
        <h3 class="sheet-h">Tools I ran</h3>${li(d.tools.map((t) => `<li><b>${esc(t.does || t.name)}</b> <span class="soft small">${t.ms} ms</span></li>`))}
        ${d.formulas.length ? `<h3 class="sheet-h">Formulas</h3>${li(d.formulas.map((f) => `<li>${esc(f.text)}</li>`))}` : ""}
        ${d.rules.length ? `<h3 class="sheet-h">Sources</h3>${li(d.rules.map((r) => `<li>${esc(r.source)} <span class="soft small">checked ${esc(r.checked_on)}${r.status === "draft" ? ", draft until a licensed check" : ""}</span></li>`))}` : ""}
        <h3 class="sheet-h">Who wrote the words</h3><p>${d.words.agent + d.words.tools} line${d.words.agent + d.words.tools === 1 ? "" : "s"} from fixed wording and tools${d.words.model_checked ? `, ${d.words.model_checked} reworded by an AI model and checked to add no new numbers` : ""}. Every number came from a tool, never from the model.</p>
        ${d.model.length ? li(d.model.map((x) => `<li>AI model, to ${esc(jobs[x.job] || x.job)}: ${esc(outcome[x.outcome] || x.outcome)}</li>`)) : ""}
        ${d.checks.length ? `<h3 class="sheet-h">Future AGI checks</h3>${li(d.checks.map((c) => `<li>${esc(names[c.eval] || c.eval)}: <b>${c.passed === true ? "passed" : c.passed === false ? "failed" : "no answer"}</b></li>`))}` : ""}
        <p class="soft small">Every reply passed the policy check (${d.policy.checked} checked${d.policy.blocked ? `, ${d.policy.blocked} fixed` : ""}).</p>`);
    },
    promise: (el) => {
      el.querySelector("[data-act=drop]").onclick = () => { if (busy) return; me("Drop my promise"); send({ action: "promise_off" }); };
    },
    letter: (el, m) => {
      const d = m.data;
      el.querySelector("[data-act=share]").onclick = () => {
        const text = d.text + "\n\nMade with Hello60.";
        if (navigator.share) navigator.share({ text }).catch(() => {});
        else navigator.clipboard?.writeText(text).then(() => local("Copied. Paste it wherever you like."), () => {});
      };
      el.querySelector("[data-act=checked]").onclick = () => {
        const names = { detect_hallucination: "Nothing made up (Future AGI)", is_harmful_advice: "No harmful advice (Future AGI)" };
        const rows = (d.checks || []).map((c) => `<li>${esc(names[c.eval] || c.eval)}: <b>${c.passed === true ? "passed" : c.passed === false ? "failed" : "no answer"}</b></li>`).join("");
        openSheet("How this letter was checked", `<p>Every number in it comes from the same calculators as your Sixty. It makes no promise and names no product.</p>
          <p>${d.origin === "model" ? "An AI model polished the wording. It was kept because it added no new numbers and passed these checks:" : `You're reading the checked version${d.why ? `, because of ${esc(d.why)}` : ""}.`}</p>${rows ? `<ul class="checks">${rows}</ul>` : ""}`);
      };
    },
    holdings_pick: (el) => {
      const done = el.querySelector("[data-act=done]");
      const live = () => S.last?.stage === "hold_pick" && el === log.lastElementChild;
      if (!live()) { $$("button", el).forEach((b) => (b.disabled = true)); return; }
      $$("[data-kind]", el).forEach((b) => (b.onclick = () => { b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true")); done.disabled = !$$("[aria-pressed=true]", el).length; }));
      done.onclick = () => {
        if (busy) return;
        const on = $$("[data-kind][aria-pressed=true]", el);
        $$("button", el).forEach((b) => (b.disabled = true));
        me(on.map((b) => b.textContent).join(", "));
        send({ action: "hold_pick", value: on.map((b) => b.dataset.kind).join(",") });
      };
    },
    statement: (el) => {
      const form = el.querySelector("[data-act=cas]");
      const live = () => S.last?.stage === "cas" && el === log.lastElementChild;
      if (!live()) { form.outerHTML = `<p class="soft small">This statement card has closed.</p>`; return; }
      const go = form.querySelector("button[type=submit]"), ok = form.querySelector("[name=ok]"), file = form.querySelector("[name=file]");
      form.oninput = form.onchange = () => (go.disabled = !(ok.checked && file.files.length));
      form.onsubmit = (e) => { e.preventDefault(); if (!busy && !go.disabled) sendStatement(form); };
    },
    sixty: (el, m) => {
      const d = m.data;
      el.querySelector("[data-act=stepup]").onclick = () => {
        d.stepUp = !d.stepUp; save();
        const tmp = document.createElement("div"); tmp.innerHTML = CARDS.sixty(d); applyCss(tmp);
        const ob = el.querySelector(".band"), nb = tmp.querySelector(".band");
        ob.className = nb.className; ob.style.left = nb.style.left; ob.style.width = nb.style.width;
        const oc = el.querySelector(".cap"), nc = tmp.querySelector(".cap"); oc.style.left = nc.style.left; oc.textContent = nc.textContent;
        el.querySelector(".strip").setAttribute("aria-label", tmp.querySelector(".strip").getAttribute("aria-label"));
        el.querySelectorAll(".figure .v").forEach((v, i) => (v.innerHTML = tmp.querySelectorAll(".figure .v")[i].innerHTML));
        el.querySelector("[data-act=stepup]").setAttribute("aria-checked", String(d.stepUp));
        live.textContent = tmp.querySelector(".strip").getAttribute("aria-label");
      };
      el.querySelector("[data-act=whatif]")?.addEventListener("click", whatIf);
      el.querySelector("[data-act=how]").onclick = async () => {
        openSheet("How this is worked out", '<p class="soft">Loading…</p>');
        try {
          const parts = await Promise.all([d.sx.sixty_a.calc_id, "FREEDOM", d.stepUp ? d.sx.sixty_b.calc_id : null].filter(Boolean).map((id) => api("/explain/" + id)));
          fillSheet("How this is worked out", parts.map((p) => `<p>${esc(p.text)}</p>`).join("") + `<p class="soft small">${esc(d.sx.caveat)}</p>`);
        } catch (e) { fillSheet("How this is worked out", `<p>${esc(e.message)}</p>`); }
      };
    },
    slots: (el) => {
      $$("[data-day]", el).forEach((b) => (b.onclick = () => {
        $$("[data-day]", el).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        $$("[data-times]", el).forEach((t) => (t.hidden = t.dataset.times !== b.dataset.day));
      }));
      $$("[data-slot]", el).forEach((b) => (b.onclick = () => {
        if (busy || S.last?.stage !== "book_slot") return;
        $$("[data-slot]", el).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        me(fmtSlot(b.dataset.slot)); send({ action: "slot", value: b.dataset.slot });
      }));
    },
    contact: (el) => {
      const form = el.querySelector("[data-act=form]");
      const live = () => ["book_contact", "email_contact"].includes(S.last?.stage) && el === log.lastElementChild;
      if (!live()) { form.querySelectorAll("input, button").forEach((x) => (x.disabled = true)); return; }
      const go = form.querySelector("button"), box = form.querySelector("[name=consent]");
      form.oninput = () => (go.disabled = !box.checked);
      form.onsubmit = (e) => {
        e.preventDefault(); if (busy || !box.checked) return;
        const data = new FormData(form);
        const contact = { name: data.get("name") || null, email: String(data.get("email") || "").trim(), consent: box.checked, followup: data.get("followup") === "on",
          phone: String(data.get("phone") || "").trim() || null, whatsapp: data.get("whatsapp") === "on" };
        form.querySelectorAll("input, button").forEach((x) => (x.disabled = true));
        send({ action: "contact", contact }).then(() => {
          if (S.last?.stage === "book_contact" || S.last?.stage === "email_contact") return form.querySelectorAll("input, button").forEach((x) => (x.disabled = false));
          form.outerHTML = `<p class="soft">Sent to ${esc(first)}. Your details aren't kept in this chat.</p>`;   // nothing typed stays on screen
        });
      };
    },
  };

  // ---------- menu: about, sample people, start over, delete ----------
  $("#menu").onclick = () => openSheet("Hello60", `
    <button class="go" type="button" data-m="about"><b>About this tool</b><span>Who runs it and what it can and can't do</span></button>
    <button class="go" type="button" data-m="sample"><b>Try a sample person</b><span>Made-up people with made-up numbers</span></button>
    ${S.last?.chips?.some((c) => c.id === "letter") ? `<a class="go" href="/sessions/${encodeURIComponent(S.sid)}/summary" target="_blank" rel="noopener"><b>My take-home page</b><span>Your numbers, choices and questions on one page to keep or print</span></a>
    <a class="go" href="/sessions/${encodeURIComponent(S.sid)}/export" download="my-hello60-data.json"><b>Download my data</b><span>Everything Hello60 holds about you</span></a>` : ""}
    <button class="go" type="button" data-m="aloud" aria-pressed="${!!S.prefs?.aloud}"><b>Read replies aloud: ${S.prefs?.aloud ? "on" : "off"}</b><span>Uses your phone's own voice; nothing leaves the phone</span></button>
    <button class="go" type="button" data-m="big" aria-pressed="${!!S.prefs?.big}"><b>Larger text: ${S.prefs?.big ? "on" : "off"}</b><span>Easier to read</span></button>
    <button class="go" type="button" data-m="restart"><b>Start over</b><span>Clear this chat on this phone</span></button>
    ${S.sid ? `<button class="go" type="button" data-m="delete"><b>Delete my answers</b><span>Removes them from ${esc(first)}'s list too</span></button>` : ""}`, (panel) => {
    $$("[data-m]", panel).forEach((b) => (b.onclick = () => ({ about, sample: samplePicker, restart: () => { closeSheet(); restart(); }, delete: confirmDelete, aloud: () => pref("aloud"), big: () => pref("big") })[b.dataset.m]()));
  });
  // ---------- read aloud and larger text: browser voices only, so nothing typed or shown leaves the phone ----------
  function pref(k) {
    S.prefs = { ...(S.prefs || {}), [k]: !S.prefs?.[k] }; save(); applyPrefs(); closeSheet();
    if (k === "aloud") { if (S.prefs.aloud) speak("I'll read my replies aloud."); else window.speechSynthesis?.cancel(); }
  }
  function applyPrefs() { document.documentElement.classList.toggle("big-text", !!S.prefs?.big); }
  function speak(text) {
    if (!S.prefs?.aloud || !("speechSynthesis" in window) || !text) return;
    const u = new SpeechSynthesisUtterance(text.replace(/₹/g, "rupees "));
    const voices = speechSynthesis.getVoices();
    u.lang = "en-IN"; u.voice = voices.find((v) => v.lang === "en-IN") || voices.find((v) => v.lang?.startsWith("en")) || null;
    u.rate = 0.98; speechSynthesis.speak(u);
  }
  applyPrefs();
  function about() { fillSheet("About this tool", BOOT.disclaimers.map((d) => `<p>${esc(d)}</p>`).join("") + `<p class="soft small">${esc(BOOT.consent)}</p>`); }
  function samplePicker() {
    if (sheet.hidden) openSheet("Pick a sample person", "");
    fillSheet("Pick a sample person", `<p class="soft">Made-up people with made-up numbers, for trying Hello60.</p>` +
      BOOT.samples.map((p) => `<button class="go" type="button" data-sample="${esc(p.id)}"><b>${esc(p.name)}</b><span>${esc(p.about)}</span></button>`).join(""));
    $$("[data-sample]", sheet).forEach((b) => (b.onclick = () => { closeSheet(); runSample(b.dataset.sample); }));
  }
  async function runSample(id) {
    restart(true);
    try {
      const r = await api("/sessions/demo/" + encodeURIComponent(id), { method: "POST" });
      S.sid = r.session_id; save();
      await send({ action: "sample_start" });
    } catch (e) { await oops(e, () => runSample(id)); }
  }
  function confirmDelete() {
    fillSheet("Delete your answers?", `<p>This removes your answers and anything you asked from ${esc(first)}'s list. It can't be undone.</p><button class="btn" type="button" id="del-yes">Delete my answers</button>`);
    $("#del-yes", sheet).onclick = async () => {
      try { if (S.sid) await api("/sessions/" + S.sid, { method: "DELETE" }); } catch (e) { if (e.status !== 404) return fillSheet("Couldn't delete", `<p>${esc(e.message)}</p>`); }
      closeSheet(); restart(); live.textContent = "Your answers are deleted.";
    };
  }
  function restart(silent = false) { S = fresh(); save(); log.innerHTML = ""; ring.hidden = true; chips([]); composerFor(null); if (!silent) send({ action: "hello" }); }

  // ---------- bottom sheet ----------
  let lastFocus = null;
  function openSheet(title, html, wire) {
    lastFocus = document.activeElement;
    sheet.innerHTML = `<div class="panel"><div class="grab" aria-hidden="true"></div><h2 id="sheet-title">${esc(title)}</h2><div class="sheet-body">${html}</div><button class="btn quiet" type="button" data-close>Close</button></div>`;
    sheet.hidden = false; document.body.style.overflow = "hidden";
    sheet.querySelector("[data-close]").onclick = closeSheet;
    sheet.onclick = (e) => { if (e.target === sheet) closeSheet(); };
    if (wire) wire(sheet.querySelector(".panel"));
    (sheet.querySelector(".sheet-body button") || sheet.querySelector("[data-close]")).focus();
  }
  function fillSheet(title, html) { if (sheet.hidden) return openSheet(title, html); sheet.querySelector("#sheet-title").textContent = title; sheet.querySelector(".sheet-body").innerHTML = html; sheet.querySelector(".sheet-body button")?.focus(); }
  function closeSheet() { sheet.hidden = true; sheet.innerHTML = ""; document.body.style.overflow = ""; lastFocus?.focus?.(); }
  document.addEventListener("keydown", (e) => {
    if (sheet.hidden) return;
    if (e.key === "Escape") closeSheet();
    if (e.key === "Tab") {
      const f = [...sheet.querySelectorAll("button, input, a[href], summary")].filter((x) => !x.disabled);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });

  const offline = document.createElement("p");
  offline.className = "offline"; offline.setAttribute("role", "status"); offline.hidden = navigator.onLine !== false;
  offline.textContent = "You're offline. Your answers are safe on this phone; carry on when you're back.";
  document.body.prepend(offline);
  addEventListener("offline", () => (offline.hidden = false));
  addEventListener("online", () => (offline.hidden = true));

  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js").catch(() => {});

  // ---------- start, or carry on where they left off ----------
  // A return link (#memory=CODE): the code is read here and taken off the address at once, so it never reaches a
  // server log, a referrer or the browser history. It starts a fresh chat that opens with the remembered answers.
  const linked = /^#memory=([A-Za-z]{5}(-[A-Za-z]{5}){3})$/.exec(location.hash)?.[1];
  if (linked) history.replaceState(null, "", location.pathname + location.search);
  if (linked) {
    S = fresh(); save();
    send({ action: "hello" }).then(() => send({ action: "memory_code", value: linked.toUpperCase() }));
  } else if (S.log.length && S.sid) {
    S.log.forEach(draw);
    drawRing(S.progress);
    $$(".strip.draw", log).forEach((x) => x.classList.remove("draw"));
    show();
    if (S.outbox) send(S.outbox.body, S.outbox.key, S.outbox.turn);   // a turn that never landed: send it now
    else send({ action: "resume" });     // the server's buttons for where the conversation is now
  } else {
    S = fresh(); save(); send({ action: "hello" });
  }
})();
