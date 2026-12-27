/* Hello60: reading amounts and ages from what people type. Shared by the chat (app.js) and the node tests. */
(function (root) {
  "use strict";
  const UNIT = { k: 1e3, thousand: 1e3, hazar: 1e3, hazaar: 1e3, l: 1e5, lac: 1e5, lakh: 1e5, cr: 1e7, crore: 1e7, lpa: 1e5 };
  const SPOKEN = { dedh: 1.5, dhai: 2.5, sava: 1.25 };
  const ZERO = /^(0|zero|nil|none|nothing( yet| so far)?|no( savings| emis?| cover)?|nahi|nahin|kuch nahi|not yet|abhi nahi)[.!]?$/i;
  const QUESTIONY = /\?|^(what|how|why|should|is|are|can|will|when|which|do|does|kya|kaise)\b/i;
  const unitKey = (u) => { if (!u) return null; u = u.toLowerCase(); if (UNIT[u]) return u; const s = u.replace(/s$/, ""); return UNIT[s] ? s : null; };
  /** Find an amount in free text: {text for the server, value, sure, period} or null. */
  function readMoney(raw) {
    const t = String(raw || "").toLowerCase().replace(/,/g, "").replace(/₹|rs\.?|inr|rupees?/g, " ").trim();
    const period = /\b(year|yearly|annual|annually|per annum|pa|lpa|ctc|package|salary per year)\b/.test(t) ? "year" : /\b(month|monthly|pm|mahina|mahine)\b/.test(t) ? "month" : null;
    if (ZERO.test(t)) return { text: "0", value: 0, sure: true, period };
    let m = t.match(/\b(dedh|dhai|sava)\s*(k|thousands?|hazaa?r|lakhs?|lacs?|l|crores?|cr)\b/);
    if (m) { const u = unitKey(m[2]); return { text: `${SPOKEN[m[1]]} ${u === "k" ? "thousand" : u}`, value: SPOKEN[m[1]] * UNIT[u], sure: true, period }; }
    // A range ("20-25k", "40 to 50 thousand"): take the middle and say so
    const rg = t.match(/(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*(k|thousands?|hazaa?r|lakhs?|lacs?|l|crores?|cr|lpa)?\b/);
    if (rg && unitKey(rg[3])) {
      const u = unitKey(rg[3]), mid = (parseFloat(rg[1]) + parseFloat(rg[2])) / 2;
      const unitText = { k: "thousand", hazar: "thousand", hazaar: "thousand", l: "lakh", lac: "lakh", lpa: "lakh", cr: "crore" }[u] || u;
      return { text: `${mid} ${unitText}`, value: mid * UNIT[u], sure: true, period: u === "lpa" ? "year" : period, range: true };
    }
    // Several numbers ("2 kids, we spend 40k"): prefer one with a unit, else the largest.
    const all = [...t.matchAll(/(\d+(?:\.\d+)?)\s*(k|thousands?|hazaa?r|lakhs?|lacs?|l|crores?|cr|lpa)?\b/g)];
    if (!all.length) return null;
    m = all.find((x) => unitKey(x[2])) || all.reduce((a, b) => (parseFloat(b[1]) > parseFloat(a[1]) ? b : a));
    const num = parseFloat(m[1]), u = unitKey(m[2]);
    if (!u && num > 0 && num < 1000) return { text: m[1], value: num, sure: false, period };
    const unitText = { k: "thousand", hazar: "thousand", hazaar: "thousand", l: "lakh", lac: "lakh", lpa: "lakh", cr: "crore" }[u] || u;
    return { text: u ? `${m[1]} ${unitText}` : m[1], value: num * (u ? UNIT[u] : 1), sure: true, period: u === "lpa" ? "year" : period };
  }
  const readAge = (raw) => { const m = String(raw).match(/(?<!\d)(\d{2})(?!\d)/); return m ? Number(m[1]) : null; };

  const api = { readMoney, readAge, QUESTIONY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Hello60Parse = api;
})(typeof window !== "undefined" ? window : globalThis);
