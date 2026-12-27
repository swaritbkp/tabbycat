/* Hello60 phone screens. Plain JS, no build step. Plan: docs/SCREENS.md */
(() => {
  "use strict";
  const BOOT = JSON.parse(document.getElementById("boot").textContent);
  const app = document.getElementById("app");
  const live = document.getElementById("live");
  const sheet = document.getElementById("sheet");
  const KEY = "hello60:" + BOOT.event_id;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const firstName = BOOT.host.split(" ")[0];

  // The page's security policy blocks inline style attributes, so layout values ride in data-css and are applied here.
  const applyCss = (root) => (root.matches?.("[data-css]") ? [root] : []).concat([...(root.querySelectorAll?.("[data-css]") || [])]).forEach((el) => {
    el.getAttribute("data-css").split(";").forEach((d) => { const i = d.indexOf(":"); if (i > 0) el.style.setProperty(d.slice(0, i).trim(), d.slice(i + 1).trim()); });
    el.removeAttribute("data-css");
  });
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && applyCss(n)))).observe(document.body, { childList: true, subtree: true });

  // ---------- state, kept on the phone so a refresh or bad Wi-Fi loses nothing ----------
  const fresh = () => ({
    sid: null, view: "welcome", q: 0, editing: false,
    a: { age: "", spend: "", spendPeriod: "month", save: "", savePeriod: "month", saved: "", stop: "", equity: null },
    readback: null, sixty: null, stepUp: false, asked: [], coachDone: false, check: null, mc: null, booked: null, emailed: false,
  });
  let S = load();
  function load() { try { return Object.assign(fresh(), JSON.parse(sessionStorage.getItem(KEY)) || {}); } catch { return fresh(); } }
  function save() { try { sessionStorage.setItem(KEY, JSON.stringify(S)); } catch { /* private mode: fine */ } }

  // ---------- helpers ----------
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const $ = (sel, root = app) => root.querySelector(sel);
  const $$ = (sel, root = app) => [...root.querySelectorAll(sel)];
  const say = (t) => { live.textContent = ""; setTimeout(() => { live.textContent = t; }, 30); };
  const ICON = {
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
    go: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>',
  };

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
  const amt = (n) => `<span class="amt">${words(n).replace(/ (lakh|crore)$/, " <small>$1</small>")}</span>`;
  const ageText = (x) => (x == null ? "75+" : String(x));

  // A quick, local reading of an amount, only for the hint under the field. The server's read-back is final.
  const SPOKEN = { dedh: 1.5, dhai: 2.5, sava: 1.25, saade: null };
  const UNIT = { k: 1e3, thousand: 1e3, hazar: 1e3, hazaar: 1e3, l: 1e5, lac: 1e5, lacs: 1e5, lakh: 1e5, lakhs: 1e5, cr: 1e7, crore: 1e7, crores: 1e7 };
  function readLocal(text) {
    let t = String(text || "").toLowerCase().replace(/₹|rs\.?|inr|rupees?/g, " ").replace(/,/g, "").trim();
    if (!t) return null;
    t = t.replace(/\b(a|per|every|\/)\s*(month|year|yr|mo|annum)\b|\b(monthly|yearly|annually|pm|pa)\b/g, "").trim();
    let m = t.match(/^(dedh|dhai|sava)\s*([a-z]+)$/);
    if (m && UNIT[m[2]]) return { value: SPOKEN[m[1]] * UNIT[m[2]], sure: true };
    m = t.match(/^(\d+(?:\.\d+)?)\s*([a-z]*)$/);
    if (!m) return null;
    const num = parseFloat(m[1]), unit = m[2];
    if (unit && !UNIT[unit]) return null;
    if (!unit && num > 0 && num < 1000) return { value: num, sure: false };
    return { value: num * (unit ? UNIT[unit] : 1), sure: true };
  }

  // A tiny tap of vibration on the moments that matter (Android; ignored elsewhere and when motion is reduced)
  const buzz = () => { if (!reduced && navigator.vibrate) navigator.vibrate(12); };
  const offline = document.createElement("p");
  offline.className = "offline"; offline.setAttribute("role", "status"); offline.hidden = navigator.onLine !== false;
  offline.textContent = "You're offline. Your answers are safe on this phone; carry on when you're back.";
  document.body.prepend(offline);
  addEventListener("offline", () => (offline.hidden = false));
  addEventListener("online", () => (offline.hidden = true));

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
  function busy(btn, on) {
    if (!btn) return;
    if (on) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = '<span class="spin" aria-hidden="true"></span><span>' + esc(btn.dataset.busy || "One moment") + "</span>"; }
    else if (btn.dataset.label) { btn.disabled = false; btn.innerHTML = btn.dataset.label; }
  }
  function oops(where, err, retry) {
    const box = document.createElement("div");
    box.className = "oops"; box.setAttribute("role", "alert");
    box.innerHTML = "<p>" + esc(err.message) + "</p>" + (retry ? '<button class="link" type="button">Try again</button>' : "");
    where.querySelector(".oops")?.remove();
    where.appendChild(box);
    if (retry) box.querySelector("button").onclick = () => { box.remove(); retry(); };
  }

  // ---------- navigation: one screen at a time, phone back gesture supported ----------
  function go(view, extra = {}, { replace = false, back = false } = {}) {
    Object.assign(S, { view }, extra); save();
    const state = { view, q: S.q };
    replace ? history.replaceState(state, "") : history.pushState(state, "");
    paint(back);
  }
  addEventListener("popstate", (e) => {
    const st = e.state || { view: "welcome" };
    if (S.view === "check" && st.view === "check" && S.check) { history.back(); return; }   // skip the finished steps
    if (S.view === "check" && st.view === "check" && S.mc?.step > 0 && !S.check) S.mc.step -= 1;
    else if (S.view === "check" && st.view !== "check" && S.mc && !S.check) S.mc.step = 0;
    S.view = st.view; if (st.q != null) S.q = st.q; save(); paint(true);
  });
  function paint(back = false) {
    const swap = () => {
      app.innerHTML = (VIEWS[S.view] || VIEWS.welcome)();
      document.body.classList.remove("typing");
      (AFTER[S.view] || (() => {}))();
      const focusEl = $("[autofocus]") || $("h1");
      if (focusEl) { if (focusEl.tagName === "H1") focusEl.setAttribute("tabindex", "-1"); focusEl.focus({ preventScroll: true }); }
      scrollTo(0, 0);
    };
    document.documentElement.classList.toggle("back-nav", back);
    if (document.startViewTransition && !reduced) {
      const t = document.startViewTransition(swap);
      t.ready.catch(() => {}); t.finished.catch(() => {});
    } else swap();
  }
  // keep the bottom bar out of the way while typing
  document.addEventListener("focusin", (e) => { if (e.target.matches("input[type=text], input[type=email], input[inputmode], textarea")) document.body.classList.add("typing"); });
  document.addEventListener("focusout", () => setTimeout(() => { if (!document.activeElement?.matches("input, textarea")) document.body.classList.remove("typing"); }, 60));

  const top = (backTo, steps) => `<div class="top">${backTo ? `<button class="back" type="button" data-back aria-label="Back">${ICON.back}</button>` : ""}${steps || `<span class="who">${esc(BOOT.host)}'s talk</span>`}</div>`;
  const bar = (inner, hideTyping = false) => `<div class="bar${hideTyping ? " hide-typing" : ""}"><div class="bar-in">${inner}</div></div>`;
  app.addEventListener("click", (e) => { if (e.target.closest("[data-back]")) history.back(); });

  // ---------- the questions ----------
  const QS = [
    { key: "age", kind: "int", label: "How old are you?", ph: "29", why: "Your age sets how many years your money has to grow.", min: 18, max: 70 },
    { key: "spend", kind: "money", period: "spendPeriod", label: "What do you spend in a month?", ph: "45k", why: "Rent, EMIs, bills, food, school fees, everything. Your spending today is what your money will need to cover later." },
    { key: "save", kind: "money", period: "savePeriod", label: "How much do you save or invest in a month?", ph: "15k", why: "Count SIPs, EPF, PPF, RDs and anything else you put away each month." },
    { key: "saved", kind: "money", label: "How much have you saved so far, in all?", ph: "5 lakh", why: "FDs, funds, shares, EPF, PPF and savings. Leave out the home you live in." },
    { key: "stop", kind: "int", label: "At what age would you like work to become optional?", ph: "55", why: "This only sets the goal. You can change it later.", chips: [45, 50, 55, 60], min: 30, max: 75 },
    { key: "equity", kind: "pick", optional: true, label: "How much of your savings is in shares or equity funds?", why: "This sets the range of returns. Not sure? Skip it and Hello60 uses a mix for your age.",
      options: [["hardly_any", "Hardly any"], ["about_a_quarter", "About a quarter"], ["about_half", "About half"], ["most", "Most of it"]] },
  ];

  const UNITS = [["thousand", "thousand"], ["lakh", "lakh"], ["crore", "crore"]];
  const UNIT_RE = /\s*(k|thousand|hazaa?r|l|lacs?|lakhs?|cr|crores?)\s*$/i;
  const unitOf = (v) => { const m = String(v || "").match(UNIT_RE); if (!m) return null; const u = m[1].toLowerCase(); return u.startsWith("c") ? "crore" : /^(l|lac|lacs|lakh|lakhs)$/.test(u) ? "lakh" : "thousand"; };
  const VIEWS = {};
  const AFTER = {};

  VIEWS.welcome = () => `
    <section class="screen welcome">
      ${top(false)}
      <h1 class="hello">Say hello to Sixty.</h1>
      <p class="lead">Sixty is you at 60. Answer five quick questions and see what you'd have by then, and when work could become optional.</p>
      <div class="peek" aria-hidden="true"><div class="peek-track"><i class="peek-band"></i><i class="peek-now"></i><i class="peek-sixty"></i></div>
        <div class="peek-labels"><span>You now</span><span class="mid">60</span><span>90</span></div></div>
      <p class="facts">About 90 seconds. No sign-up. Every number shows how it was worked out.</p>
      <p class="disc">${esc(BOOT.disclaimers[1] || BOOT.disclaimers[0])} <button class="link small" type="button" id="more-disc">More about this tool</button></p>
      <button class="link" type="button" id="sample">Try it with a sample person</button>
    </section>
    ${bar(`<button class="btn" type="button" id="start">${S.readback ? "Carry on where I left off" : "Start"}</button>`)}`;
  AFTER.welcome = () => {
    $("#start").onclick = () => {
      if (S.sixty) return go("sixty");
      if (S.readback) return go("readback");
      go("q", { q: 0 });
    };
    $("#more-disc").onclick = () => openSheet("About this tool", BOOT.disclaimers.map((d) => `<p>${esc(d)}</p>`).join("") + `<p class="soft small">${esc(BOOT.consent)}</p>`);
    $("#sample").onclick = () => openSheet("Pick a sample person", `<p class="soft">Made-up people with made-up numbers, for trying the flow.</p>` +
      BOOT.samples.map((p) => `<button class="go" type="button" data-sample="${esc(p.id)}"><div><b>${esc(p.name)}</b><span>${esc(p.about)}</span></div>${ICON.go}</button>`).join(""), (panel) => {
      $$("[data-sample]", panel).forEach((b) => (b.onclick = async () => {
        b.disabled = true;
        try {
          const r = await api("/sessions/demo/" + encodeURIComponent(b.dataset.sample), { method: "POST" });
          const sx = await api(`/sessions/${r.session_id}/confirm`, { method: "POST" });
          closeSheet();
          Object.assign(S, fresh(), { sid: r.session_id, sixty: sx, sample: r.persona, sampleQ: r.question, readback: [] });
          go("sixty");
        } catch (e) { b.disabled = false; oops(panel, e); }
      }));
    });
  };

  VIEWS.q = () => {
    const q = QS[S.q], v = S.a[q.key];
    const steps = `<div class="steps" aria-label="Question ${S.q + 1} of ${QS.length}">${QS.map((x, i) => `<i class="${x.optional ? "opt " : ""}${i <= S.q ? "on" : ""}"></i>`).join("")}</div>`;
    let field = "";
    if (q.kind === "int" || q.kind === "money") {
      field = `<div class="field">
        <input class="big" id="ans" ${q.kind === "int" ? 'inputmode="numeric" pattern="[0-9]*" maxlength="2"' : 'inputmode="decimal" maxlength="40"'} type="text"
          autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="next" placeholder="${esc(q.ph)}" value="${esc(v)}" aria-describedby="hint why" autofocus>
        ${q.kind === "money" ? `<div class="units" role="group" aria-label="Unit">${UNITS.map(([u, t]) => `<button class="unit" type="button" data-unit="${u}" aria-pressed="${unitOf(v) === u}">${t}</button>`).join("")}</div>` : ""}
        <div class="hint" id="hint" aria-live="polite"></div>
        ${q.period ? `<div class="seg" role="group" aria-label="Per month or per year">${["month", "year"].map((p) => `<button type="button" data-period="${p}" aria-pressed="${S.a[q.period] === p}">a ${p}</button>`).join("")}</div>` : ""}
        ${q.chips ? `<div class="chips">${q.chips.map((c) => `<button class="chip" type="button" data-chip="${c}" aria-pressed="${String(v) === String(c)}">${c}</button>`).join("")}</div>` : ""}
      </div>`;
    } else {
      field = `<div class="options" role="group" aria-labelledby="qlabel">${q.options.map(([id, t]) => `<button class="option" type="button" data-pick="${id}" aria-pressed="${v === id}">${esc(t)}<span class="tick" aria-hidden="true"></span></button>`).join("")}</div>`;
    }
    const last = S.q === QS.length - 1;
    return `<section class="screen q">
      ${top(true, steps)}
      <h1 id="qlabel"><label for="ans">${esc(q.label)}</label></h1>
      ${field}
      <p class="why" id="why">${esc(q.why)}</p>
    </section>
    ${bar(`<button class="btn" type="button" id="next" data-busy="Reading your answers">${last ? "See what I heard" : S.editing ? "Save" : "Next"}</button>${q.optional ? '<button class="btn quiet" type="button" id="skip">Skip, I\'m not sure</button>' : ""}`)}`;
  };
  AFTER.q = () => {
    const q = QS[S.q], input = $("#ans"), hint = $("#hint");
    const showHint = () => {
      if (!input) return;
      const raw = input.value.trim(); hint.className = "hint"; input.removeAttribute("aria-invalid");
      if (!raw) { hint.textContent = ""; return; }
      if (q.kind === "int") {
        const n = Number(raw);
        if (!Number.isInteger(n) || n < q.min || n > q.max) { hint.className = "hint warn"; hint.textContent = `Between ${q.min} and ${q.max}, please.`; }
        else if (q.key === "stop" && Number(S.a.age) && n <= Number(S.a.age)) { hint.className = "hint warn"; hint.textContent = `That's not after your age of ${S.a.age}.`; }
        else hint.textContent = q.key === "stop" ? `${n - Number(S.a.age || 0)} years from now` : "";
        return;
      }
      const r = readLocal(raw), per = q.period ? " a " + S.a[q.period] : "";
      if (!r) { hint.textContent = "Try 45000, 45k or 1.5 lakh"; return; }
      if (!r.sure) { hint.className = "hint warn"; hint.textContent = `${inr(r.value * 1e3)} or ${inr(r.value * 1e5)}? Tap thousand or lakh.`; return; }
      hint.textContent = inr(r.value) + per;
    };
    if (input) {
      input.addEventListener("input", () => { S.a[q.key] = input.value; save(); showHint(); $$("[data-unit]").forEach((u) => u.setAttribute("aria-pressed", String(unitOf(input.value) === u.dataset.unit))); $$("[data-chip]").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.chip === input.value.trim()))); });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); next(); } });
      showHint();
    }
    $$("[data-unit]").forEach((b) => (b.onclick = () => {
      const on = b.getAttribute("aria-pressed") !== "true";
      const num = input.value.replace(UNIT_RE, "").trim();
      input.value = on ? (num ? num + " " : "") + b.dataset.unit : num;
      S.a[q.key] = input.value; save();
      $$("[data-unit]").forEach((x) => x.setAttribute("aria-pressed", String(on && x === b)));
      showHint(); input.focus();
      const end = num.length; try { input.setSelectionRange(end, end); } catch { /* number inputs */ }
    }));
    $$("[data-period]").forEach((b) => (b.onclick = () => { S.a[q.period] = b.dataset.period; save(); $$("[data-period]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); showHint(); input.focus(); }));
    $$("[data-chip]").forEach((b) => (b.onclick = () => { input.value = b.dataset.chip; S.a[q.key] = b.dataset.chip; save(); $$("[data-chip]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); showHint(); }));
    $$("[data-pick]").forEach((b) => (b.onclick = () => { S.a.equity = b.dataset.pick; save(); $$("[data-pick]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); setTimeout(next, reduced ? 0 : 220); }));
    $("#skip")?.addEventListener("click", () => { S.a.equity = null; save(); next(); });
    $("#next").onclick = next;
  };
  function next() {
    const q = QS[S.q], input = $("#ans");
    if (input) {
      const raw = input.value.trim(); let msg = "";
      if (!raw) msg = "Please answer to carry on.";
      else if (q.kind === "int") {
        const n = Number(raw);
        if (!Number.isInteger(n) || n < q.min || n > q.max) msg = `Please type an age between ${q.min} and ${q.max}.`;
        else if (q.key === "stop" && n <= Number(S.a.age)) msg = `Please pick an age after ${S.a.age}.`;
      } else if (!readLocal(raw) && !/[a-z0-9]/i.test(raw)) msg = "Please type an amount, like 45k.";
      if (msg) { input.setAttribute("aria-invalid", "true"); $("#hint").className = "err"; $("#hint").textContent = msg; input.focus(); return; }
    }
    if (S.editing || S.q === QS.length - 1) return submitAnswers();
    go("q", { q: S.q + 1 });
  }
  async function submitAnswers(btn = $("#next")) {
    busy(btn, true);
    try {
      const sid = await ensureSession();
      const r = await api(`/sessions/${sid}/answers`, { method: "POST", body: {
        age: Number(S.a.age), stop_age: Number(S.a.stop),
        monthly_spend: S.a.spend, monthly_spend_period: S.a.spendPeriod,
        monthly_saving: S.a.save, monthly_saving_period: S.a.savePeriod,
        savings_so_far: S.a.saved, equity_chip: S.a.equity,
      } });
      S.readback = r.read_back; S.sixty = null; S.editing = false; save();
      go("readback");
    } catch (e) {
      busy(btn, false);
      if (e.status === 404) { S.sid = null; save(); }
      oops($(".screen"), e, () => submitAnswers(btn));
    }
  }

  // ---------- read-back ----------
  const FIELD = { monthly_spend: ["spend", "You spend", 1], monthly_saving: ["save", "You save", 2], savings_so_far: ["saved", "Saved so far", 3] };
  const EQUITY = { hardly_any: "Hardly any", about_a_quarter: "About a quarter", about_half: "About half", most: "Most of it" };
  VIEWS.readback = () => {
    const rows = [`<div class="row"><div><dt>Your age</dt><dd>${esc(S.a.age)}</dd></div><button class="link" type="button" data-edit="0" aria-label="Change your age">Change</button></div>`];
    for (const rb of S.readback || []) {
      const [key, label, idx] = FIELD[rb.field];
      if (rb.needs_confirm) {
        const n = parseFloat(String(S.a[key]).replace(/[^\d.]/g, "")) || 0;
        rows.push(`<div class="row ask"><div><dt>${label}: which did you mean?</dt>
          <div class="chips"><button class="chip" type="button" data-fix="${key}" data-val="${n * 1000}">${inr(n * 1e3)}</button><button class="chip" type="button" data-fix="${key}" data-val="${n} lakh">${inr(n * 1e5)}</button></div></div></div>`);
      } else {
        const amount = rb.rupees_monthly ?? rb.rupees;
        const per = rb.rupees_monthly != null ? `<span class="soft small"> a month</span>` : "";
        rows.push(`<div class="row"><div><dt>${label}</dt><dd>${inr(amount)}${per}</dd></div><button class="link" type="button" data-edit="${idx}" aria-label="Change: ${label}">Change</button></div>`);
      }
    }
    rows.push(`<div class="row"><div><dt>Work optional from</dt><dd>${esc(S.a.stop)}</dd></div><button class="link" type="button" data-edit="4" aria-label="Change the age">Change</button></div>`);
    rows.push(`<div class="row"><div><dt>In shares or equity funds</dt><dd>${esc(EQUITY[S.a.equity] || "Not sure")}</dd></div><button class="link" type="button" data-edit="5" aria-label="Change the share in equity">Change</button></div>`);
    const unclear = (S.readback || []).some((r) => r.needs_confirm);
    return `<section class="screen">
      ${top(true)}
      <h1>Here's what I heard</h1>
      <p class="soft" data-css="margin-top:8px">${unclear ? "One amount could mean two things. Tap the right one." : "Check these before Hello60 works out your numbers."}</p>
      <dl class="rows">${rows.join("")}</dl>
    </section>
    ${bar(`<button class="btn" type="button" id="ok" data-busy="Working out your Sixty" ${unclear ? "disabled" : ""}>That's right</button>`)}`;
  };
  AFTER.readback = () => {
    $$("[data-edit]").forEach((b) => (b.onclick = () => go("q", { q: Number(b.dataset.edit), editing: true })));
    $$("[data-fix]").forEach((b) => (b.onclick = () => { S.a[b.dataset.fix] = b.dataset.val; save(); submitAnswers(b); }));
    $("#ok").onclick = async () => {
      const btn = $("#ok"); busy(btn, true);
      try {
        S.sixty = await api(`/sessions/${S.sid}/confirm`, { method: "POST" }); save();
        buzz(); go("sixty");
      } catch (e) { busy(btn, false); oops($(".screen"), e, () => btn.click()); }
    };
  };

  // ---------- Sixty: the life strip ----------
  function strip(sx, stepUp) {
    const age = Number(sx.age ?? S.a.age) || 30, end = 90, span = end - age;
    const pos = (x) => ((x - age) / span) * 100;
    const e = stepUp ? sx.freedom_step_up_earliest : sx.freedom_earliest;
    const l = stepUp ? sx.freedom_step_up_latest : sx.freedom_latest;
    let band = "", cap = "";
    if (e == null) {          // not before 75 even in good markets: a faint band past 75
      band = `<div class="band faint" data-css="left:${pos(76)}%;width:${100 - pos(76)}%"></div>`;
      cap = `<span class="cap" data-css="left:${pos(76)}%">75+</span>`;
    } else {
      const left = pos(e), right = l != null ? pos(l + 1) : pos(76);
      band = `<div class="band${l == null ? " open" : ""}" data-css="left:${left}%;width:${Math.max(right - left, 1.2)}%"></div>`;
      cap = `<span class="cap" data-css="left:${left}%">${e === l ? e : e + "–" + ageText(l)}</span>`;
    }
    const sixtyAt = age < 60 ? `<div class="flag sixty" data-css="left:${pos(60)}%"></div>` : "";
    const goal = Number(sx.stop_age);
    const goalAt = goal > age && goal < 90 && goal !== 60 ? `<div class="flag goal" data-css="left:${pos(goal)}%"></div>` : "";
    const goalLabel = goalAt && pos(goal) > 20 && pos(goal) < 86 ? `<span class="goal-l" data-css="left:${pos(goal)}%">goal ${goal}</span>` : "";
    const show60 = age < 56 && !(goalAt && Math.abs(goal - 60) < 6);
    return `<div class="strip draw" data-css="--tick:calc(100% / ${span})" role="img" aria-label="${esc(stripSentence(age, e, l))}">
      ${cap}<div class="track">${band}${sixtyAt}${goalAt}<div class="flag now" data-css="left:0"></div></div>
      <div class="labels" aria-hidden="true"><span class="l" data-css="left:0">${age} now</span>${show60 ? `<span data-css="left:${pos(60)}%">60</span>` : ""}${goalLabel}<span class="r" data-css="left:100%">90</span></div>
    </div>`;
  }
  const stripSentence = (age, e, l) => e == null
    ? `From age ${age} to 90: at today's saving, work becomes optional only after 75.`
    : `From age ${age} to 90: work could become optional between ${e} and ${l == null ? "after 75" : l}.`;

  VIEWS.sixty = () => {
    const sx = S.sixty, st = S.stepUp, r = st ? sx.sixty_b : sx.sixty_a;
    const e = st ? sx.freedom_step_up_earliest : sx.freedom_earliest, l = st ? sx.freedom_step_up_latest : sx.freedom_latest;
    const freedom = e == null ? "75+" : e === l ? String(e) : `${e} to ${ageText(l)}`;
    const freedomNote = e == null ? "Even if markets do well, it's after 75 at today's saving." : e === l ? "Good or poor markets give the same age." : `${e} if markets do well; ${l == null ? "after 75" : l} if they do poorly.`;
    const stopAge = sx.stop_age || Number(S.a.stop);
    const gap = sx.gap_today > 0 && sx.extra_monthly > 0 && !st
      ? `<p class="gapline">To make work optional at ${esc(stopAge)}, you'd need to save about <b>${words(sx.extra_monthly >= 1e5 ? sx.extra_monthly : Math.round(sx.extra_monthly / 1000) * 1000)} more a month</b>. That's a planning fact, not a verdict: ${esc(firstName)} can walk you through the choices.</p>` : "";
    const done = (k) => (k ? " done" : "");
    return `<section class="screen result">
      ${top(true)}
      <div class="result-head"><h1>${S.sample ? esc(S.sample.split(" ")[0]) + "'s Sixty" : "Your Sixty"}</h1>
      ${S.sampleQ ? `<p class="soft small" data-css="margin-top:6px">A sample person. Their question: "${esc(S.sampleQ)}"</p>` : ""}</div>
      ${strip(sx, st)}
      <div class="figure"><div class="k">Work becomes optional at</div><div class="v">${esc(freedom)}</div>
        <div class="n">${esc(freedomNote)} Your goal: ${esc(stopAge)}.</div></div>
      <div class="figure"><div class="k">At 60 you'd have, in today's money</div>
        <div class="v">${amt(r.low)} <small>to</small> ${amt(r.high)}</div></div>
      <div class="switch"><span id="su-l"><b>Raise my saving 10% a year</b><br><span class="soft small">As your pay grows</span></span>
        <button class="toggle" type="button" role="switch" aria-checked="${st}" aria-labelledby="su-l" id="stepup"></button></div>
      ${gap}
      <button class="link" type="button" id="how">How is this worked out?</button>
      <p class="caveat">${esc(sx.caveat)}</p>
      <div class="next"><h2>What next</h2>
        <button class="go${done(S.asked.length)}" type="button" data-to="ask"><div><b>Ask your own question</b><span>SIPs, cover, inflation, when to stop. Answers use your numbers</span></div>${ICON.go}</button>
        <button class="go${done(S.check)}" type="button" data-to="check"><div><b>${esc(BOOT.check_name)}</b><span>Cash, EMIs and cover in about 2 minutes</span></div>${ICON.go}</button>
        <button class="go${done(S.coachDone)}" type="button" data-to="coach"><div><b>Help ${esc(firstName)} prepare</b><span>Up to three short questions, all skippable</span></div>${ICON.go}</button>
      </div>
      <button class="link small soft" type="button" id="forget">Delete my answers</button>
    </section>
    ${bar(S.booked ? `<button class="btn line" type="button" data-to="booked">Your call with ${esc(firstName)}</button>` : `<button class="btn" type="button" data-to="book">Book a free call with ${esc(firstName)}</button>`)}`;
  };
  AFTER.sixty = () => {
    const strip0 = $(".strip");
    if (sessionStorage.getItem(KEY + ":drawn")) strip0.classList.remove("draw"); else sessionStorage.setItem(KEY + ":drawn", "1");
    $("#stepup").onclick = () => {
      S.stepUp = !S.stepUp; save();
      const html = VIEWS.sixty(); const tmp = document.createElement("div"); tmp.innerHTML = html; applyCss(tmp);
      // move only what changed, so the band slides instead of the page redrawing
      const nb = tmp.querySelector(".band"), ob = $(".band");
      if (nb && ob) { ob.className = nb.className; ob.style.left = nb.style.left; ob.style.width = nb.style.width; } else { $(".track").outerHTML = tmp.querySelector(".track").outerHTML; }
      const nc = tmp.querySelector(".cap"), oc = $(".cap");
      if (nc && oc) { oc.style.left = nc.style.left; oc.textContent = nc.textContent; }
      $(".strip").setAttribute("aria-label", tmp.querySelector(".strip").getAttribute("aria-label"));
      $$(".figure .v").forEach((el, i) => (el.innerHTML = tmp.querySelectorAll(".figure .v")[i].innerHTML));
      $$(".figure .n").forEach((el, i) => (el.innerHTML = tmp.querySelectorAll(".figure .n")[i]?.innerHTML ?? ""));
      $(".gapline")?.remove(); const ng = tmp.querySelector(".gapline"); if (ng) $(".switch").after(ng);
      $("#stepup").setAttribute("aria-checked", String(S.stepUp));
      say(tmp.querySelector(".strip").getAttribute("aria-label"));
    };
    $("#how").onclick = async () => {
      openSheet("How this is worked out", '<p class="soft">Loading…</p>');
      try {
        const ids = [S.sixty.sixty_a.calc_id, "FREEDOM", S.stepUp ? S.sixty.sixty_b.calc_id : null].filter(Boolean);
        const parts = await Promise.all(ids.map((id) => api("/explain/" + id)));
        fillSheet("How this is worked out", parts.map((p) => `<p>${esc(p.text)}</p>`).join("") + `<p class="soft small">${esc(S.sixty.caveat)}</p>`);
      } catch (e) { fillSheet("How this is worked out", `<p>${esc(e.message)}</p>`); }
    };
    $$("[data-to]").forEach((b) => (b.onclick = () => go(b.dataset.to)));
    $("#forget").onclick = () => openSheet("Delete your answers?", `<p>This removes your answers and anything you asked from ${esc(firstName)}'s list. It can't be undone.</p>
      <div class="bar-in" data-css="margin-top:16px"><button class="btn" type="button" id="del-yes">Delete my answers</button><button class="btn quiet" type="button" id="del-no">Keep them</button></div>`, (panel) => {
      $("#del-no", panel).onclick = closeSheet;
      $("#del-yes", panel).onclick = async () => {
        try { if (S.sid) await api("/sessions/" + S.sid, { method: "DELETE" }); } catch (e) { if (e.status !== 404) return oops(panel, e); }
        closeSheet(); sessionStorage.removeItem(KEY + ":drawn"); S = fresh(); save(); go("welcome", {}, { replace: true }); say("Your answers are deleted.");
      };
    });
  };

  // ---------- ask your own question ----------
  VIEWS.ask = () => {
    const last = S.asked[S.asked.length - 1];
    const left = BOOT.max_questions - S.asked.length;
    const ans = last ? answerHtml(last) : "";
    const askedTopics = new Set(S.asked.map((x) => x.topic).filter(Boolean));
    const open = BOOT.topics.filter((t) => !askedTopics.has(t.id));
    const first = open.slice(0, 4), rest = open.slice(4);
    const earlier = S.asked.slice(0, -1).reverse();
    return `<section class="screen">
      ${top(true)}
      <h1>${last ? "Your answer" : "What would you like to know?"}</h1>
      ${ans}
      <div class="ask-box">
        ${open.length ? `<h2 class="minor">${last ? "Other common questions" : "Common questions"}</h2>` : ""}
        <div class="chips">${first.map((t) => `<button class="chip" type="button" data-topic="${esc(t.id)}">${esc(t.title)}</button>`).join("")}
          ${rest.length ? `<button class="chip more" type="button" id="more-topics" aria-expanded="false">${rest.length} more</button>` : ""}</div>
        <div class="chips" id="rest-topics" hidden>${rest.map((t) => `<button class="chip" type="button" data-topic="${esc(t.id)}">${esc(t.title)}</button>`).join("")}</div>
        <div class="field"><label class="sr" for="qtext">Or type your own question</label>
          <textarea class="big" id="qtext" maxlength="500" rows="3" placeholder="Or type your own, like: should I prepay my home loan?" enterkeyhint="send" ${left > 0 ? "" : "disabled"}></textarea></div>
        ${earlier.length ? `<details class="earlier"><summary>Earlier answers (${earlier.length})</summary>${earlier.map(answerHtml).join("")}</details>` : ""}
        <p class="soft small count">${left > 0 ? `${left} question${left === 1 ? "" : "s"} left here. ${esc(firstName)} checks every answer before anything is sent.` : `That's the limit here. ${esc(firstName)} can take the rest on a call.`}</p>
      </div>
    </section>
    ${bar(`<button class="btn" type="button" id="send" data-busy="Finding your answer" ${left > 0 ? "" : "disabled"}>Ask</button>`, true)}`;
  };
  function answerHtml(x) {
    const part = (cls, title, p) => p ? `<div class="part ${cls}"><h3>${title}</h3><p>${esc(p.text)}</p>${p.cites?.length ? `<details class="src"><summary>Based on ${p.cites.length} checked source${p.cites.length > 1 ? "s" : ""}</summary>${esc(p.cites.join(", "))}</details>` : ""}</div>` : "";
    return `<p class="you-asked">"${esc(x.q)}"</p><div class="answer">
      ${part("", "In general", x.r.general)}${part("yours", "For you", x.r.yours)}${part("host", `Worth asking ${esc(firstName)}`, x.r.adviser)}</div>`;
  }
  AFTER.ask = () => {
    const send = async (text, hint) => {
      const btn = $("#send"); if (!text || text.trim().length < 2) { $("#qtext").focus(); return; }
      busy(btn, true); $$("[data-topic]").forEach((c) => (c.disabled = true));
      try {
        const r = await api(`/sessions/${S.sid}/question`, { method: "POST", body: { text: text.trim(), topic_hint: hint || null } });
        S.asked.push({ q: text.trim(), r, topic: hint || null }); save(); buzz(); paint(); say("Answer ready.");
      } catch (e) { busy(btn, false); $$("[data-topic]").forEach((c) => (c.disabled = false)); oops($(".ask-box"), e, () => send(text, hint)); }
    };
    $$("[data-topic]").forEach((c) => (c.onclick = () => send(c.textContent, c.dataset.topic)));
    $("#more-topics")?.addEventListener("click", (e) => { $("#rest-topics").hidden = false; e.currentTarget.remove(); $("#rest-topics .chip")?.focus(); });
    $("#send").onclick = () => send($("#qtext").value);
    $("#qtext").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#send").click(); } });
  };

  // ---------- help the host prepare (discovery coach) ----------
  VIEWS.coach = () => `<section class="screen">${top(true)}<h1>Help ${esc(firstName)} prepare</h1><div id="coach"><p class="soft" data-css="margin-top:14px">Loading the first question…</p></div></section>
    ${bar(`<button class="btn" type="button" id="cnext" data-busy="Saving" disabled>Next</button><button class="btn quiet" type="button" id="cskip">Skip this one</button>`, true)}`;
  AFTER.coach = () => {
    let cur = null;
    const show = (q) => {
      cur = q;
      if (q.done) {
        S.coachDone = true; save();
        $("#coach").innerHTML = `<p class="coachq">Thank you. ${esc(firstName)} will read this before you talk.</p>`;
        $(".bar-in").innerHTML = `<button class="btn" type="button" id="cback">Back to your Sixty</button>`;
        $("#cback").onclick = () => go("sixty");
        return;
      }
      $("#coach").innerHTML = `<p class="soft small" data-css="margin-top:14px">Question ${q.turn} of ${q.max_turns}</p>
        ${q.reflect ? `<p class="reflect">${esc(q.reflect)}</p>` : ""}
        <p class="coachq" id="cq">${esc(q.text)}</p>
        <div class="field"><textarea class="big" id="ctext" maxlength="400" rows="3" aria-labelledby="cq" placeholder="A sentence or two is plenty"></textarea></div>`;
      const t = $("#ctext"), nb = $("#cnext");
      nb.disabled = true; t.addEventListener("input", () => (nb.disabled = t.value.trim().length < 2)); t.focus();
      $("#cskip").hidden = !q.skippable;
    };
    const post = async (body, btn) => {
      busy(btn, true);
      try { show(await api(`/sessions/${S.sid}/discovery`, { method: "POST", body })); busy(btn, false); $("#cnext") && ($("#cnext").disabled = true); }
      catch (e) { busy(btn, false); oops($(".screen"), e, () => post(body, btn)); }
    };
    $("#cnext").onclick = () => post({ question_id: cur.question_id, answer: $("#ctext").value.trim() }, $("#cnext"));
    $("#cskip").onclick = () => post({ question_id: cur.question_id, skip: true }, $("#cskip"));
    api(`/sessions/${S.sid}/next-question`).then(show).catch((e) => oops($("#coach"), e, () => paint()));
  };

  // ---------- money check ----------
  const money = (id, label, sub, ph) => `<div><label for="${id}">${label}</label>${sub ? `<span class="sub">${sub}</span>` : ""}<input class="big mid" id="${id}" type="text" inputmode="text" maxlength="40" autocomplete="off" placeholder="${ph}"></div>`;
  const seg = (name, label, opts, val) => `<div><span class="label" id="${name}-l">${label}</span><div class="${opts.length > 3 ? "chips tight" : "seg"}" role="group" aria-labelledby="${name}-l">${opts.map(([v, t]) => `<button type="button" class="${opts.length > 3 ? "chip" : ""}" data-seg="${name}" data-v="${v}" aria-pressed="${v === val}">${t}</button>`).join("")}</div></div>`;
  const MC_STEPS = [
    { title: "Cash and EMIs", html: () => `
        ${money("liquid_cash", "Cash you can reach in a week", "Savings account, FDs and liquid funds", "2 lakh")}
        ${money("emis", "EMIs a month", "Home, car and personal loans together", "0")}
        ${money("monthly_income", "Take-home pay a month", "After tax and deductions", "1.2 lakh")}
        ${seg("income_type", "Your income is", [["salaried", "Salary"], ["variable", "Variable"], ["self_employed", "Own work"]], S.mc.income_type || "salaried")}` },
    { title: "Cover", html: () => `
        ${money("term_cover", "Term life cover", "Pure term plans only, not endowment or ULIP", "0")}
        ${money("health_own", "Health cover you bought yourself", "", "0")}
        ${money("health_employer", "Health cover from work", "", "5 lakh")}
        ${money("loans_outstanding", "Loans still to repay", "So cover can include them", "0")}` },
    { title: "Family", html: () => `
        <div><span class="label" id="dep-l">People who depend on your income</span><div class="stepper" role="group" aria-labelledby="dep-l"><button type="button" data-step="-1" aria-label="One less">−</button><output id="dependants" aria-live="polite">${S.mc.dependants || 0}</output><button type="button" data-step="1" aria-label="One more">+</button></div></div>
        ${seg("household", "At home", [["single", "Just me"], ["dual_income", "Two earners"], ["sole_earner", "I earn alone"], ["single_parent", "Single parent"]], S.mc.household || null)}
        <div><label for="city">City</label><input class="big mid" id="city" type="text" maxlength="40" autocomplete="address-level2" placeholder="Pune"></div>
        <details class="more-details"><summary>A few more details, if you have them</summary><div class="row2">
          <div><label for="youngest_dependant_age">Age of your youngest child</label><input class="big mid" id="youngest_dependant_age" type="text" inputmode="numeric" maxlength="2" placeholder="6"></div>
          ${money("spouse_income", "Your spouse's take-home pay", "", "0")}
          ${money("retirement_savings", "Of your savings, how much is EPF, PPF or NPS", "", "3 lakh")}
          ${money("child_costs", "Of your spending, how much is for children", "Fees, tuition, activities", "10k")}
          <label class="consent"><input type="checkbox" id="nri_returned"${S.mc.nri_returned ? " checked" : ""}><span>I moved back to India from abroad in the last few years</span></label>
        </div></details>` },
  ];
  const MC_TEXT = ["liquid_cash", "emis", "monthly_income", "term_cover", "health_own", "health_employer", "loans_outstanding", "city", "youngest_dependant_age", "spouse_income", "retirement_savings", "child_costs"];
  VIEWS.check = () => {
    if (S.check) return checkResult();
    S.mc = S.mc || { step: 0 };
    const st = S.mc.step, step = MC_STEPS[st], last = st === MC_STEPS.length - 1;
    const steps = `<div class="steps" aria-label="Step ${st + 1} of 3">${MC_STEPS.map((_, i) => `<i class="${i <= st ? "on" : ""}"></i>`).join("")}</div>`;
    return `<section class="screen mc">${top(true, steps)}<h1>${esc(step.title)}</h1>
      <p class="soft lede">${st === 0 ? `${esc(BOOT.check_name)}, step 1 of 3. Every field is optional; Hello60 assumes the careful case for anything you leave out.` : `Step ${st + 1} of 3. Skip anything you don't know.`}</p>
      <div class="row2">${step.html()}</div>
    </section>${bar(`<button class="btn" type="button" id="mcgo" data-busy="Checking">${last ? "See my check" : "Next"}</button>`, true)}`;
  };
  function checkResult() {
    const groups = [["keep", BOOT.lists.keep], ["review", BOOT.lists.review], ["ask", BOOT.lists.ask]];
    return `<section class="screen">${top(true)}<h1>${esc(BOOT.check_name)}</h1>
      ${groups.map(([k, title]) => { const items = S.check.filter((i) => i.list === k); return items.length ? `<div class="list ${k}"><h3><i aria-hidden="true"></i>${esc(title)}</h3><ul>${items.map((i) => `<li>${esc(i.text)}</li>`).join("")}</ul></div>` : ""; }).join("")}
      <p class="soft small" data-css="margin-top:20px">${esc(firstName)} sees this list before your call and checks every point.</p>
      <button class="link" type="button" id="redo">Change my answers</button>
    </section>${bar(S.booked ? `<button class="btn line" type="button" data-to="sixty">Back to your Sixty</button>` : `<button class="btn" type="button" data-to="book">Talk it through with ${esc(firstName)}</button>`)}`;
  }
  AFTER.check = () => {
    if (S.check) { $("#redo").onclick = () => { S.check = null; S.mc = { ...S.mc, step: 0 }; save(); paint(); }; $$("[data-to]").forEach((b) => (b.onclick = () => go(b.dataset.to))); return; }
    const mc = S.mc;
    MC_TEXT.forEach((id) => { const el = $("#" + id); if (el) { el.value = mc[id] || ""; el.addEventListener("input", () => { mc[id] = el.value; save(); }); } });
    $$("[data-seg]").forEach((b) => (b.onclick = () => {
      const name = b.dataset.seg, on = b.getAttribute("aria-pressed") !== "true" || name === "income_type";
      $$(`[data-seg="${name}"]`).forEach((x) => x.setAttribute("aria-pressed", "false"));
      if (on) { b.setAttribute("aria-pressed", "true"); mc[name] = b.dataset.v; } else delete mc[name];
      save();
    }));
    $$("[data-step]").forEach((b) => (b.onclick = () => { mc.dependants = Math.max(0, Math.min(10, (mc.dependants || 0) + Number(b.dataset.step))); $("#dependants").textContent = mc.dependants; save(); }));
    $("#nri_returned")?.addEventListener("change", (e) => { mc.nri_returned = e.target.checked; save(); });
    $("#mcgo").onclick = async () => {
      if (mc.step < MC_STEPS.length - 1) { mc.step += 1; save(); return go("check"); }
      const btn = $("#mcgo"), body = { dependants: mc.dependants || 0, income_type: mc.income_type || "salaried", nri_returned: !!mc.nri_returned };
      for (const id of MC_TEXT) { const v = String(mc[id] || "").trim(); if (v) body[id] = id === "youngest_dependant_age" ? Number(v) : v; }
      if (mc.household) body.household = mc.household;
      busy(btn, true);
      try { const r = await api(`/sessions/${S.sid}/second-look`, { method: "POST", body }); S.check = r.items; save(); buzz(); go("check", {}, { replace: true }); say("Your check is ready."); }
      catch (e) { busy(btn, false); oops($(".screen"), e, () => btn.click()); }
    };
  };

  // ---------- book a call ----------
  const fmtDay = (d) => new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: "Asia/Kolkata" }).format(d);
  const fmtDate = (d) => new Intl.DateTimeFormat("en-IN", { day: "numeric", timeZone: "Asia/Kolkata" }).format(d);
  const fmtMon = (d) => new Intl.DateTimeFormat("en-IN", { month: "short", timeZone: "Asia/Kolkata" }).format(d);
  const fmtTime = (d) => new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" }).format(d).replace(" ", " ").toUpperCase();
  const fmtFull = (d) => new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "Asia/Kolkata" }).format(d) + ", " + fmtTime(d);
  const dayKey = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(d);
  const initials = BOOT.host.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  VIEWS.book = () => `<section class="screen">${top(true)}<h1>Book a free call with ${esc(firstName)}</h1>
    <div class="host-card"><span class="mono" aria-hidden="true">${esc(initials)}</span><div><b>${esc(BOOT.host)}</b><span>${esc(BOOT.host_label)}</span></div></div>
    <p class="soft">${esc(firstName)} reads your answers before you talk, so the call starts where you are. No forms on the call.</p>
    <div id="slots"><p class="soft" data-css="margin-top:18px">Finding free times…</p></div>
    <div class="form">
      ${seg("mode", "How would you like to meet?", [["call", "Phone"], ["video", "Video"], ["in_person", "In person"]], "call")}
      <div><label for="name">Your name</label><input class="big mid" id="name" type="text" maxlength="80" autocomplete="name" enterkeyhint="next"></div>
      <div><label for="email">Email, for the confirmation</label><input class="big mid" id="email" type="email" maxlength="120" autocomplete="email" inputmode="email" enterkeyhint="done"></div>
      <label class="consent"><input type="checkbox" id="consent"><span>${esc(BOOT.consent)}</span></label>
    </div>
    <button class="link" type="button" id="emailonly">Not ready to talk? Just email me my numbers</button>
  </section>${bar(`<button class="btn" type="button" id="bookgo" data-busy="Booking" disabled>Pick a time</button>`, true)}`;
  AFTER.book = () => {
    let picked = null, mode = "call", days = [];
    const update = () => {
      const ok = picked && $("#name").value.trim() && /.+@.+\..+/.test($("#email").value.trim()) && $("#consent").checked;
      const b = $("#bookgo"); b.disabled = !ok;
      b.textContent = !picked ? "Pick a time" : ok ? `Book ${fmtDay(new Date(picked))} ${fmtTime(new Date(picked))}` : "Add your details to book";
    };
    $$("[data-seg=mode]").forEach((b) => (b.onclick = () => { mode = b.dataset.v; $$("[data-seg=mode]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); }));
    ["name", "email", "consent"].forEach((id) => $("#" + id).addEventListener("input", update));
    $("#consent").addEventListener("change", update);
    const drawTimes = (key) => {
      const d = days.find((x) => x.key === key);
      $$(".day").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.day === key)));
      $("#times").innerHTML = d.slots.map((s) => `<button class="chip" type="button" data-slot="${esc(s)}" aria-pressed="${s === picked}">${fmtTime(new Date(s))}</button>`).join("");
      $$("[data-slot]").forEach((b) => (b.onclick = () => { picked = b.dataset.slot; $$("[data-slot]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); update(); }));
    };
    const loadSlots = async () => {
      try {
        const r = await api("/slots");
        const map = new Map();
        r.slots.forEach((s) => { const k = dayKey(new Date(s)); if (!map.has(k)) map.set(k, []); map.get(k).push(s); });
        days = [...map].map(([key, slots]) => ({ key, slots, d: new Date(slots[0]) }));
        if (!days.length) { $("#slots").innerHTML = `<p data-css="margin-top:18px">No free times this week. Use "email me my numbers" below and ${esc(firstName)} will write to you.</p>`; return; }
        $("#slots").innerHTML = `<div class="days" role="group" aria-label="Day">${days.map((x) => `<button class="day" type="button" data-day="${x.key}"><small>${fmtDay(x.d)}</small><b>${fmtDate(x.d)}</b><small>${fmtMon(x.d)}</small></button>`).join("")}</div>
          <div class="times" id="times" role="group" aria-label="Time, India time"></div><p class="soft small" data-css="margin-top:8px">Times are India time, ${r.slot_minutes} minutes each.</p>`;
        $$(".day").forEach((b) => (b.onclick = () => drawTimes(b.dataset.day)));
        drawTimes(days[0].key);
      } catch (e) { $("#slots").innerHTML = ""; oops($("#slots"), e, loadSlots); }
    };
    loadSlots();
    $("#bookgo").onclick = async () => {
      const btn = $("#bookgo"); busy(btn, true);
      try {
        await api(`/sessions/${S.sid}/booking`, { method: "POST", body: { slot_iso: picked, mode, name: $("#name").value.trim(), email: $("#email").value.trim(), consent: true } });
        S.booked = { slot: picked, mode }; save(); buzz(); go("booked");
      } catch (e) {
        busy(btn, false);
        if (e.status === 409) { picked = null; update(); loadSlots(); }
        oops($(".form"), e);
      }
    };
    $("#emailonly").onclick = () => openSheet("Email me my numbers", `<p>Your Sixty and anything you asked, checked by ${esc(firstName)}, sent to your inbox. No call needed.</p>
      <div class="form" data-css="margin-top:8px"><div><label for="eo-email">Email</label><input class="big mid" id="eo-email" type="email" autocomplete="email" inputmode="email"></div>
      <label class="consent"><input type="checkbox" id="eo-consent"><span>${esc(BOOT.consent)}</span></label>
      <button class="btn" type="button" id="eo-go" data-busy="Saving">Email me</button></div>`, (panel) => {
      $("#eo-go", panel).onclick = async () => {
        const btn = $("#eo-go", panel), email = $("#eo-email", panel).value.trim();
        if (!$("#eo-consent", panel).checked) return oops(panel, new Error("Please tick the box so we can email you."));
        busy(btn, true);
        try { await api(`/sessions/${S.sid}/email`, { method: "POST", body: { email, consent: true } }); S.emailed = true; save();
          fillSheet("You're on the list", `<p>${esc(firstName)} will check your numbers and email them to ${esc(email)}.</p><button class="btn" type="button" id="eo-done">Done</button>`);
          $("#eo-done", sheet).onclick = closeSheet;
        } catch (e) { busy(btn, false); oops(panel, e); }
      };
    });
  };
  VIEWS.booked = () => {
    const d = new Date(S.booked.slot), how = { call: "Phone call", video: "Video call", in_person: "In person" }[S.booked.mode];
    return `<section class="screen booked">${top(false)}
      <h1>You're booked</h1>
      <p class="when">${esc(fmtFull(d))}</p>
      <p>${esc(how)} with ${esc(BOOT.host)}. A confirmation is on its way to your inbox.</p>
      <h2 data-css="margin-top:28px">What happens next</h2>
      <dl class="rows">
        <div class="row"><div><dt>Before the call</dt><dd data-css="font-size:17px;font-weight:480;line-height:24px">${esc(firstName)} reads your answers and checks every number.</dd></div></div>
        <div class="row"><div><dt>On the call</dt><dd data-css="font-size:17px;font-weight:480;line-height:24px">You talk through your Sixty and what you asked. No forms to fill.</dd></div></div>
        <div class="row"><div><dt>After</dt><dd data-css="font-size:17px;font-weight:480;line-height:24px">Nothing changes unless you decide it should.</dd></div></div>
      </dl>
    </section>${bar(`<a class="btn" href="/sessions/${encodeURIComponent(S.sid)}/booking.ics" download="hello60-call.ics">Add to calendar</a><button class="btn quiet" type="button" data-to="sixty">Back to your Sixty</button>`)}`;
  };
  AFTER.booked = () => $$("[data-to]").forEach((b) => (b.onclick = () => go(b.dataset.to)));

  // ---------- bottom sheet ----------
  let lastFocus = null;
  function openSheet(title, html, wire) {
    lastFocus = document.activeElement;
    sheet.innerHTML = `<div class="panel"><div class="grab" aria-hidden="true"></div><h2 id="sheet-title">${esc(title)}</h2><div class="sheet-body">${html}</div>
      <button class="btn quiet" type="button" data-close>Close</button></div>`;
    sheet.hidden = false; document.body.style.overflow = "hidden";
    sheet.querySelector("[data-close]").onclick = closeSheet;
    sheet.onclick = (e) => { if (e.target === sheet) closeSheet(); };
    if (wire) wire(sheet.querySelector(".panel"));
    (sheet.querySelector("input, button:not([data-close])") || sheet.querySelector("[data-close]")).focus();
  }
  function fillSheet(title, html) { if (sheet.hidden) return openSheet(title, html); sheet.querySelector("#sheet-title").textContent = title; sheet.querySelector(".sheet-body").innerHTML = html; }
  function closeSheet() { sheet.hidden = true; sheet.innerHTML = ""; document.body.style.overflow = ""; lastFocus?.focus?.(); }
  document.addEventListener("keydown", (e) => {
    if (sheet.hidden) return;
    if (e.key === "Escape") closeSheet();
    if (e.key === "Tab") { // keep focus inside the sheet
      const f = [...sheet.querySelectorAll("button, input, a[href], textarea, summary")].filter((x) => !x.disabled);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });

  // ---------- start ----------
  if (!S.sid && S.view !== "welcome" && S.view !== "q") S.view = "welcome";
  if (S.view === "sixty" && !S.sixty) S.view = S.readback ? "readback" : "welcome";
  if (["ask", "coach", "check", "book", "booked"].includes(S.view) && !S.sixty) S.view = "welcome";
  history.replaceState({ view: S.view, q: S.q }, "");
  paint();
})();
