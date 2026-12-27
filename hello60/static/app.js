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
    <header class="head"><span class="mark" aria-hidden="true"><i></i></span><div class="who"><h1>Hello60</h1><span>${esc(first)}'s money talk</span></div>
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
  function chips(list, { wide = false } = {}) {
    replies.className = "replies" + (wide || list.length > 4 ? " scroll" : "");
    replies.innerHTML = list.map((c, i) => `<button class="qr${c.primary ? " primary" : ""}" type="button" data-i="${i}">${esc(c.label)}</button>`).join("");
    $$(".qr", replies).forEach((b) => (b.onclick = () => { if (!busy) tap(list[Number(b.dataset.i)]); }));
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
  function send(body) {
    return guard(async () => {
      chips([]);
      try {
        if (!S.sid) { const r = await api("/sessions?event_id=" + encodeURIComponent(BOOT.event_id), { method: "POST" }); S.sid = r.session_id; save(); }
        const key = uuid();
        const out = await api(`/sessions/${S.sid}/turn`, { method: "POST", key, body: { ...body, turn: S.last?.turn ?? null, turn_id: key } });
        S.last = { turn: out.turn, stage: out.stage, chips: out.chips, input: out.input }; save();
        for (const m of out.messages) {
          if (m.kind === "say") await typing(Math.min(850, 260 + (m.text || "").length * 5));
          push(m);
        }
        if (out.messages.some((m) => m.card === "sixty" || m.card === "booked" || m.card === "check")) buzz();
        show();
      } catch (e) { await oops(e, () => send(body)); }
    });
  }
  function show() {
    const L = S.last; if (!L) return;
    composerFor(L.input);
    chips(L.chips.map((c) => ({ ...c })));
    if (L.input?.kind && L.input.kind !== "none" && !L.chips.some((c) => c.primary)) say.focus({ preventScroll: true });
  }
  function tap(c) {
    if (c.client === "samples") return samplePicker();
    if (c.echo !== false) me(c.label);
    if (c.client === "share") return shareFamily(c);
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
    readback: (d) => `<div class="card"><h2>Here's what I heard</h2><dl class="rows">${d.rows.map(([k, v]) => `<div class="row"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl></div>`,
    sixty: (d) => {
      const sx = d.sx, st = !!d.stepUp, r = st ? sx.sixty_b : sx.sixty_a;
      const e = st ? sx.freedom_step_up_earliest : sx.freedom_earliest, l = st ? sx.freedom_step_up_latest : sx.freedom_latest;
      const freedom = e == null ? "75+" : e === l ? String(e) : `${e} to ${l == null ? "75+" : l}`;
      return `<div class="card sixty"><h2>${d.name ? esc(d.name) + "'s Sixty" : "Your Sixty"}</h2>${strip(sx, st)}
        <div class="figure"><div class="k">Work becomes optional at</div><div class="v">${esc(freedom)}</div></div>
        <div class="figure"><div class="k">At 60 you'd have, in today's money</div><div class="v sm">${amt(r.low)} <small>to</small> ${amt(r.high)}</div></div>
        <div class="switch"><span id="su-${d.id || 0}"><b>Raise my saving 10% a year</b><br><span class="soft small">As your pay grows</span></span>
          <button class="toggle" type="button" role="switch" aria-checked="${st}" aria-labelledby="su-${d.id || 0}" data-act="stepup"></button></div>
        <button class="link small" type="button" data-act="how">How is this worked out?</button>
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
        <button class="btn" type="submit" disabled>${d.mode === "book" ? `Book ${esc(fmtSlot(d.slot))}` : "Email me my numbers"}</button>
        <p class="soft small">Your name and email go only to ${esc(first)}, never into this chat.</p>
      </form></div>`,
    booked: (d) => `<div class="card booked"><h2>You're booked</h2><p class="when">${esc(fmtSlot(d.slot))}</p>
      <p>${esc({ call: "Phone call", video: "Video call", in_person: "In person" }[d.mode] || "Call")} with ${esc(host)}, ${esc(BOOT.host_label)}.</p>
      <a class="btn line" href="/sessions/${encodeURIComponent(S.sid || "")}/booking.ics" download="hello60-call.ics">Add to calendar</a></div>`,
  };
  const WIRE = {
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
        const contact = { name: data.get("name") || null, email: String(data.get("email") || "").trim(), consent: box.checked };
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
    <button class="go" type="button" data-m="restart"><b>Start over</b><span>Clear this chat on this phone</span></button>
    ${S.sid ? `<button class="go" type="button" data-m="delete"><b>Delete my answers</b><span>Removes them from ${esc(first)}'s list too</span></button>` : ""}`, (panel) => {
    $$("[data-m]", panel).forEach((b) => (b.onclick = () => ({ about, sample: samplePicker, restart: () => { closeSheet(); restart(); }, delete: confirmDelete })[b.dataset.m]()));
  });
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
  function restart(silent = false) { S = fresh(); save(); log.innerHTML = ""; chips([]); composerFor(null); if (!silent) send({ action: "hello" }); }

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

  // ---------- start, or carry on where they left off ----------
  if (S.log.length && S.sid) {
    S.log.forEach(draw);
    $$(".strip.draw", log).forEach((x) => x.classList.remove("draw"));
    show();
    send({ action: "resume" });          // the server's buttons for where the conversation is now
  } else {
    S = fresh(); save(); send({ action: "hello" });
  }
})();
