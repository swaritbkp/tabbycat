/* Hello60 phone side: one conversation with the agent. Plain JS, no build step. Plan: docs/SCREENS.md */
(() => {
  "use strict";
  const BOOT = JSON.parse(document.getElementById("boot").textContent);
  const app = document.getElementById("app");
  const live = document.getElementById("live");
  const sheet = document.getElementById("sheet");
  const KEY = "hello60:chat:" + BOOT.event_id;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const host = BOOT.host, first = host.split(" ")[0];

  // The page's security policy blocks inline style attributes, so layout values ride in data-css and are applied here.
  const applyCss = (root) => (root.matches?.("[data-css]") ? [root] : []).concat([...(root.querySelectorAll?.("[data-css]") || [])]).forEach((el) => {
    el.getAttribute("data-css").split(";").forEach((d) => { const i = d.indexOf(":"); if (i > 0) el.style.setProperty(d.slice(0, i).trim(), d.slice(i + 1).trim()); });
    el.removeAttribute("data-css");
  });
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && applyCss(n)))).observe(document.body, { childList: true, subtree: true });

  // ---------- state, kept on the phone so a refresh or bad Wi-Fi loses nothing ----------
  const fresh = () => ({
    sid: null, step: "intro", log: [], a: { age: "", spend: "", spendPeriod: "month", save: "", savePeriod: "month", saved: "", stop: "", equity: null },
    readback: null, sixty: null, pendingQ: [], asked: 0, coach: null, coachDone: false,
    mc: {}, mcAt: 0, checked: false, book: {}, booked: null, sample: null, editing: false, savedAt: 0,
  });
  // Kept on this phone for 7 days, so closing the tab or the browser loses nothing. Nothing personal is in it
  // beyond what they typed here, and "Delete my answers" or "Start over" clears it at once.
  const KEEP_MS = 7 * 24 * 3600 * 1000;
  const store = (() => { try { localStorage.setItem("hello60:t", "1"); localStorage.removeItem("hello60:t"); return localStorage; } catch { return sessionStorage; } })();
  let S = load();
  function load() {
    try {
      const d = JSON.parse(store.getItem(KEY)) || sessionStorage.getItem(KEY) && JSON.parse(sessionStorage.getItem(KEY)) || {};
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

  // ---------- reading what people type (static/parse.js, unit-tested with node) ----------
  const { readMoney, readAge, QUESTIONY, SKIP, isIncome, readCorrection } = window.Hello60Parse;

  // ---------- API with timeout, one retry and idempotency keys ----------
  async function api(path, { method = "GET", body } = {}) {
    const opts = { method, headers: { Accept: "application/json" } };
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    if (method === "POST") opts.headers["Idempotency-Key"] = crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random());
    for (let attempt = 0; attempt < 2; attempt++) {
      const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 12000);
      try {
        const r = await fetch(path, { ...opts, signal: ctl.signal });
        clearTimeout(timer);
        const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
        if (!r.ok) throw Object.assign(new Error(problem(data, r.status)), { status: r.status, data });
        return data;
      } catch (e) {
        clearTimeout(timer);
        if (e.status || attempt === 1) throw e.status ? e : Object.assign(new Error("The connection dropped. Your answers are safe on this phone."), { net: true });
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
  async function ensureSession() {
    if (S.sid) return S.sid;
    const r = await api("/sessions?event_id=" + encodeURIComponent(BOOT.event_id), { method: "POST" });
    S.sid = r.session_id; save(); return S.sid;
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
      rec.onerror = (e) => { stop(); if (e.error === "not-allowed") bot("I can't use the microphone here. Typing works just as well.", { kind: "quiet" }); };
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
    handle(text);
  });

  // ---------- messages ----------
  const toBottom = () => requestAnimationFrame(() => scrollTo({ top: document.body.scrollHeight, behavior: reduced ? "auto" : "smooth" }));
  function draw(m) {
    const el = document.createElement("div");
    if (m.who === "card") { el.className = "msg card-msg"; el.innerHTML = CARDS[m.card](m.data); }
    else {
      el.className = "msg " + (m.who === "me" ? "me" : "bot") + (m.kind ? " " + m.kind : "");
      el.innerHTML = (m.label ? `<span class="lbl">${esc(m.label)}</span>` : "") + `<p>${esc(m.text)}</p>` +
        (m.cites?.length ? `<details class="src"><summary>Based on ${m.cites.length} checked source${m.cites.length > 1 ? "s" : ""}</summary>${esc(m.cites.join(", "))}</details>` : "");
    }
    log.appendChild(el); if (m.who === "card") WIRE[m.card]?.(el, m.data); toBottom(); return el;
  }
  function push(m) { S.log.push(m); save(); return draw(m); }
  const me = (text) => push({ who: "me", text });
  async function bot(text, extra = {}) {
    const dots = document.createElement("div");
    dots.className = "msg bot typing"; dots.setAttribute("aria-hidden", "true"); dots.innerHTML = "<i></i><i></i><i></i>";
    log.appendChild(dots); toBottom();
    await wait(Math.min(850, 260 + text.length * 5));
    dots.remove();
    return push({ who: "bot", text, ...extra });
  }
  const card = (name, data) => push({ who: "card", card: name, data });
  function chips(list, { wide = false } = {}) {
    replies.className = "replies" + (wide ? " scroll" : "");
    replies.innerHTML = list.map((c, i) => `<button class="qr${c.primary ? " primary" : ""}" type="button" data-i="${i}">${esc(c.label)}</button>`).join("");
    $$(".qr", replies).forEach((b) => (b.onclick = () => { if (busy) return; const c = list[Number(b.dataset.i)]; chips([]); if (c.say !== false) me(c.echo || c.label); c.go(); }));
    fitDock();
  }
  function composerFor(kind, placeholder) {
    say.setAttribute("inputmode", { age: "numeric", money: "decimal", email: "email" }[kind] || "text");
    say.setAttribute("autocomplete", kind === "email" ? "email" : kind === "name" ? "name" : "off");
    say.placeholder = placeholder || "Type here";
  }
  let busy = false;
  async function guard(fn) { busy = true; composer.classList.add("busy"); try { await fn(); } finally { busy = false; composer.classList.remove("busy"); } }
  async function oops(err, retry) {
    if (err.status === 404 && /session not found/i.test(err.message)) {     // removed on our side (deleted, or kept past 30 days)
      await bot("That conversation is no longer on our side, so let's start a fresh one.", { kind: "warn" });
      return chips([{ label: "Start again", primary: true, say: false, go: () => restart() }]);
    }
    await bot(err.message, { kind: "warn" });
    if (retry) chips([{ label: "Try again", say: false, go: () => guard(retry) }]);
  }

  // ---------- the intake: five answers, typed the way people say them ----------
  const Q = {
    age: { ask: "How old are you?", kind: "age", ph: "Your age, like 29" },
    spend: { ask: "Roughly what does your home spend in a month? Rent, EMIs, bills, food, fees, everything.", kind: "money", ph: "Like 45k or 1.2 lakh", period: "spendPeriod" },
    save: { ask: "And how much do you save or invest in a month? SIPs, EPF, PPF and RDs all count.", kind: "money", ph: "Like 15k", period: "savePeriod" },
    saved: { ask: "How much have you saved so far, in all? FDs, funds, shares, EPF, PPF. Leave out the home you live in.", kind: "money", ph: "Like 5 lakh" },
    stop: { ask: "At what age would you like work to become optional?", kind: "age", ph: "Like 55" },
    equity: { ask: "Last one, and optional: how much of your savings is in shares or equity funds?", kind: "pick" },
  };
  const ORDER = ["age", "spend", "save", "saved", "stop", "equity"];
  const EQUITY = [["hardly_any", "Hardly any"], ["about_a_quarter", "About a quarter"], ["about_half", "About half"], ["most", "Most of it"]];
  const LABEL = { age: "Your age", spend: "You spend", save: "You save", saved: "Saved so far", stop: "Work optional from", equity: "In shares or equity funds" };

  function quickFor(step) {
    if (step === "stop") return [45, 50, 55, 60].filter((x) => x > Number(S.a.age)).map((x) => ({ label: String(x), go: () => guard(() => answer(String(x))) }));
    if (step === "equity") return [...EQUITY.map(([id, t]) => ({ label: t, go: () => guard(() => setEquity(id)) })), { label: "Not sure", go: () => guard(() => setEquity(null)) }];
    if (step === "saved") return [{ label: "Nothing yet", go: () => guard(() => answer("0")) }];
    return [];
  }
  async function ask(step) {
    S.step = step; save();
    const q = Q[step];
    await bot(q.ask);
    composerFor(q.kind, q.ph);
    chips(quickFor(step));
    if (q.kind !== "pick") say.focus({ preventScroll: true });
  }
  async function answer(text) {
    const step = S.step, q = Q[step];
    if (q.kind === "age") {
      const n = readAge(text);
      const min = step === "stop" ? Math.max(30, Number(S.a.age) + 1) : 18, max = step === "stop" ? 75 : 70;
      if (n == null) { await notAnAnswer(text, step === "age" ? "Just your age in years, like 29." : "An age, like 55."); return chips(quickFor(step)); }
      if (n < min || n > max) { await bot(step === "stop" ? `Pick an age between ${min} and 75, please.` : "Hello60 works for ages 18 to 70."); return chips(quickFor(step)); }
      S.a[step] = String(n); save();
      if (step === "age") await bot(pick([`${n}, noted.`, `Thanks. ${n} it is.`, `Got it, ${n}.`]));
      else await bot(`${n}. That's ${n - Number(S.a.age)} years from now.`);
      return next(step);
    }
    if (q.kind === "money") {
      if (SKIP.test(text.trim())) {               // 7: "no idea" is fine, but these five need a rough number
        await bot(step === "saved" ? "A rough total is fine, and 0 is fine if there's nothing yet. It only sets the range."
          : "A rough guess is fine, like 40k. It only sets the range, and you can change it later.");
        return chips(quickFor(step));
      }
      if ((step === "spend" || step === "save") && isIncome(text)) {   // 2: income is not spending or saving
        S.a.incomeNote = text.slice(0, 120); save();
        await bot(step === "spend"
          ? `That sounds like your income, thanks. I'll keep it for ${first}. What does your home spend in a month, all in?`
          : `That sounds like your income, thanks. How much of it do you save or invest each month?`);
        return chips(quickFor(step));
      }
      const r = readMoney(text);
      if (!r) { await notAnAnswer(text, "I didn't catch an amount. Try 45k, 1.5 lakh or dedh lakh."); return chips(quickFor(step)); }
      if (!r.sure) {
        S.step = step + ":unit"; save();
        await bot(`Is that ${inr(r.value * 1e3)} or ${inr(r.value * 1e5)}?`);
        return chips([{ label: inr(r.value * 1e3), go: () => guard(() => setMoney(step, `${r.text} thousand`, r.value * 1e3, r.period)) },
          { label: inr(r.value * 1e5), go: () => guard(() => setMoney(step, `${r.text} lakh`, r.value * 1e5, r.period)) }]);
      }
      return setMoney(step, r.text, r.value, r.period, r.range);
    }
    const low = text.toLowerCase();
    const hit = EQUITY.find(([, t]) => low.includes(t.toLowerCase().split(" ").pop()));
    if (hit) return setEquity(hit[0]);
    if (/not sure|don.?t know|no idea|skip/i.test(text)) return setEquity(null);
    await notAnAnswer(text, "Tap one of the options, or say not sure.");
    return chips(quickFor(step));
  }
  async function setMoney(step, text, value, period, range = false) {
    S.step = step; S.a[step] = text;
    const pkey = Q[step].period;
    if (pkey) S.a[pkey] = period || "month";
    save();
    const per = pkey ? (S.a[pkey] === "year" ? " a year" : " a month") : "";
    await bot(value === 0 ? (step === "saved" ? "Starting from zero is fine. Everyone starts somewhere." : "Zero, noted.")
      : range ? `I'll take the middle: ${inr(value)}${per}.` : pick([`${inr(value)}${per}, got it.`, `So ${inr(value)}${per}.`, `Noted: ${inr(value)}${per}.`]));
    return next(step);
  }
  async function setEquity(id) {
    S.a.equity = id; save();
    await bot(id ? "Thanks, that sets the range of returns." : "No problem. I'll use a mix that suits your age.");
    return readBack();
  }
  async function notAnAnswer(text, hint) {
    if (QUESTIONY.test(text) && text.length > 6) {
      S.pendingQ.push(text); save();
      return bot(`Good question. I'll answer it right after I show you your Sixty. ${hint}`);
    }
    return bot(hint);
  }
  async function next(step) {
    if (S.editing) { S.editing = false; save(); return readBack(); }
    return ask(ORDER[ORDER.indexOf(step) + 1]);
  }

  // ---------- read-back, then Sixty ----------
  async function readBack() {
    S.step = "readback"; save(); chips([]);
    try {
      const sid = await ensureSession();
      const r = await api(`/sessions/${sid}/answers`, { method: "POST", body: {
        age: Number(S.a.age), stop_age: Number(S.a.stop), monthly_spend: S.a.spend, monthly_spend_period: S.a.spendPeriod,
        monthly_saving: S.a.save, monthly_saving_period: S.a.savePeriod, savings_so_far: S.a.saved, equity_chip: S.a.equity } });
      S.readback = r.read_back; save();
      const unclear = r.read_back.find((x) => x.needs_confirm);
      if (unclear) {
        S.editing = true; save();
        await bot(unclear.text);
        return ask({ monthly_spend: "spend", monthly_saving: "save", savings_so_far: "saved" }[unclear.field]);
      }
      await bot("Here's what I heard. Is this right?");
      card("readback", { rows: rbRows() });
      readbackChips();
    } catch (e) {
      if (e.status === 404) { S.sid = null; save(); }
      await oops(e, readBack);
    }
  }
  const readbackChips = () => chips([{ label: "That's right", primary: true, go: () => guard(confirm) }, { label: "Change something", go: () => guard(changeMenu) }]);
  function rbRows() {
    const amount = (f) => { const x = S.readback.find((r) => r.field === f); return x ? inr(x.rupees_monthly ?? x.rupees) + (x.rupees_monthly != null ? " a month" : "") : ""; };
    return [[LABEL.age, S.a.age], [LABEL.spend, amount("monthly_spend")], [LABEL.save, amount("monthly_saving")],
      [LABEL.saved, amount("savings_so_far")], [LABEL.stop, S.a.stop], [LABEL.equity, (EQUITY.find(([id]) => id === S.a.equity) || [0, "Not sure"])[1]]];
  }
  async function changeMenu() {
    await bot("Which one?");
    chips(ORDER.map((k) => ({ label: LABEL[k], go: () => { S.editing = true; save(); guard(() => ask(k)); } })), { wide: true });
  }
  async function confirm() {
    try {
      S.sixty = await api(`/sessions/${S.sid}/confirm`, { method: "POST" }); save(); buzz();
      await bot("Here's your Sixty: you, at 60.");
      card("sixty", { sx: S.sixty, name: null, id: S.log.length });
      await talkBack(S.sixty);
      await answerPending();
      await offerCoach();
    } catch (e) { await oops(e, confirm); }
  }
  const ageWord = (x) => (x == null ? "after 75" : String(x));
  async function talkBack(sx) {
    const e = sx.freedom_earliest, l = sx.freedom_latest, goal = sx.stop_age;
    if (e == null) await bot(`At today's saving, work becomes optional only after 75, even if markets do well. Your goal is ${goal}.`);
    else if (e === l) await bot(`Work becomes optional at ${e}, whether markets do well or poorly. Your goal is ${goal}.`);
    else await bot(`If markets do well, work becomes optional at ${e}; if they do poorly, ${ageWord(l)}. Your goal is ${goal}.`);
    if (sx.gap_today > 0 && sx.extra_monthly > 0) {
      if (sx.hand_off) await bot(`With ${goal - sx.age} years to go, saving more each month can't close this on its own. That's worth a calm conversation with ${first}, who can go through every option with you.`);
      else await bot(`To make it ${goal}, you'd need to save about ${words(roundish(sx.extra_monthly))} more a month. ${first} can walk you through the choices.`);
    }
    const se = sx.freedom_step_up_earliest, sl = sx.freedom_step_up_latest;
    if (se != null && (e == null || se < e)) await bot(`One lever: if your saving rises 10% a year as your pay grows, that moves to ${se === sl ? se : `${se} to ${ageWord(sl)}`}. Flip the switch on the card to see it.`);
  }
  async function answerPending() {
    while (S.pendingQ.length) {
      const q = S.pendingQ.shift(); save();
      await bot(`You asked earlier: "${q}"`);
      await askQuestion(q, null);
    }
  }

  // ---------- the discovery coach ----------
  async function offerCoach() {
    S.step = "coach-offer"; save();
    await bot(`Can I ask you up to three short questions, so ${first} can prepare? Skip any of them.`);
    coachOfferChips();
  }
  const coachOfferChips = () => chips([{ label: "Sure", primary: true, go: () => guard(coachNext) }, { label: "Not now", go: () => guard(() => menu()) }]);
  async function showCoach(q) {
    S.coach = q; S.step = "coach"; save();
    if (q.reflect) await bot(q.reflect);
    await bot(q.text, { label: `Question ${q.turn} of ${q.max_turns}` });
    composerFor("text", "A sentence or two is plenty");
    chips([{ label: "Skip this one", go: () => guard(() => coachAnswer(null)) }]);
    say.focus({ preventScroll: true });
  }
  async function coachDone(reflect) {
    S.coachDone = true; S.coach = null; save();
    await bot(reflect && reflect !== "Thank you." ? reflect : `Thank you. ${first} will read this before you talk.`);
    return menu();
  }
  async function coachNext() {
    try {
      const q = await api(`/sessions/${S.sid}/next-question`);
      return q.done ? coachDone(q.reflect) : showCoach(q);
    } catch (e) { await oops(e, coachNext); }
  }
  async function coachAnswer(text) {
    try {
      const body = text ? { question_id: S.coach.question_id, answer: text } : { question_id: S.coach.question_id, skip: true };
      const q = await api(`/sessions/${S.sid}/discovery`, { method: "POST", body });
      return q.done ? coachDone(q.reflect) : showCoach(q);
    } catch (e) { await oops(e, () => coachAnswer(text)); }
  }

  // ---------- after the result: questions, money check, booking ----------
  async function menu(quiet = false) {
    S.step = "free"; save();
    if (!quiet) await bot("Ask me anything about your money, or pick one below.");
    composerFor("text", "Ask a question");
    const list = [{ label: "Common questions", say: false, go: () => guard(topics) }];
    if (!S.checked) list.push({ label: `${BOOT.check_name} (2 min)`, go: () => guard(startCheck) });
    list.push(S.booked ? { label: "My booking", go: () => guard(async () => { card("booked", S.booked); menu(true); }) }
      : { label: `Book a free call with ${first}`, primary: true, go: () => guard(startBooking) });
    if (S.sixty) list.push({ label: "Share with family", say: false, go: () => guard(shareFamily) });
    chips(list);
  }
  // ---------- share with family: money decisions are usually made together ----------
  function shareText() {
    const a = S.sixty.sixty_a, goal = S.sixty.stop_age;
    const link = location.origin + "/e/" + encodeURIComponent(BOOT.event_id);
    return `I tried Hello60 at ${first}'s money talk. If I keep saving as I do now, at 60 I may have about ${words(roundish(a.low))} to ${words(roundish(a.high))} in today's money. I'd like the choice to stop work at ${goal}. Can we look at it together? Try yours: ${link}`;
  }
  async function shareFamily() {
    const text = shareText();
    // the share sheet must open inside the tap itself, so it starts before any message is drawn
    const shared = navigator.share ? navigator.share({ text }).then(() => true, () => false) : Promise.resolve(false);
    await bot("Here's a message you can send. It has your range and goal, nothing else. You choose who sees it.");
    push({ who: "bot", text, kind: "quiet" });
    if (await shared) return menu(true);
    chips([
      { label: "Send on WhatsApp", primary: true, say: false, go: () => { window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener"); menu(true); } },
      { label: "Copy the message", say: false, go: async () => { try { await navigator.clipboard.writeText(text); await bot("Copied.", { kind: "quiet" }); } catch { await bot("Press and hold the message above to copy it.", { kind: "quiet" }); } menu(true); } },
      { label: "Back", say: false, go: () => menu(true) },
    ]);
  }

  async function topics() {
    await bot("People often ask these:");
    chips([...BOOT.topics.map((t) => ({ label: t.title, go: () => guard(() => askQuestion(t.title, t.id)) })), { label: "Back", say: false, go: () => menu(true) }], { wide: true });
  }
  async function askQuestion(text, topic) {
    try {
      const r = await api(`/sessions/${S.sid}/question`, { method: "POST", body: { text, topic_hint: topic || null } });
      S.asked += 1; save();
      if (r.general) await bot(r.general.text, { cites: r.general.cites });
      if (r.yours) await bot(r.yours.text, { label: "For you", cites: r.yours.cites, kind: "yours" });
      if (r.adviser) await bot(r.adviser.text, { label: `Worth asking ${first}`, kind: "host" });
      buzz();
    } catch (e) { await bot(e.message, { kind: "warn" }); }
    if (S.step === "free") menu(true);
  }

  const MC = [
    { id: "liquid_cash", q: "How much cash can you reach within a week? Savings account, FDs and liquid funds.", kind: "money", ph: "Like 2 lakh" },
    { id: "emis", q: "What do your EMIs add up to each month?", kind: "money", ph: "Like 18k", quick: [["None", "0"]] },
    { id: "monthly_income", q: "And your take-home pay a month, after tax?", kind: "money", ph: "Like 1.2 lakh" },
    { id: "income_type", q: "Is that a fixed salary, variable pay, or your own work?", kind: "pick", opts: [["salaried", "Fixed salary"], ["variable", "Variable pay"], ["self_employed", "Own work"]] },
    { id: "term_cover", q: "How much term life cover do you have? Pure term only, not endowment or ULIP.", kind: "money", ph: "Like 1 crore", quick: [["None", "0"]] },
    { id: "health_own", q: "Health cover you bought yourself?", kind: "money", ph: "Like 10 lakh", quick: [["None", "0"]] },
    { id: "health_employer", q: "And health cover from work?", kind: "money", ph: "Like 5 lakh", quick: [["None", "0"], ["5 lakh", "5 lakh"]] },
    { id: "dependants", q: "How many people depend on your income?", kind: "pick", opts: [["0", "None"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4 or more"]] },
    { id: "household", q: "Which fits your home?", kind: "pick", opts: [["single", "Just me"], ["dual_income", "Two earners"], ["sole_earner", "I earn alone"], ["single_parent", "Single parent"]] },
    { id: "city", q: "Which city do you live in? It sets the health cover suggestion.", kind: "text", ph: "Like Ludhiana" },
  ];
  async function startCheck() {
    S.mc = {}; S.mcAt = 0; save();
    await bot(`${MC.length} quick questions on cash, cover and family. Skip any; where I don't know something, I'll say so rather than guess.`);
    return mcAsk();
  }
  function mcChips() {
    const f = MC[S.mcAt], list = [];
    (f.opts || []).forEach(([v, t]) => list.push({ label: t, go: () => guard(() => mcSet(v)) }));
    (f.quick || []).forEach(([t, v]) => list.push({ label: t, go: () => guard(() => mcSet(v)) }));
    list.push({ label: "Skip", go: () => guard(() => mcSet(undefined)) });
    if (S.mcAt >= 2) list.push({ label: "That's enough", go: () => guard(mcSubmit) });
    chips(list, { wide: list.length > 4 });
  }
  async function mcAsk() {
    const f = MC[S.mcAt]; S.step = "mc"; save();
    await bot(f.q, { label: `${S.mcAt + 1} of ${MC.length}` });
    composerFor(f.kind === "money" ? "money" : "text", f.ph || "Type or tap");
    mcChips();
    if (f.kind === "money") say.focus({ preventScroll: true });
  }
  async function mcType(text) {
    const f = MC[S.mcAt];
    if (SKIP.test(text.trim())) return mcSet(undefined);                      // 7: typed skip stays unknown
    if (f.kind === "text") return mcSet(text.trim().slice(0, 40));
    if (f.kind === "money") {
      const r = readMoney(text);
      if (!r) { await bot("An amount please, like 2 lakh, or tap Skip."); return mcChips(); }
      if (!r.sure) { await bot(`Is that ${inr(r.value * 1e3)} or ${inr(r.value * 1e5)}? Type it with k or lakh, please.`); return mcChips(); }
      return mcSet(r.text);
    }
    const hit = f.opts.find(([v, t]) => t.toLowerCase() === text.toLowerCase() || v === text.trim());
    if (hit) return mcSet(hit[0]);
    await bot("Tap one of the options, or Skip."); return mcChips();
  }
  async function mcSet(value) {
    if (value !== undefined) S.mc[MC[S.mcAt].id] = value;
    S.mcAt += 1; save();
    return S.mcAt < MC.length ? mcAsk() : mcSubmit();
  }
  async function mcSubmit() {
    chips([]);
    const b = {};                                   // 1: only what they told us; a skipped answer stays unknown
    for (const k of ["liquid_cash", "emis", "monthly_income", "term_cover", "health_own", "health_employer"]) if (S.mc[k] !== undefined) b[k] = String(S.mc[k]);
    if (S.mc.income_type) b.income_type = S.mc.income_type;
    if (S.mc.dependants !== undefined) b.dependants = Number(S.mc.dependants);
    if (S.mc.household) b.household = S.mc.household;
    if (S.mc.city) b.city = S.mc.city;
    try {
      const r = await api(`/sessions/${S.sid}/second-look`, { method: "POST", body: b });
      S.checked = true; save(); buzz();
      await bot(`Here's your ${BOOT.check_name.toLowerCase()}. ${first} sees this list before your call.`);
      card("check", { items: r.items });
      menu(true);
    } catch (e) { await oops(e, mcSubmit); }
  }

  // ---------- booking ----------
  const tz = { timeZone: "Asia/Kolkata" };
  const fmt = (d, o) => new Intl.DateTimeFormat("en-IN", { ...o, ...tz }).format(d);
  const fmtTime = (d) => fmt(d, { hour: "numeric", minute: "2-digit", hour12: true }).toUpperCase();
  const fmtSlot = (iso) => { const d = new Date(iso); return `${fmt(d, { weekday: "short", day: "numeric", month: "short" })}, ${fmtTime(d)}`; };
  async function startBooking() {
    try {
      const r = await api("/slots");
      if (!r.slots.length) { await bot(`${first} has no free times this week. I can have ${first} email you instead.`); return emailOnly(); }
      S.step = "book-slot"; save();
      await bot(`Here are ${first}'s free times. ${first} reads your answers before you talk, so the call starts where you are.`);
      card("slots", { slots: r.slots, minutes: r.slot_minutes });
      chips([{ label: "Just email me my numbers", go: () => guard(emailOnly) }, { label: "Not now", go: () => guard(() => menu(true)) }]);
    } catch (e) { await oops(e, startBooking); }
  }
  async function slotPicked(iso) {
    S.book = { slot: iso }; S.step = "book-mode"; save(); chips([]);
    me(fmtSlot(iso));
    await bot("Phone, video or in person?");
    modeChips();
  }
  const modeChips = () => chips([["call", "Phone"], ["video", "Video"], ["in_person", "In person"]].map(([v, t]) => ({ label: t, go: () => guard(async () => { S.book.mode = v; save(); await askName(); }) })));
  async function askName() {
    S.step = "book-name"; save();
    await bot("Your name, please?");
    composerFor("name", "Your name"); say.focus({ preventScroll: true });
  }
  async function askEmail(mode) {
    S.step = mode === "book" ? "book-email" : "email-only"; save();
    await bot(mode === "book" ? "And your email, for the confirmation?" : "Your email?");
    composerFor("email", "you@example.com"); say.focus({ preventScroll: true });
  }
  async function emailOnly() { await bot(`Fine. ${first} will check your numbers and email them to you. No call needed.`); return askEmail("email"); }
  function consentCard(mode) { S.step = "consent"; save(); composerFor("text", "Type here"); card("consent", { mode, slot: S.book.slot }); }
  async function book() {
    try {
      await api(`/sessions/${S.sid}/booking`, { method: "POST", body: { slot_iso: S.book.slot, mode: S.book.mode || "call", name: S.book.name, email: S.book.email, consent: true } });
      S.booked = { slot: S.book.slot, mode: S.book.mode || "call" }; save(); buzz();
      card("booked", S.booked);
      await bot(`A confirmation is on its way to ${S.book.email}. Nothing changes unless you decide it should.`);
      menu(true);
    } catch (e) {
      if (e.status === 409) { await bot("That time was just taken. Here are the times still free."); return startBooking(); }
      await oops(e, book);
    }
  }
  async function sendEmailOnly() {
    try {
      await api(`/sessions/${S.sid}/email`, { method: "POST", body: { email: S.book.email, consent: true } });
      buzz(); await bot(`Done. ${first} will check your numbers and email them to ${S.book.email}.`); menu(true);
    } catch (e) { await oops(e, sendEmailOnly); }
  }

  // ---------- what typing means at each step ----------
  async function correct(c) {
    const { field } = c;
    if (field === "age" || field === "stop") {
      const n = readAge(c.raw);
      if (field === "stop" && n <= Number(S.a.age)) return bot(`Your stop age needs to be after ${S.a.age}.`);
      S.a[field] = String(n);
    } else {
      const r = readMoney(c.raw);
      if (!r.sure) { await bot(`Is that ${inr(r.value * 1e3)} or ${inr(r.value * 1e5)}? Type it with k or lakh, please.`); return; }
      S.a[field] = r.text; if (Q[field].period) S.a[Q[field].period] = r.period || "month";
    }
    save();
    await bot(`Updated: ${LABEL[field].toLowerCase()} ${field === "age" || field === "stop" ? S.a[field] : S.a[field].replace(/^(\d)/, "₹$1")}.`);
    if (S.sixty) { S.editing = false; return readBack(); }        // after the result: work it out again
    if (Q[S.step.split(":")[0]]) return ask(S.step.split(":")[0]);
  }

  async function handle(text) {
    me(text); chips([]);
    await guard(async () => {
      const st = S.step;
      const fix = !st.startsWith("book") && st !== "consent" && st !== "mc" ? readCorrection(text) : null;
      if (fix && (S.a[fix.field] || S.sixty)) return correct(fix);      // 7: "actually I spend 60k"
      if (st.endsWith(":unit")) { S.step = st.split(":")[0]; save(); return answer(text); }
      if (Q[st]) return answer(text);
      if (st === "intro") return startIntake();
      if (st === "readback") {
        if (QUESTIONY.test(text)) { S.pendingQ.push(text); save(); await bot("I'll answer that right after your Sixty. Is the summary above right?"); }
        else await bot("Tap That's right, or Change something.");
        return readbackChips();
      }
      if (st === "coach-offer") return /^(no|not now|later|skip|nahi)/i.test(text) ? menu() : coachNext();
      if (st === "coach") {
        if (QUESTIONY.test(text) && S.coach) {     // 3: a question, not an answer: answer it, then ask again
          await askQuestion(text, null, { quiet: true });
          await bot("Back to my question, if that's all right:");
          return showCoach({ ...S.coach, reflect: null });
        }
        return coachAnswer(text);
      }
      if (st === "mc") return mcType(text);
      if (st === "book-name") { if (text.length < 2) return bot("Your name, please?"); S.book.name = text.slice(0, 80); save(); return askEmail("book"); }
      if (st === "book-email" || st === "email-only") {
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(text)) return bot("That doesn't look like an email. Try again?");
        S.book.email = text; save(); return consentCard(st === "book-email" ? "book" : "email");
      }
      if (st === "book-mode") { await bot("Phone, video or in person?"); return modeChips(); }
      if (st === "book-slot" || st === "consent") return bot("Pick from the card above. I'll take your question right after.");
      return askQuestion(text, null);           // after the result: their own question
    });
  }
  async function startIntake() {
    await bot("Great. Type your answers the way you'd say them. I'll read them back before working anything out.");
    return ask("age");
  }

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
    consent: (d) => `<div class="card"><h2>${d.mode === "book" ? "One last thing" : "Before I save your email"}</h2>
      <label class="consent"><input type="checkbox" data-act="consent"><span>${esc(BOOT.consent)}</span></label>
      <button class="btn" type="button" data-act="go" disabled>${d.mode === "book" ? `Book ${esc(fmtSlot(d.slot))}` : "Email me my numbers"}</button></div>`,
    booked: (d) => `<div class="card booked"><h2>You're booked</h2><p class="when">${esc(fmtSlot(d.slot))}</p>
      <p>${esc({ call: "Phone call", video: "Video call", in_person: "In person" }[d.mode] || "Call")} with ${esc(host)}, ${esc(BOOT.host_label)}.</p>
      <a class="btn line" href="/sessions/${encodeURIComponent(S.sid)}/booking.ics" download="hello60-call.ics">Add to calendar</a></div>`,
  };
  const WIRE = {
    sixty: (el, d) => {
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
        if (busy || S.step !== "book-slot") return;
        $$("[data-slot]", el).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        guard(() => slotPicked(b.dataset.slot));
      }));
    },
    consent: (el, d) => {
      const box = el.querySelector("[data-act=consent]"), go = el.querySelector("[data-act=go]");
      if (S.step !== "consent") { box.disabled = true; go.remove(); return; }
      box.onchange = () => (go.disabled = !box.checked);
      go.onclick = () => { if (busy) return; go.disabled = true; box.disabled = true; guard(d.mode === "book" ? book : sendEmailOnly); };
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
    $$("[data-sample]", sheet).forEach((b) => (b.onclick = () => { closeSheet(); guard(() => runSample(b.dataset.sample)); }));
  }
  async function runSample(id) {
    restart(true);
    try {
      const r = await api("/sessions/demo/" + encodeURIComponent(id), { method: "POST" });
      const sx = await api(`/sessions/${r.session_id}/confirm`, { method: "POST" });
      Object.assign(S, { sid: r.session_id, sixty: sx, sample: r.persona, step: "free" }); save();
      await bot(`Here's a sample person: ${r.persona}. Their numbers are made up.`);
      card("sixty", { sx, name: r.persona.split(" ")[0], id: S.log.length });
      await talkBack(sx);
      me(r.question);
      await askQuestion(r.question, null);
      await offerCoach();
    } catch (e) { await oops(e); }
  }
  function confirmDelete() {
    fillSheet("Delete your answers?", `<p>This removes your answers and anything you asked from ${esc(first)}'s list. It can't be undone.</p><button class="btn" type="button" id="del-yes">Delete my answers</button>`);
    $("#del-yes", sheet).onclick = async () => {
      try { if (S.sid) await api("/sessions/" + S.sid, { method: "DELETE" }); } catch (e) { if (e.status !== 404) return fillSheet("Couldn't delete", `<p>${esc(e.message)}</p>`); }
      closeSheet(); restart(); live.textContent = "Your answers are deleted.";
    };
  }
  function restart(silent = false) { S = fresh(); save(); log.innerHTML = ""; chips([]); if (!silent) greet(); }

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

  // ---------- start or resume ----------
  const introChips = () => chips([{ label: "Let's start", primary: true, go: () => guard(startIntake) }, { label: "Try a sample person", say: false, go: samplePicker }]);
  async function greet() {
    S.step = "intro"; save();
    await bot(`Hi, I'm Hello60, here for ${host}'s talk. I'll ask you five quick things and show you Sixty: you, at 60. No sign-up.`);
    await bot(`${BOOT.disclaimers[0]} ${BOOT.disclaimers[1].split(". ")[0]}. I'm an AI tool, and ${first} checks anything emailed to you. ${BOOT.consent} Typing your answers means you agree to that.`, { kind: "quiet" });
    composerFor("text", "Type here");
    introChips();
  }
  function resume() {
    S.log.forEach(draw);
    $$(".strip.draw", log).forEach((x) => x.classList.remove("draw"));
    const st = S.step.split(":")[0];
    if (Q[st]) { composerFor(Q[st].kind, Q[st].ph); return chips(quickFor(st)); }
    if (st === "intro") return introChips();
    if (st === "readback") return readbackChips();
    if (st === "coach-offer") return coachOfferChips();
    if (st === "coach") { composerFor("text", "A sentence or two is plenty"); return chips([{ label: "Skip this one", go: () => guard(() => coachAnswer(null)) }]); }
    if (st === "mc") { composerFor(MC[S.mcAt].kind === "money" ? "money" : "text", MC[S.mcAt].ph); return mcChips(); }
    if (st === "book-mode") return modeChips();
    if (st === "book-name") return composerFor("name", "Your name");
    if (st === "book-email" || st === "email-only") return composerFor("email", "you@example.com");
    if (st === "book-slot" || st === "consent") return;
    return menu(true);
  }
  if (S.log.length) resume(); else greet();
})();
