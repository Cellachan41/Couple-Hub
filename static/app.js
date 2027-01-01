"use strict";
/* Couple Hub screens. No libraries: h() builds elements, render() redraws the current page. */

let S = null;                         // latest state from the server
const ui = { page: location.hash.slice(1) || "overview", chart: "bars", sort: "score", desc: true, find: "", type: "all", month: null, who: "all", bankTab: "ratings", rateKind: "all", rateTerm: "", rateAmount: "", rateBest: true, ratePromo: true, rateSafe: false, rateUK: false, rateMajor: false, rateFree: false, rateSort: "rate", rateUp: false };
try { ui.chart = localStorage.chart || "bars"; } catch { /* private browsing */ }

// ---- small helpers
const $ = s => document.querySelector(s);
function h(tag, attrs, ...kids) {
  const svg = ["svg", "path", "text", "circle", "polyline"].includes(tag);
  const el = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "card") { el.card = v; el.dataset.tip = ""; }      // a function that builds a fuller tooltip
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (["value", "checked", "disabled", "selected"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : ["placeholder", "aria-label", "data-tip", "label", "title"].includes(k) ? tr(v) : v);
  }
  for (const kid of kids.flat(9)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : tr(String(kid)));
  return el;
}
const gbp = (n, dp = 0) => (n < 0 ? "−£" : "£") + Math.abs(n || 0).toLocaleString("en-GB", { maximumFractionDigits: dp, minimumFractionDigits: dp });
const short = n => n >= 1e6 ? "£" + (n / 1e6).toFixed(2).replace(/\.?0+$/, "") + "m" : n >= 1000 ? "£" + Math.round(n / 1000) + "k" : gbp(n);
const parse = s => new Date(s + "T12:00:00");
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const nice = (s, year = true) => s ? parse(s).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year && { year: "numeric" }) }) : "";
const amountOf = v => { const n = parseFloat(String(v).replace(/[£,\s]/g, "")); return isFinite(n) ? n : 0; };
const bank = id => S.banks[id] || { name: id, brands: [], result: { parts: {} } };
const person = o => o === "a" ? S.settings.name_a : o === "b" ? S.settings.name_b : o === "joint" ? "Joint" : "Both";
const http = u => /^https?:\/\//i.test(u || "") ? u : null;
const link = (u, t) => http(u) ? h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, t) : t;

// red (1) -> yellow (5.5) -> green (10)
function colour(s) {
  if (s == null) return "var(--hover)";
  const t = Math.max(0, Math.min(1, (s - 1) / 9));
  return t < .5 ? `oklch(${.72 + .24 * t} .165 ${25 + 134 * t})` : `oklch(${.84 - .2 * (t - .5)} .165 ${92 + 112 * (t - .5)})`;
}
const chip = (s, tip) => h("span", { class: "score" + (s == null ? " none" : ""), style: { background: colour(s) }, "data-tip": tip },
  s == null ? "No score" : s.toFixed(1));

let toastTimer;
function toast(msg) { $("#toast").textContent = tr(msg); clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").textContent = "", 5000); }

async function api(method, path, body) {
  const res = await fetch("/api/" + path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({ error: "The app sent an unexpected reply" }));
  if (res.status === 401) { loginPage(); throw new Error("signed out"); }
  if (!res.ok) throw new Error(data.error || "Something went wrong");
  return data;
}
async function act(fn, done) {      // run something, reload, and report any problem in plain words
  try { const r = await fn(); await load(); if (done) toast(done); return r ?? true; }
  catch (e) { if (e.message !== "signed out") toast(e instanceof TypeError ? "Can't reach the app. Is it still running?" : e.message); return false; }
}
async function load() { S = await api("GET", "state"); render(); }
const go = p => { ui.page = p; location.hash = p; render(); window.scrollTo(0, 0); };
const seg = (options, value, pick, label) => h("div", { class: "seg", role: "group", "aria-label": label },
  options.map(([v, t]) => h("button", { type: "button", "aria-pressed": String(v === value), onclick: () => pick(v) }, t)));
const select = (options, value, attrs) => h("select", attrs, options.map(([v, t]) => h("option", { value: v, selected: v === value }, t)));
const field = (label, input, hint) => h("label", { class: "f" }, label, input, hint && h("span", { class: "hint" }, hint));
const group = (label, input, hint) => h("div", { class: "f" }, h("span", {}, label), input, hint && h("span", { class: "hint" }, hint));   // like field(), for controls with several parts

/* A date button that opens a small calendar. Years come from a short list, so a slip can't give the year 72. */
function dateBox({ name, value = "", label, past = false, blank = true }) {
  const now = +S.today.slice(0, 4), years = past ? [now - 10, now + 1] : [now, now + 10];
  const input = h("input", { type: "hidden", name, value: value || "" }), text = h("span", {});
  const pop = h("div", { class: "datepop", popover: "auto", role: "dialog", "aria-label": label });
  const button = h("button", { type: "button", class: "datebtn", "aria-haspopup": "dialog", onclick: () => pop.showPopover() }, text);
  let shown;
  const say = () => { const v = input.value; text.textContent = tr(v ? parse(v).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" }) : "Choose a date"); button.classList.toggle("empty", !v); button.setAttribute("aria-label", `${label}: ${text.textContent}`); };
  const set = v => { input.value = v; say(); pop.hidePopover(); button.focus(); };
  const from = (n, unit) => { const d = parse(S.today); if (unit === "month") { const day = d.getDate(); d.setDate(1); d.setMonth(d.getMonth() + n); d.setDate(Math.min(day, new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate())); } else d.setDate(d.getDate() + n); return iso(d); };
  function draw(focus) {
    const [y, m] = shown.split("-").map(Number), start = new Date(y, m - 1, 1, 12); start.setDate(1 - (start.getDay() + 6) % 7);
    const jump = (yy, mm) => { const d = new Date(yy, mm - 1, 1, 12); if (d.getFullYear() >= years[0] && d.getFullYear() <= years[1]) { shown = iso(d).slice(0, 7); draw(); } };
    const mark = input.value || S.today, days = [...Array(42)].map((_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return iso(d); });
    pop.replaceChildren(h("div", { class: "row", style: { "flex-wrap": "nowrap", gap: "6px" } },
      h("button", { type: "button", class: "btn", "aria-label": "Previous month", onclick: () => jump(y, m - 1) }, "‹"),
      select([...Array(12)].map((_, i) => [String(i + 1), new Date(2000, i, 1).toLocaleDateString("en-GB", { month: "long" })]), String(m), { "aria-label": "Month", onchange: e => jump(y, +e.target.value) }),
      select([...Array(years[1] - years[0] + 1)].map((_, i) => [String(years[0] + i), String(years[0] + i)]), String(y), { "aria-label": "Year", onchange: e => jump(+e.target.value, m) }),
      h("button", { type: "button", class: "btn", "aria-label": "Next month", onclick: () => jump(y, m + 1) }, "›")),
    h("div", { class: "days" }, ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map(d => h("span", { "aria-hidden": "true" }, d)), days.map(d => h("button", { type: "button", "data-day": d, class: (d.startsWith(shown) ? "" : "out") + (d === S.today ? " today" : ""), "aria-pressed": String(d === input.value), "aria-label": nice(d), onclick: () => set(d) }, +d.slice(8)))),
    h("div", { class: "row", style: { gap: "6px" } }, (past ? [["Today", 0, "day"], ["A month ago", -1, "month"]] : [["Today", 0, "day"], ["Tomorrow", 1, "day"], ["In a week", 7, "day"], ["In a month", 1, "month"]]).map(([t, n, u]) => h("button", { type: "button", class: "btn", onclick: () => set(from(n, u)) }, t)),
      blank && input.value && h("button", { type: "button", class: "btn plain", onclick: () => set("") }, "No date")));
    if (focus) (pop.querySelector(`[data-day="${mark}"]`) || pop.querySelector(".days button")).focus();
  }
  pop.addEventListener("keydown", e => {
    const at = e.target.dataset?.day, step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    if (!at || !step) return;
    e.preventDefault();
    const d = parse(at); d.setDate(d.getDate() + step);
    if (d.getFullYear() < years[0] || d.getFullYear() > years[1]) return;
    shown = iso(d).slice(0, 7); draw(); pop.querySelector(`[data-day="${iso(d)}"]`).focus();
  });
  pop.addEventListener("beforetoggle", e => {
    if (e.newState !== "open") return;
    const v = input.value, ok = v && +v.slice(0, 4) >= years[0] && +v.slice(0, 4) <= years[1];
    shown = (ok ? v : S.today).slice(0, 7); draw();
  });
  pop.addEventListener("toggle", e => {
    if (e.newState !== "open") return;
    const r = button.getBoundingClientRect();
    pop.style.left = Math.max(8, Math.min(r.left, innerWidth - pop.offsetWidth - 8)) + "px";
    pop.style.top = Math.max(8, r.bottom + 6 + pop.offsetHeight > innerHeight ? Math.min(r.top - pop.offsetHeight - 6, innerHeight - pop.offsetHeight - 8) : r.bottom + 6) + "px";
    draw(true);
  });
  say();
  return h("span", { class: "datebox" }, input, button, pop);
}
const moneyBox = attrs => h("span", { class: "money" }, h("input", { inputmode: "decimal", autocomplete: "off", ...attrs }));

function openDialog(content) {
  const d = $("#dialog");
  hideTip();
  d.replaceChildren(content);
  if (!d.open) d.showModal();
  d.scrollTop = 0;
}
const closeDialog = () => $("#dialog").close();
function formDialog(title, fields, save, { remove, wide, button = "Save" } = {}) {
  const err = h("p", { role: "alert", style: { color: "var(--bad)" }, hidden: true });
  const form = h("form", {
    onsubmit: async e => {
      e.preventDefault();
      const b = form.querySelector("button.main"); b.disabled = true; err.hidden = true;
      try { await save(Object.fromEntries(new FormData(form)), form); closeDialog(); await load(); }
      catch (x) { err.textContent = tr(x.message); err.hidden = false; }
      b.disabled = false;
    }
  }, h("h2", {}, title), fields, err, h("div", { class: "row between" },
    remove ? h("button", { type: "button", class: "btn plain danger", onclick: remove }, "Delete") : h("span"),
    h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: closeDialog }, "Cancel"), h("button", { class: "btn main" }, button))));
  openDialog(form);
  return form;
}

// ---- frame
const PAGES = [["overview", "Overview"], ["accounts", "Accounts"], ["banks", "Banks"], ["missing", "Missing info"], ["homes", "Homes & schools"], ["calendar", "Calendar"], ["todo", "To-do"], ["appearance", "Appearance"], ["settings", "Settings"]];
function render() {
  if (!S) return;
  setTimeout(() => tipFor && !tipFor.isConnected && hideTip());
  if (!PAGES.some(p => p[0] === ui.page)) ui.page = "overview";
  const open = S.todos.filter(t => !t.done).length;
  const page = { overview, accounts, banks, missing, homes, calendar, todo, appearance, settings }[ui.page]();
  document.title = tr(PAGES.find(p => p[0] === ui.page)[1]) + " · Couple Hub";
  $("#app").replaceChildren(h("div", { class: "shell" },
    h("nav", { "aria-label": "Main" }, h("div", { class: "logo" }, h("img", { src: "icon.svg", alt: "" }), "Couple Hub"),
      PAGES.map(([id, t]) => h("button", { type: "button", class: "to-" + id, "aria-current": ui.page === id ? "page" : null, onclick: () => go(id) }, id === "homes" ? h("span", {}, "Homes", h("span", { class: "not-phone" }, " & schools")) : t,
        id === "todo" && open ? h("span", { class: "count" }, open) : null)),
      h("div", { class: "foot small soft" }, langPicker(), S.progress ? `Refreshing: ${S.progress.step} ${S.progress.done}/${S.progress.total}`
        : S.refresh ? "Bank data checked " + nice(S.refresh.at.slice(0, 10), false) : "Bank data not checked yet")),
    h("main", {}, page)));
}

// ---- overview
function overview() {
  const a = S.assessment;
  if (!a.total) return [h("div", { class: "head" }, h("h1", {}, "Overview")),
    h("div", { class: "card stack" }, h("h2", {}, "Start with your accounts"),
      h("p", { class: "soft" }, "Enter the total you want to look after, then add the banks you use or are considering. This page will show how much is protected and how strong each bank is."),
      h("div", {}, h("button", { class: "btn main", onclick: () => go("accounts") }, "Add accounts"))), h("div", { style: { height: "16px" } }), deadlineCard()];
  const safe = a.cover.fscs + a.cover.thb + a.cover.treasury;
  const worse = S.outlook.filter(o => o.change > 1);
  return [
    h("div", { class: "head" }, h("h1", {}, "Overview")),
    h("div", { class: "stack" },
      h("section", { class: "card stack" },
        h("div", { class: "verdict" },
          h("div", {}, h("div", { class: "soft" }, "Overall safety"), h("div", { class: "big" }, a.score.toFixed(1), h("small", {}, " / 10")), h("b", {}, a.band)),
          h("div", {},
            h("div", { class: "scale", role: "img", "aria-label": `${a.score} on a scale of 1 to 10` },
              h("i", { style: { left: (a.score - 1) / 9 * 100 + "%" } }), h("span", { style: { left: 0 } }, "1 Weak"), h("span", { style: { right: 0 } }, "10 Very strong")),
            h("p", {}, a.cover.exposed < 1 ? `All ${gbp(a.total)} is protected today.`
              : [`${gbp(safe)} of ${gbp(a.total)} is protected today. `, h("b", {}, `${gbp(a.cover.exposed)} is above the limits`),
                a.biggest_loss && `, with ${gbp(a.biggest_loss.amount)} of that at ${bank(a.biggest_loss.licence).name}.`]))),
        h("div", { class: "facts" },
          fact("Total allocated", gbp(a.total)), fact("FSCS protected", gbp(a.cover.fscs)),
          a.cover.thb > 0 && fact("Temporary high balance", gbp(a.cover.thb)), a.cover.treasury > 0 && fact("Backed by HM Treasury", gbp(a.cover.treasury)),
          fact("Not protected", gbp(a.cover.exposed)), fact("Average bank strength", a.bank_strength.toFixed(1))),
        a.unscored.length > 0 && h("p", { class: "soft small" }, `Not enough data to score ${a.unscored.map(b => bank(b).name).join(", ")}. The total treats ${a.unscored.length > 1 ? "them" : "it"} cautiously, as 4 out of 10.`)),
      deadlineCard(),
      worse.map(o => h("div", { class: "note" }, h("b", {}, `From ${nice(o.date)}, ${gbp(o.change)} more becomes unprotected. `), o.reasons.join(". ") + ".")),
      chartCard(),
      h("div", { class: "two" }, comingUp(), watch()))];
}
const fact = (t, v) => h("div", {}, h("span", { class: "soft small" }, t), h("b", {}, v));

function groups() {   // one entry per banking licence
  const out = {};
  for (const x of S.holdings) {
    if (!x.amount) continue;
    const c = S.assessment.holdings[x.id], lic = c.licence;
    const g = out[lic] ??= { id: lic, total: 0, fscs: 0, thb: 0, treasury: 0, exposed: 0 };
    g.total += x.amount;
    for (const k of ["fscs", "thb", "treasury", "exposed"]) g[k] += c[k];
  }
  return Object.values(out).sort((p, q) => q.total - p.total);
}
const COVER = [["fscs", "FSCS protected", "--covered"], ["thb", "Temporary high balance", "--temporary"], ["treasury", "HM Treasury", "--treasury"], ["exposed", "Not protected", "--exposed"]];
const CHARTS = [["bars", "Cover by bank"], ["map", "Map"], ["ring", "Ring"], ["people", "By person"]];
function chartCard() {
  return h("section", { class: "card stack" },
    h("div", { class: "row between" }, h("h2", {}, "Where the money is"),
      seg(CHARTS, ui.chart, v => { ui.chart = v; try { localStorage.chart = v; } catch { /* fine */ } render(); }, "Chart type")),
    { bars: chartBars, map: chartMap, ring: chartRing, people: chartPeople }[ui.chart]?.() || chartBars());
}
const legend = keys => h("div", { class: "legend" }, COVER.filter(c => keys.includes(c[0])).map(c => h("span", { style: { "--k": `var(${c[2]})` } }, c[1])));

function chartBars() {
  const g = groups(), max = Math.max(...g.map(x => x.total));
  return [legend(COVER.map(c => c[0]).filter(k => g.some(x => x[k] > 0))), h("div", { class: "bars" }, g.map(x => h("div", { class: "bar" },
    h("div", { class: "name row", style: { "flex-wrap": "nowrap" } }, chip(bank(x.id).result.score, bank(x.id).result.band), h("button", { class: "linkish name", onclick: () => bankDialog(x.id) }, bank(x.id).name)),
    h("div", { class: "track" }, COVER.filter(c => x[c[0]] > 0.5).map(c =>
      h("i", { style: { width: x[c[0]] / max * 100 + "%", background: `var(${c[2]})` }, tabindex: 0, role: "img", "aria-label": `${c[1]} ${gbp(x[c[0]])}`, "data-tip": `${bank(x.id).name}\n${c[1]}: ${gbp(x[c[0]])}` }))),
    h("div", { class: "num right" }, gbp(x.total)))))];
}

function chartMap() {   // squarified treemap: area = money, colour = bank rating
  const g = groups(), total = g.reduce((s, x) => s + x.total, 0), boxes = [];
  let x = 0, y = 0, w = 100, ht = 34, left = [...g], area = total;
  while (left.length) {
    const wide = w >= ht, side = wide ? ht : w, unit = w * ht / area;
    let row = [], best = Infinity;
    for (const it of left) {
      const next = [...row, it], sum = next.reduce((s, r) => s + r.total * unit, 0), t = sum / side;
      const worst = Math.max(...next.map(r => { const l = r.total * unit / t; return Math.max(l / t, t / l); }));
      if (worst > best) break;
      row = next; best = worst;
    }
    const sum = row.reduce((s, r) => s + r.total, 0), t = sum * unit / side;
    let off = 0;
    for (const r of row) { const l = r.total * unit / t; boxes.push([r, wide ? x : x + off, wide ? y + off : y, wide ? t : l, wide ? l : t]); off += l; }
    if (wide) { x += t; w -= t; } else { y += t; ht -= t; }
    area -= sum; left = left.slice(row.length);
  }
  return [h("p", { class: "soft small" }, "Bigger boxes hold more money. Colour shows each bank's own rating, before FSCS cover."),
    h("div", { class: "map" }, boxes.map(([r, bx, by, bw, bh]) => {
      const b = bank(r.id), s = b.result.score, tip = `${b.name}\n${gbp(r.total)} (${Math.round(r.total / total * 100)}%)\nRating: ${s ?? "no score"}\nNot protected: ${gbp(r.exposed)}`;
      return h("button", { style: { left: bx + "%", top: by / 34 * 100 + "%", width: bw + "%", height: bh / 34 * 100 + "%", background: s == null ? "#c9d0d7" : colour(s) }, "data-tip": tip, "aria-label": tip, onclick: () => bankDialog(r.id) },
        bw > 13 && bh > 6 && [h("b", {}, b.name), h("div", { class: "num" }, gbp(r.total) + " · " + (s ?? "no score"))]);
    }))];
}

function chartRing() {
  let g = groups();
  const total = g.reduce((s, x) => s + x.total, 0);
  let parts = g.map((x, i) => ({ name: bank(x.id).name, id: x.id, v: x.total, c: `var(--c${i + 1})` }));
  if (parts.length > 8) parts = [...parts.slice(0, 7), { name: `${parts.length - 7} others`, v: parts.slice(7).reduce((s, p) => s + p.v, 0), c: "var(--c8)" }];
  let at = 0;
  const pt = (f, r) => [125 + r * Math.sin(2 * Math.PI * f), 125 - r * Math.cos(2 * Math.PI * f)].map(n => n.toFixed(2)).join(" ");
  const arcs = parts.map(p => {
    const f = Math.min(p.v / total, .9999), a = at, b = at + f, big = f > .5 ? 1 : 0; at = b;
    return h("path", { d: `M${pt(a, 118)}A118 118 0 ${big} 1 ${pt(b, 118)}L${pt(b, 80)}A80 80 0 ${big} 0 ${pt(a, 80)}Z`, style: { fill: p.c, stroke: "var(--card)", "stroke-width": 2 }, "data-tip": `${p.name}\n${gbp(p.v)} (${Math.round(f * 100)}%)` });
  });
  return h("div", { class: "ring" }, h("svg", { viewBox: "0 0 250 250", width: 250, role: "img", "aria-label": "Share of money at each bank" }, arcs, h("text", { x: 125, y: 133, "text-anchor": "middle", "font-size": 24 }, short(total))),
    h("table", {}, h("tbody", {}, parts.map(p => h("tr", {}, h("td", {}, h("span", { class: "key", style: { "--k": p.c } }, p.name)),
      h("td", { class: "num right" }, gbp(p.v)), h("td", { class: "num right soft" }, Math.round(p.v / total * 100) + "%"))))));
}

function chartPeople() {
  const max = Math.max(S.rules.limit, ...Object.values(S.assessment.people).flat().map(r => r.total));
  return [legend(COVER.map(c => c[0]).filter(k => S.assessment.cover[k] > 0)),
    h("p", { class: "soft small" }, `Each person has ${gbp(S.rules.limit)} of cover at each banking licence. Joint accounts count half to each of you. Grey is unused cover.`),
    h("div", { class: "two" }, ["a", "b"].map(o => {
      const rows = (S.assessment.people[o] || []).filter(r => r.total > 0).sort((p, q) => q.total - p.total);
      return h("div", { class: "stack", style: { "align-content": "start" } }, h("h3", {}, person(o)), !rows.length && h("p", { class: "soft" }, "Nothing held yet."), rows.map(r => h("div", { class: "stack", style: { gap: "4px" } },
        h("div", { class: "row between small" }, h("span", {}, bank(r.licence).name), h("span", { class: "num" }, gbp(r.total), r.room > 0.5 && h("span", { class: "soft" }, ` · ${gbp(r.room)} room`))),
        h("div", { class: "track" }, COVER.filter(c => r[c[0]] > 0.5).map(c => h("i", { style: { width: r[c[0]] / max * 100 + "%", background: `var(${c[2]})` }, "data-tip": `${c[1]}: ${gbp(r[c[0]])}` })),
          r.room > 0.5 && h("i", { class: "limit", style: { width: r.room / max * 100 + "%" }, "data-tip": `Unused cover: ${gbp(r.room)}` })))));
    }))];
}

function deadlineCard() {
  const l = deadlines().filter(t => daysTo(t.due) <= 30).slice(0, 5);
  return l.length > 0 && h("section", { class: "card stack tight" }, h("h2", {}, "Deadlines"), h("ul", { class: "list" }, l.map(deadlineRow)));
}

function comingUp() {
  const until = new Date(); until.setDate(until.getDate() + 120);
  const rows = eventsBetween(S.today, iso(until)).slice(0, 7);
  return h("section", { class: "card stack tight" }, h("div", { class: "row between" }, h("h2", {}, "Coming up"), h("button", { class: "btn plain", onclick: () => go("calendar") }, "Calendar")),
    rows.length ? h("ul", { class: "list" }, rows.map(eventRow)) : h("p", { class: "soft" }, "Nothing in the next four months. Dates such as fixed terms ending and FSCS cover changing appear here by themselves."));
}
function watch() {
  const mine = new Set(S.holdings.map(x => x.bank_id));
  const ch = S.changes.filter(c => mine.has(c.bank)).slice(0, 5);
  return h("section", { class: "card stack tight" }, h("h2", {}, "News on your banks"),
    !ch.length && !S.news.length && h("p", { class: "soft" }, "No rating changes, and no Bank of England or FCA news naming your banks since the app started checking."),
    h("ul", { class: "list" }, ch.map(c => h("li", {}, h("span", { class: "when" }, nice(c.date, false)), h("span", { class: "grow" }, `${bank(c.bank).name}: rating ${c.from ?? "none"} → ${c.to ?? "none"}`))),
      S.news.map(n => h("li", {}, h("span", { class: "when" }, nice(n.date, false)), h("span", { class: "grow" }, link(n.link, n.title), h("div", { class: "soft small" }, n.source))))));
}

// ---- accounts
function accounts() {
  const a = S.assessment, pot = S.settings.pot, left = pot - a.total;
  const potBox = moneyBox({ value: pot ? pot.toLocaleString("en-GB") : "", "aria-label": "Total to allocate", onchange: e => act(() => api("POST", "settings", { pot: amountOf(e.target.value) })) });
  return [h("div", { class: "head" }, h("h1", {}, "Accounts"), h("div", { class: "row" },
    S.holdings.length > 0 && h("button", { class: "btn", onclick: spreadDialog }, "Spread within FSCS limits"), h("button", { class: "btn main", onclick: () => holdingDialog() }, "Add account"))),
  h("div", { class: "stack" },
    h("section", { class: "card facts", style: { "align-items": "end" } },
      h("div", { style: { width: "190px" } }, field("Total to allocate", potBox), pot > 0 && h("button", { class: "btn plain slim", onclick: () => act(() => api("POST", "settings", { pot: 0 }), "Total cleared") }, "Clear total")), fact("Allocated", gbp(a.total)),
      pot > 0 && fact(left < 0 ? "Over by" : "Left to allocate", gbp(Math.abs(left))), a.total > 0 && fact("Not protected", gbp(a.cover.exposed)),
      a.total > 0 && h("div", {}, h("span", { class: "soft small" }, "Overall safety"), h("div", {}, chip(a.score, a.band)))),
    h("section", { class: "card" }, S.holdings.length ? h("div", { class: "scroll" }, h("table", { class: "holdings" },
      h("thead", {}, h("tr", {}, ["Account", "Held by", "Rate and access", "Amount", "Protected", "Not protected"].map((t, i) => h("th", { class: i > 2 ? "right" : null }, t)),
        h("th", { "data-tip": "The bank's own strength, 1 to 10" }, "Bank"), h("th", { "data-tip": "This money's safety once FSCS cover is counted" }, "Your money"), h("th", {}, h("span", { class: "sr" }, "Edit or delete")))),
      h("tbody", {}, S.holdings.map(holdingRow))), h("p", { class: "soft small", style: { "margin-top": "12px" } }, "Click any detail to change it, or × to remove it. Protected, not protected and the scores are worked out for you."))
      : h("div", { class: "stack" }, h("p", { class: "soft" }, "No accounts yet. Add each bank account you have or are thinking about, and who holds it."),
        h("div", {}, h("button", { class: "btn main", onclick: () => holdingDialog() }, "Add account")))))];
}
function holdingRow(x) {
  const c = S.assessment.holdings[x.id], b = bank(x.bank_id);
  const near = x.rate && c.exposed < 1 && ["bank", "society"].includes(b.type) && nearLimit(x);
  const save = d => act(() => api("POST", "holding/" + x.id, { ...x, ...d }));
  const input = (value, more) => h("input", { value: value ?? "", ...more });
  return h("tr", {}, h("td", {}, inline("Bank", h("b", {}, b.name), () => bankOptions(x.bank_id), v => v && save({ bank_id: v })), h("div", { class: "soft small" },
    inline("Label", x.label && raw(x.label), () => input(x.label, { maxlength: 80, placeholder: "e.g. Easy access saver" }), v => save({ label: v }), () => save({ label: "" })),
    x.thb && [" ", h("button", { class: "tag inline", onclick: () => holdingDialog(x) }, "Temporary high balance"), h("button", { class: "cross", "aria-label": "Remove temporary high balance", onclick: () => ask("Stop counting temporary high balance cover for this account?") && save({ thb: false }) }, "×")], near && [" ", h("span", { class: "tag warn", "data-tip": "A year's interest would take this over the FSCS limit" }, "Close to limit")])),
  h("td", {}, inline("Held by", person(x.owner), () => select([["a", person("a")], ["b", person("b")], ["joint", "Joint"]], x.owner), v => save({ owner: v }))),
  h("td", {}, inline("Rate", x.rate != null && x.rate + "%", () => input(x.rate, { inputmode: "decimal", style: { width: "80px" } }), v => save({ rate: v.replace("%", "").trim() }), () => save({ rate: null })), h("div", {}, inline("Access", { easy: "Easy access", notice: "Notice", fixed: "Fixed term" }[x.access], () => select([["easy", "Easy access"], ["notice", "Notice"], ["fixed", "Fixed term"]], x.access), v => v === "fixed" ? holdingDialog({ ...x, access: v }) : save({ access: v }))),
    x.access === "fixed" && h("div", { class: "small" }, h("button", { class: "inline soft", onclick: () => holdingDialog(x) }, x.maturity ? "Ends " + nice(x.maturity) : "+ End date"))),
  h("td", { style: { "min-width": "128px" } }, moneyBox({ value: x.amount.toLocaleString("en-GB"), "aria-label": `Amount at ${b.name}`, onchange: e => act(() => api("POST", "holding/" + x.id, { ...x, amount: amountOf(e.target.value) })) })),
  h("td", { class: "num right" }, gbp(x.amount - c.exposed)), h("td", { class: "num right" }, c.exposed > 0.5 ? h("b", {}, gbp(c.exposed)) : "£0"),
  h("td", {}, chip(b.result.score, b.result.band)), h("td", {}, x.amount ? chip(c.risk) : ""),
  h("td", { class: "tools" }, h("button", { class: "btn plain slim", "aria-label": `Edit ${b.name}`, onclick: () => holdingDialog(x) }, "Edit"), h("button", { class: "btn plain danger slim", "aria-label": `Delete ${b.name}`, onclick: () => ask(`Delete this ${b.name} account from the app?`) && act(() => api("DELETE", "holding/" + x.id), "Account deleted") }, "Delete")));
}
/* A value that turns into a box when clicked. Enter or leaving the box saves, Escape cancels. */
function inline(name, shown, control, save, clear) {
  const show = h("button", { class: "inline" + (shown ? "" : " soft"), "aria-label": shown ? `Change ${name.toLowerCase()}` : null, onclick: () => {
    const box = control(), before = box.value;
    let over = false;
    const end = keep => { if (over) return; over = true; if (keep && box.value !== before) save(box.value); wrap.replaceChildren(...normal); };
    box.setAttribute("aria-label", name); box.classList.add("inbox");
    box.onkeydown = e => { if (e.key === "Enter" && box.tagName === "INPUT") end(true); if (e.key === "Escape") { end(false); show.focus(); } };
    box.onblur = () => end(true);
    if (box.tagName === "SELECT") box.onchange = () => end(true);
    wrap.replaceChildren(box); box.focus(); box.select?.();
  } }, shown || `+ ${name}`);
  const normal = [show, shown && clear && h("button", { class: "cross", "aria-label": `Remove ${name.toLowerCase()}`, "data-tip": `Remove ${name.toLowerCase()}`, onclick: clear }, "×")].filter(Boolean);
  const wrap = h("span", { class: "inwrap" }, normal);
  return wrap;
}
function nearLimit(x) {
  return (x.owner === "joint" ? ["a", "b"] : [x.owner]).some(o => (S.assessment.people[o] || []).some(r => r.licence === S.assessment.holdings[x.id].licence && r.total + x.amount / (x.owner === "joint" ? 2 : 1) * x.rate / 100 > S.rules.limit));
}
function bankOptions(value) {
  const all = Object.values(S.banks).sort((p, q) => p.name.localeCompare(q.name));
  const g = [["Banks", ["bank"]], ["Building societies", ["society"]], ["Government", ["treasury"]], ["Funds, bonds and other", ["mmf", "bond", "other"]]];
  return h("select", { name: "bank_id", required: true }, h("option", { value: "" }, "Choose…"),
    g.map(([t, types]) => { const l = all.filter(b => types.includes(b.type)); return l.length ? h("optgroup", { label: t }, l.map(b => h("option", { value: b.id, selected: b.id === value }, b.name + (b.brands.length ? ` (${b.brands.slice(0, 4).join(", ")})` : "")))) : null; }));
}
function holdingDialog(x = {}) {
  const thb = h("input", { type: "checkbox", name: "thb", checked: !!x.thb });
  const thbBox = h("div", { class: "grid2" },
    group("Date the money first arrived", dateBox({ name: "thb_start", label: "Date the money first arrived", value: x.thb_start, past: true }), "Moving it to another bank does not restart the six months."),
    field("Amount that qualifies", moneyBox({ name: "thb_amount", value: x.thb_amount ?? "" }), "Leave blank for the whole balance."));
  const access = select([["easy", "Easy access"], ["notice", "Notice"], ["fixed", "Fixed term"]], x.access || "easy", { name: "access" });
  const mat = group("Fixed term ends", dateBox({ name: "maturity", label: "Fixed term ends", value: x.maturity }));
  const sync = () => { thbBox.hidden = !thb.checked; mat.hidden = access.value !== "fixed"; };
  thb.onchange = access.onchange = sync; sync();
  formDialog(x.id ? "Edit account" : "Add account", [
    field("Bank or building society", bankOptions(x.bank_id), h("span", {}, "Not listed? Add it on the Banks page.")),
    h("div", { class: "grid2" }, field("Held by", select([["a", person("a")], ["b", person("b")], ["joint", "Joint"]], x.owner || "a", { name: "owner" })),
      field("Amount", moneyBox({ name: "amount", value: x.amount ?? "" })),
      field("Interest rate (%)", h("input", { name: "rate", inputmode: "decimal", value: x.rate ?? "" })), field("Access", access)), mat,
    field("Label", h("input", { name: "label", maxlength: 80, value: x.label || "", placeholder: "e.g. Easy access saver" })),
    h("label", { class: "check" }, thb, h("span", {}, "This is a temporary high balance", h("div", { class: "hint" }, `Money from selling your main home, or set aside to buy one, can have up to ${short(S.rules.thb)} of extra FSCS cover per person for six months. The FSCS only confirms this if a bank fails, so keep the paperwork.`))), thbBox],
    d => api("POST", x.id ? "holding/" + x.id : "holding", { ...d, thb: thb.checked }),
    { remove: x.id && (async () => { if (ask(`Delete this ${bank(x.bank_id).name} account from the app?`)) { closeDialog(); await act(() => api("DELETE", "holding/" + x.id), "Account deleted"); } }) });
}
function spreadDialog() {
  const list = S.holdings.filter(x => ["bank", "society", "treasury"].includes(bank(x.bank_id).type));
  const out = h("div", { class: "stack tight" });
  let result = null;
  const total = moneyBox({ name: "total", value: (S.settings.pot || S.assessment.total).toLocaleString("en-GB") });
  const next = S.mergers.filter(m => list.some(x => [m.from, m.into].includes(x.bank_id))).map(m => m.date).sort().pop();
  const ahead = h("input", { type: "checkbox", checked: true });
  const picks = () => list.filter(x => form.querySelector(`[name=p${x.id}]`).checked);
  const preview = async () => {
    try {
      const p = picks();
      const r = await api("POST", "spread", { total: amountOf(total.firstChild.value), replacing: p.map(x => x.id), on: next && ahead.checked ? next : null, targets: p.map(x => ({ bank_id: x.bank_id, owner: x.owner })) });
      result = p.map((x, i) => [x, r.amounts[i]]);
      out.replaceChildren(h("table", {}, h("tbody", {}, result.map(([x, v]) => h("tr", {}, h("td", {}, bank(x.bank_id).name, h("span", { class: "soft" }, " · " + person(x.owner))), h("td", { class: "num right soft" }, gbp(x.amount)), h("td", { class: "num right" }, "→ ", h("b", {}, gbp(v))))))),
        r.left > 0.5 ? h("p", { class: "note" }, `${gbp(r.left)} does not fit inside the limits at these accounts. Add another bank, or a joint account, to cover it.`) : h("p", { class: "soft" }, "Everything fits inside the limits."));
    } catch (e) { result = null; out.replaceChildren(h("p", { style: { color: "var(--bad)" } }, e.message)); }
  };
  const form = formDialog("Spread within FSCS limits", [
    h("p", { class: "soft" }, "Shares a total evenly across the accounts you tick, without going over anyone's FSCS limit. It does not judge which banks to use, and temporary cover is ignored."),
    field("Total to spread", total),
    h("div", { class: "stack tight" }, list.map(x => h("label", { class: "check" }, h("input", { type: "checkbox", name: "p" + x.id, checked: true }), h("span", {}, bank(x.bank_id).name, h("span", { class: "soft" }, " · " + person(x.owner)))))),
    next && h("label", { class: "check" }, ahead, h("span", {}, `Allow for bank mergers up to ${nice(next)}`)), out],
    async () => {
      await preview();
      if (!result) throw new Error("Fix the problem above first");
      for (const [x, v] of result) await api("POST", "holding/" + x.id, { ...x, amount: v });
      toast("Amounts updated");
    }, { button: "Use these amounts" });
  form.addEventListener("change", preview); preview();
}

// ---- banks
const METRICS = [["cet1", "CET1", "Capital held against risky lending. Higher is safer."], ["leverage", "Leverage", "Capital against everything the bank owns. Higher is safer."],
  ["lcr", "LCR", "Cash-like assets against 30 days of heavy withdrawals. 100% is the minimum."], ["nsfr", "NSFR", "Stable funding against long-term lending. 100% is the minimum."]];
const TYPE = { bank: "Bank", society: "Building society", treasury: "Government", mmf: "Money market fund", bond: "Bond", other: "Other" };
const ratingText = b => { const r = b.ratings; return !r ? "Not checked" : Object.values(r.ratings).join(" · ") || "Unrated"; };
function banks() {
  const box = h("div", { class: "scroll" });
  const draw = () => {
    const q = ui.find.toLowerCase();
    const get = b => ui.sort === "name" ? b.name : ui.sort === "score" ? b.result.score : b.metrics?.[ui.sort];
    const list = Object.values(S.banks).filter(b => (ui.type === "all" || (ui.type === "mine" ? S.holdings.some(x => x.bank_id === b.id) : ui.type === "scored" ? b.result.score != null : b.type === ui.type))
      && [b.name, b.legal, b.parent || "", ...b.brands].join(" ").toLowerCase().includes(q))
      .sort((p, r) => { const x = get(p), y = get(r); if (x == null || y == null) return (x == null) - (y == null) || p.name.localeCompare(r.name); return (ui.sort === "name" ? x.localeCompare(y) : x - y) * (ui.desc ? -1 : 1) || p.name.localeCompare(r.name); });
    const th = (k, t, tip) => h("th", { class: METRICS.some(m => m[0] === k) ? "right" : null, "data-tip": tip, "aria-sort": ui.sort === k ? (ui.desc ? "descending" : "ascending") : null },
      h("button", { onclick: () => { ui.desc = ui.sort === k ? !ui.desc : k !== "name"; ui.sort = k; draw(); } }, t + (ui.sort === k ? (ui.desc ? " ↓" : " ↑") : "")));
    box.replaceChildren(list.length ? h("table", {}, h("thead", {}, h("tr", {}, th("name", "Bank"), th("score", "Rating"), METRICS.map(m => th(...m)), h("th", {}, "Credit ratings"), h("th", {}, "Figures dated"))),
      h("tbody", {}, list.map(b => h("tr", { class: "click", onclick: () => bankDialog(b.id) },
        h("td", {}, h("button", { class: "linkish" }, b.name), h("div", { class: "soft small" }, b.brands.length ? "Also " + b.brands.slice(0, 3).join(", ") + (b.brands.length > 3 ? "…" : "") : TYPE[b.type])),
        h("td", {}, chip(b.result.score, b.result.score == null ? "Not enough data to score fairly" : b.result.band),
          b.result.score != null && b.result.confidence < 75 && b.type !== "treasury" && [" ", h("span", { class: "tag", "data-tip": b.result.cut ? `Scored on its credit rating only, so ${b.result.cut} points lower. No capital or liquidity figures found yet.` : "Scored on only some of the measures." }, "Partial")]),
        METRICS.map(m => h("td", { class: "num right" }, b.metrics?.[m[0]] != null ? fmt(b.metrics[m[0]]) : h("span", { class: "soft" }, "–"))),
        h("td", { class: "small" }, ratingText(b)), h("td", { class: "small soft num" }, b.metrics ? b.metrics.as_of ? nice(b.metrics.as_of) : "Undated" : "–"))))) : h("p", { class: "soft" }, "No banks match."));
  };
  const tabs = seg([["ratings", "Ratings"], ["savings", "Savings rates"]], ui.bankTab, v => { ui.bankTab = v; render(); }, "Banks page");
  if (ui.bankTab === "savings") return savingsPage(tabs);
  draw();
  return [h("div", { class: "head" }, h("div", { class: "row" }, h("h1", {}, "Banks"), tabs), h("div", { class: "row" }, h("button", { class: "btn", onclick: () => go("missing") }, "Missing info"), h("button", { class: "btn", disabled: !!S.progress, onclick: refreshNow }, S.progress ? `Refreshing ${S.progress.done}/${S.progress.total}` : "Refresh data"),
    h("button", { class: "btn main", onclick: addBankDialog }, "Add another"))),
  h("div", { class: "stack" }, h("section", { class: "card stack" }, h("div", { class: "row between" },
    seg([["all", "All"], ["mine", "Yours"], ["scored", "Rated"], ["bank", "Banks"], ["society", "Societies"]], ui.type, v => { ui.type = v; render(); }, "Filter"),
    h("input", { type: "search", placeholder: "Search banks and brands", "aria-label": "Search banks", style: { width: "240px" }, value: ui.find, oninput: e => { ui.find = e.target.value; draw(); } })), box), howItWorks())];
}
const fmt = n => n.toLocaleString("en-GB", { maximumFractionDigits: 1 }) + "%";
async function refreshNow() { await act(() => api("POST", "refresh"), "Refreshing. This takes a minute or two and you can keep working."); poll(); }

function howItWorks() {
  const r = S.rules;
  return h("section", { class: "card" }, h("details", {}, h("summary", {}, "How ratings are worked out"), h("div", { class: "stack", style: { "margin-top": "14px" } },
    h("p", {}, "Every bank is scored on the same five measures. The four ratios come from the bank's Pillar 3 report, in a table called KM1 that UK rules define line by line, so they mean the same thing for each bank. Many small banks and building societies no longer publish that table, so theirs come from the annual report."),
    h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Measure"), h("th", {}, "Weight"), h("th", {}, "Scores 5"), h("th", {}, "Scores 10"))),
      h("tbody", {}, Object.entries(r.weights).map(([k, w]) => h("tr", {}, h("td", {}, r.names[k]), h("td", { class: "num" }, w + "%"),
        h("td", { class: "num" }, k === "rating" ? "just below BBB-" : at(r.scales[k], 5)), h("td", { class: "num" }, k === "rating" ? "AAA" : at(r.scales[k], 10) + " or more")))))),
    h("ul", { style: { margin: 0, "padding-left": "20px" } },
      h("li", {}, `Many smaller banks have never paid for a credit rating. They get ${r.unrated} out of 10 for that measure and cannot score above ${r.ceiling} overall, because high ratios alone do not show how a small lender copes in a crisis.`),
      h("li", {}, "For a bank with a credit rating, the ratios move the score by at most 1 point either way, because agencies also weigh size and support. If any ratio is close to its legal minimum, the score can fall freely."),
      h("li", {}, "Missing measures are left out and the rest reweighted. With too little data, there is no score."),
      h("li", {}, `A bank with a credit rating but no ratios loses ${r.cut} points, because there is less evidence behind its score.`),
      h("li", {}, `For your overall safety, money inside the FSCS limit counts as ${r.fscs_points} and temporary high balance cover as ${r.thb_points}, because it needs evidence and can take about three months to pay out. Unprotected money takes the bank's own rating, minus up to ${r.concentration} points the more of it sits in one place.`),
      h("li", {}, "Share prices and regulator news are shown but not scored, since most building societies and app banks have no shares.")),
    h("p", { class: "soft small" }, "The weights and cut-offs are this app's own judgement, not an official rating or financial advice."))));
}
const at = (scale, y) => { const p = scale.find(x => x[1] === y); if (p) return p[0] + "%"; const i = scale.findIndex(x => x[1] > y), [a, b] = [scale[i - 1], scale[i]]; return (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])).toFixed(1) + "%"; };

function bankDialog(id) {
  const b = bank(id), r = b.result, m = b.metrics || {}, rt = b.ratings, k = b.market;
  const merge = S.mergers.filter(x => [x.from, x.into].includes(id));
  const q = encodeURIComponent(b.legal || b.name), manual = rt?.manual || b.metrics?.manual;
  const value = key => key === "rating" ? ratingText(b) : m[key] != null ? fmt(m[key]) : null;
  const age = m.as_of ? (parse(S.today) - parse(m.as_of)) / 864e5 : 0;
  openDialog(h("div", { class: "body" },
    h("div", { class: "row between", style: { "flex-wrap": "nowrap", "align-items": "start" } }, h("div", {}, h("h2", {}, b.name), h("div", { class: "soft small" }, [b.legal !== b.name && b.legal, b.parent && "part of " + b.parent, b.frn && "FCA number " + b.frn].filter(Boolean).join(" · "))),
      h("button", { class: "btn", onclick: closeDialog }, "Close")),
    h("div", { class: "row" }, chip(r.score), h("b", {}, r.band), r.score != null && r.confidence < 100 && h("span", { class: "tag warn" }, `Based on ${r.confidence}% of the measures`), manual && h("span", { class: "tag" }, "Includes your own figures")),
    r.cut && h("p", { class: "soft small" }, `Lowered by ${r.cut} points because only its credit rating is available.`),
    r.ceiling && h("p", { class: "soft small" }, `Held at ${r.ceiling} because ${Object.keys(rt?.ratings || {}).length ? "of its credit rating" : "it has no credit rating"}. Its ratios alone would score higher.`),
    r.floor && h("p", { class: "soft small" }, `Held up at ${r.floor} by its credit rating. Its ratios alone would score lower.`),
    b.brands.length > 0 && h("p", {}, "Shares one FSCS limit with: ", b.brands.join(", ")),
    merge.map(x => h("p", { class: "note" }, h("b", {}, nice(x.date) + (x.status === "expected" ? " (expected)" : "") + ": "), x.note + " ", link(x.source, "Source"))),
    h("div", { class: "stack", style: { gap: "12px" } }, Object.entries(r.weights || {}).map(([key, w]) => h("div", {},
      h("div", { class: "row between" }, h("span", {}, S.rules.names[key], h("span", { class: "soft small" }, `  ${w}% of score`)), h("span", { class: "num" }, value(key) || h("span", { class: "soft" }, "No data"))),
      h("div", { class: "meter" }, r.parts[key] != null && h("i", { style: { width: r.parts[key] * 10 + "%", background: colour(r.parts[key]) } }))))),
    m.note && h("p", { class: "soft small" }, m.note), age > 455 && h("p", { class: "note" }, "These figures are more than 15 months old."),
    k && h("p", {}, `${b.parent || b.name} share price: ${k.price.toLocaleString("en-GB")} ${k.currency}, `, `${k.change_1y > 0 ? "up" : "down"} ${Math.abs(k.change_1y)}% over a year. `, h("span", { class: "soft" }, "Not part of the score.")),
    h("div", {}, h("h3", {}, "Sources"), h("ul", { style: { margin: "6px 0 0", "padding-left": "20px" } },
      b.metrics && h("li", {}, link(m.source, ({ annual: "Annual report", announcement: "Results announcement" })[m.report] || (m.file ? "Your copy of the report" : "Pillar 3 report")), h("span", { class: "soft" }, ` ${m.as_of ? "dated " + nice(m.as_of) : ""}${m.page ? ", page " + m.page : ""}`)),
      rt && h("li", {}, link(rt.source, "Credit ratings"), h("span", { class: "soft" }, " " + (Object.entries(rt.ratings).map(([a, g]) => `${a} ${g}${rt.outlooks?.[a] ? " (" + rt.outlooks[a].toLowerCase() + ")" : ""}`).join(", ") || "none held"))),
      b.ticker && h("li", {}, link(`https://uk.finance.yahoo.com/quote/${b.ticker}`, "Yahoo Finance"), " · ", link(`https://markets.ft.com/data/search?query=${encodeURIComponent(b.parent || b.name)}`, "FT Markets")),
      h("li", {}, link(`https://register.fca.org.uk/s/search?q=${b.frn || q}&type=Companies`, "FCA register"), " · ", link("https://www.fscs.org.uk/check-your-money-is-protected/", "FSCS protection checker")))),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => factsDialog(id) }, "Enter figures"), ["bank", "society"].includes(b.type) && h("button", { class: "btn", onclick: () => reportDialog(id) }, "Read a report from a link"),
      manual && h("button", { class: "btn plain", onclick: async () => { closeDialog(); await act(() => api("POST", `bank/${id}/clear`), "Your figures were removed"); } }, "Go back to fetched figures"),
      b.own && h("button", { class: "btn plain danger", onclick: async () => { if (ask(`Delete ${b.name}?`)) { closeDialog(); await act(() => api("DELETE", "bank/" + id), "Deleted"); } } }, "Delete"))));
}
const factFields = (b = {}) => [h("div", { class: "grid2" }, ["S&P", "Moody's", "Fitch"].map(a => field(a + " rating", h("input", { name: "r_" + a, value: b.ratings?.ratings?.[a] || "", maxlength: 6 }))))];
const metricFields = (b = {}) => h("div", { class: "grid2" }, METRICS.map(m => field(m[1] + " (%)", h("input", { name: "m_" + m[0], inputmode: "decimal", value: b.metrics?.[m[0]] ?? "" }))));
const collect = d => ({ ...d, unrated: !!d.unrated, ratings: Object.fromEntries(Object.entries(d).filter(([k]) => k.startsWith("r_")).map(([k, v]) => [k.slice(2), v])), metrics: Object.fromEntries(Object.entries(d).filter(([k]) => k.startsWith("m_")).map(([k, v]) => [k.slice(2), v])) });
function factsDialog(id) {
  const b = bank(id), kin = ["bank", "society"].includes(b.type);
  formDialog("Figures for " + b.name, [h("p", { class: "soft" }, "Your figures replace the fetched ones until you remove them."), factFields(b),
    h("label", { class: "check" }, h("input", { type: "checkbox", name: "unrated", checked: !!b.ratings?.unrated }), "No agency rates it"), kin && metricFields(b),
    h("div", { class: "grid2" }, group("Figures dated", dateBox({ name: "as_of", label: "Figures dated", value: b.metrics?.as_of, past: true })), field("Source link", h("input", { type: "url", name: "source", placeholder: "https://" })))],
    d => api("POST", `bank/${id}/facts`, collect(d)));
}
function reportDialog(id) {
  formDialog("Read a report", [h("p", { class: "soft" }, `Paste the web address of ${bank(id).name}'s Pillar 3 report (a PDF). The app finds the key metrics table and reads the figures.`), field("Report link", h("input", { type: "url", name: "url", required: true, placeholder: "https://…pdf" }))],
    async d => { const r = await api("POST", `bank/${id}/report`, d); toast("Found " + METRICS.filter(m => r[m[0]] != null).map(m => `${m[1]} ${fmt(r[m[0]])}`).join(", ") + ". Check these against the report."); }, { button: "Read report" });
}
function addBankDialog() {
  const type = select(Object.entries(TYPE).filter(t => t[0] !== "treasury"), "bank", { name: "type" });
  const ratios = h("div", {}, metricFields()), note = h("p", { class: "soft small" });
  const sync = () => { const deposit = ["bank", "society"].includes(type.value); ratios.hidden = !deposit; note.textContent = tr(deposit ? "Counted as its own banking licence, with its own FSCS limit. If it shares a licence with a listed bank, use that bank instead." : "Scored on its credit rating alone and treated as not covered by the FSCS deposit limit, so its score is not directly comparable with a bank's."); };
  type.onchange = sync; sync();
  formDialog("Add a bank or investment", [h("div", { class: "grid2" }, field("Name", h("input", { name: "name", required: true, maxlength: 80 })), field("Type", type)), note, factFields(), h("label", { class: "check" }, h("input", { type: "checkbox", name: "unrated" }), "No agency rates it"), ratios,
    field("Source link", h("input", { type: "url", name: "source", placeholder: "https://" }))], d => api("POST", "bank", collect(d)), { button: "Add" });
}

// ---- calendar
const KIND = { event: "--c1", todo: "--c7", deadline: "--bad", money: "--c3", warning: "--c2" };
const LEGEND = [["event", "Your events"], ["todo", "To-dos"], ["deadline", "Deadlines"], ["money", "Savings account fixed term ends", "A fixed-term savings account you entered finishes, so its money can be moved"], ["warning", "Change to FSCS protection", "The amount of your savings protected if a bank fails is about to change"]];
function eventsBetween(from, to) {
  const out = [];
  for (const e of S.events) {
    let d = parse(e.date); const first = d.getDate(), month = d.getMonth();
    for (let i = 0; i < 1500; i++) {
      const s = iso(d);
      if (s > to) break;
      if (s >= from) out.push({ ...e, date: s, first: e.date, type: "event" });
      if (e.repeat === "weekly") d.setDate(d.getDate() + 7);
      else if (e.repeat === "monthly" || e.repeat === "yearly") {   // the 31st falls back to a short month's last day
        const n = (i + 1) * (e.repeat === "yearly" ? 12 : 1), y = parse(e.date).getFullYear();
        d = new Date(y, month + n, Math.min(first, new Date(y, month + n + 1, 0).getDate()), 12);
      } else break;
    }
  }
  for (const t of S.todos) if (t.due && !t.done && t.due >= from && t.due <= to) out.push({ ...t, date: t.due, type: t.deadline ? "deadline" : "todo" });
  for (const a of S.auto_events) if (a.date >= from && a.date <= to) out.push(a);
  return out.sort((p, q) => (p.date + (p.time || "")).localeCompare(q.date + (q.time || "")));
}
const shownTitle = e => ["money", "warning"].includes(e.type) ? e.title : raw(e.title);      // your own titles are never translated
const openEvent = e => e.type === "event" ? eventDialog(S.events.find(x => x.id === e.id)) : ["todo", "deadline"].includes(e.type) ? todoDialog(e)
  : openDialog(h("div", { class: "body" }, h("h2", {}, e.title), h("p", {}, nice(e.date)), e.notes && h("p", {}, e.notes), h("p", { class: "soft small" }, (LEGEND.find(l => l[0] === e.type)?.[2] || "") + ". Added automatically from your accounts."), h("div", { class: "right" }, h("button", { class: "btn", onclick: closeDialog }, "Close"))));
const eventRow = e => h("li", {}, h("span", { class: "when" }, nice(e.date, e.date.slice(0, 4) !== S.today.slice(0, 4))), h("span", { class: "grow" }, h("button", { class: "linkish key", style: { "--k": `var(${KIND[e.type]})` }, onclick: () => openEvent(e) }, shownTitle(e)),
  h("div", { class: "soft small" }, [e.time, e.type === "todo" && "To do", e.type === "deadline" && "Deadline: " + timeLeft(e.date).toLowerCase(), e.who && e.who !== "both" && person(e.who)].filter(Boolean).join(" · "))));
function calendar() {
  ui.month ??= S.today.slice(0, 7);
  const first = parse(ui.month + "-01"), start = new Date(first); start.setDate(1 - (first.getDay() + 6) % 7);
  const move = n => { const d = new Date(first); d.setMonth(d.getMonth() + n); ui.month = iso(d).slice(0, 7); render(); };
  const days = [...Array(42)].map((_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return iso(d); });
  const shown = days.slice(0, days[35].slice(0, 7) === ui.month ? 42 : 35), evs = eventsBetween(shown[0], shown.at(-1));
  const inMonth = evs.filter(e => e.date.startsWith(ui.month));
  return [h("div", { class: "head" }, h("h1", {}, first.toLocaleDateString("en-GB", { month: "long", year: "numeric" })), h("div", { class: "row" },
    h("button", { class: "btn", "aria-label": "Previous month", onclick: () => move(-1) }, "‹"), h("button", { class: "btn", onclick: () => { ui.month = S.today.slice(0, 7); render(); } }, "Today"), h("button", { class: "btn", "aria-label": "Next month", onclick: () => move(1) }, "›"),
    h("button", { class: "btn main", onclick: () => eventDialog() }, "Add event"))),
  h("div", { class: "stack" }, h("div", { class: "cal" }, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(d => h("div", { class: "dow" }, d)), shown.map(d => {
    const l = evs.filter(e => e.date === d);
    return h("div", { class: "day" + (d.startsWith(ui.month) ? "" : " out") + (d === S.today ? " today" : ""), onclick: () => eventDialog({ date: d }) },
      h("button", { class: "d", "aria-label": "Add event on " + nice(d) }, +d.slice(8)),
      l.slice(0, 3).map(e => h("button", { class: "ev" + (e.type === "deadline" ? " dead" : ""), style: { "--k": `var(${KIND[e.type]})` }, "data-tip": shownTitle(e).data ?? e.title, "aria-label": e.title, onclick: x => { x.stopPropagation(); openEvent(e); } }, e.time ? e.time + " " : "", shownTitle(e))), l.length > 3 && h("span", { class: "soft small" }, `+${l.length - 3} more`));
  })),
  h("div", { class: "row between" }, h("div", { class: "legend" }, LEGEND.filter(([k]) => evs.some(e => e.type === k)).map(([k, t, tip]) => h("span", { "data-tip": tip, style: { "--k": `var(${KIND[k]})` } }, t))),
    h("a", { class: "btn", href: "/calendar.ics", "data-tip": "A file you can import into Outlook, Google or Apple Calendar" }, "Export calendar")),
  inMonth.length > 0 && h("section", { class: "card stack tight" }, h("h2", {}, "This month"), h("ul", { class: "list" }, inMonth.map(eventRow))))];
}
const WHO = () => [["both", "Both of us"], ["a", person("a")], ["b", person("b")]];
function eventDialog(e = {}) {
  formDialog(e.id ? "Edit event" : "Add event", [field("Title", h("input", { name: "title", required: true, maxlength: 200, value: e.title || "" })),
    h("div", { class: "grid2" }, group("Date", dateBox({ name: "date", label: "Date", value: e.date || S.today, blank: false })), field("Time", h("input", { type: "time", name: "time", value: e.time || "" })),
      field("Who", select(WHO(), e.who || "both", { name: "who" })), field("Repeats", select([["none", "Never"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["yearly", "Yearly"]], e.repeat || "none", { name: "repeat" }))),
    field("Notes", h("textarea", { name: "notes", rows: 3, value: e.notes || "" }))], d => api("POST", e.id ? "event/" + e.id : "event", d),
    { remove: e.id && (async () => { if (ask(e.repeat !== "none" ? "Delete this event and all its repeats?" : "Delete this event?")) { closeDialog(); await act(() => api("DELETE", "event/" + e.id), "Event deleted"); } }) });
}

// ---- to-do
const daysTo = d => Math.round((parse(d) - parse(S.today)) / 864e5);
const timeLeft = d => { const n = daysTo(d); return n < -1 ? `${-n} days late` : n === -1 ? "1 day late" : n === 0 ? "Today" : n === 1 ? "Tomorrow" : `${n} days left`; };
const urgency = d => daysTo(d) <= 3 ? " urgent" : daysTo(d) <= 14 ? " warn" : "";
const deadlines = () => S.todos.filter(t => t.deadline && t.due && !t.done).sort((p, q) => p.due.localeCompare(q.due));
const deadlineTick = on => h("label", { class: "check", "data-tip": "Highlights it here, on the Overview and in the calendar" }, h("input", { type: "checkbox", name: "deadline", checked: !!on }), "Deadline");
const deadlineRow = t => h("li", {}, h("span", { class: "tag big-tag" + urgency(t.due) }, timeLeft(t.due)), h("span", { class: "grow" }, h("button", { class: "linkish", onclick: () => todoDialog(t) }, raw(t.title)), h("div", { class: "soft small" }, nice(t.due) + (t.who !== "both" ? " · " + person(t.who) : ""))));
const oldDate = t => t.due && t.due < "2000";      // typed before the calendar picker existed
const STARTER = ["Get a mortgage agreement in principle", "Choose a solicitor or conveyancer", "Gather ID and proof of where the deposit came from", "Keep sale and inheritance papers for FSCS temporary cover", "Check how long each account takes to release money", "Agree when to move the deposit into one account"];
function todo() {
  const list = S.todos.filter(t => ui.who === "all" || t.who === ui.who || t.who === "both");
  const open = list.filter(t => !t.done).sort((p, q) => (p.due || "9999").localeCompare(q.due || "9999") || p.id - q.id), done = list.filter(t => t.done).reverse();
  const row = t => h("li", { class: t.done ? "done" : null }, h("input", { type: "checkbox", checked: t.done, "aria-label": "Done: " + t.title, style: { "margin-top": "3px" }, onchange: e => act(() => api("POST", "todo/" + t.id, { ...t, ...(oldDate(t) && { due: null, deadline: false }), done: e.target.checked })) }),
    h("span", { class: "grow" }, h("button", { class: "linkish", onclick: () => todoDialog(t) }, raw(t.title)), t.notes && h("div", { class: "soft small" }, raw(t.notes))), t.who !== "both" && h("span", { class: "tag" }, person(t.who)),
    t.deadline && !t.done && h("span", { class: "tag" + urgency(t.due) }, "Deadline"),
    t.due && (oldDate(t) ? h("span", { class: "tag warn" }, "Check the date") : h("span", { class: "tag" + (!t.done && t.due < S.today ? " warn" : "") }, (!t.done && t.due < S.today ? "Overdue: " : "") + nice(t.due, t.due.slice(0, 4) !== S.today.slice(0, 4)))),
    t.done && h("button", { class: "btn plain danger slim", "aria-label": "Delete: " + t.title, onclick: () => act(() => api("DELETE", "todo/" + t.id), "To-do deleted") }, "Delete"));
  const urgent = deadlines().filter(t => list.includes(t));
  const title = h("input", { name: "title", placeholder: "Add a to-do", "aria-label": "New to-do", required: true, maxlength: 200, style: { flex: "1 1 220px" } });
  return [h("div", { class: "head" }, h("h1", {}, "To-do"), seg([["all", "All"], ["a", person("a")], ["b", person("b")]], ui.who, v => { ui.who = v; render(); }, "Show")),
  h("div", { class: "stack" }, urgent.length > 0 && h("section", { class: "card stack tight" }, h("h2", {}, "Deadlines"), h("ul", { class: "list" }, urgent.map(deadlineRow))),
  h("form", { class: "card row", onsubmit: async e => { e.preventDefault(); const add = e.target.querySelector(".btn.main"); if (add.disabled) return; add.disabled = true; setTimeout(() => add.disabled = false, 1500); const d = Object.fromEntries(new FormData(e.target)); title.blur(); if (await act(() => api("POST", "todo", d))) $("form [name=title]")?.focus(); } }, title,
    select(WHO(), "both", { name: "who", "aria-label": "Who", style: { width: "150px" } }), dateBox({ name: "due", label: "Due date" }), deadlineTick(), h("button", { class: "btn main" }, "Add")),
  h("section", { class: "card" }, open.length ? h("ul", { class: "list" }, open.map(row)) : h("div", { class: "stack" }, h("p", { class: "soft" }, done.length ? "All done." : "Nothing to do yet."),
    !S.todos.length && h("div", {}, h("button", { class: "btn", onclick: () => act(async () => { for (const t of STARTER) await api("POST", "todo", { title: tr(t) }); }) }, "Add a house-buying starter list")))),
  done.length > 0 && h("section", { class: "card" }, h("details", { open: ui.doneOpen, ontoggle: e => ui.doneOpen = e.target.open }, h("summary", {}, `Done (${done.length})`), h("ul", { class: "list" }, done.map(row)),
    done.length > 1 && h("button", { class: "btn plain danger", onclick: () => { if (ask(`Delete all ${done.length} done to-dos? This cannot be undone.`)) act(async () => { for (const t of done) await api("DELETE", "todo/" + t.id); }, "Done to-dos deleted"); } }, "Delete all done"))))];
}
function todoDialog(t) {
  t = S.todos.find(x => x.id === t.id);
  formDialog("Edit to-do", [field("Title", h("input", { name: "title", required: true, maxlength: 200, value: t.title })), h("div", { class: "grid2" }, field("Who", select(WHO(), t.who, { name: "who" })), group("Due", dateBox({ name: "due", label: "Due date", value: t.due }))),
    deadlineTick(t.deadline),
    field("Notes", h("textarea", { name: "notes", rows: 3, value: t.notes || "" }))], d => api("POST", "todo/" + t.id, { ...d, done: t.done }), { remove: async () => { closeDialog(); await act(() => api("DELETE", "todo/" + t.id), "To-do deleted"); } });
}

// ---- appearance (kept on this device by theme.js; colours and font lists are in style.css)
const THEMES = [["auto", "Match my device", "Light by day, dark by night if your device does that"], ["light", "Light", "Cool grey and navy"], ["paper", "Paper", "Bright white, black text"], ["sky", "Sky", "Pale blue and white"], ["cream", "Cream", "Warm ivory and brown"], ["lavender", "Lavender", "Pale lilac and violet"], ["sage", "Sage", "Soft green"], ["blush", "Blush", "Warm pink and berry"],
  ["dark", "Dark", "Charcoal and pale blue"], ["pine", "Pine", "Deep green"], ["plum", "Plum", "Deep purple"]];
const FONTS = [["standard", "Standard", "Clean and neutral"], ["friendly", "Friendly", "Softer, rounder letters"], ["classic", "Classic", "Like a printed book"], ["elegant", "Elegant", "Lighter, with more flourish"], ["clear", "Clear", "Wide letters, easy to read"]];
function appearance() {
  const now = document.documentElement.dataset;
  const pick = (key, [id, name, about], attrs, sample) => h("label", { class: "pick" },
    h("input", { type: "radio", name: key, value: id, checked: now[key] === id, onchange: () => look.set(key, id) }), h("span", { class: "sample", "aria-hidden": "true", ...attrs }, sample),
    h("span", { class: "say" }, h("b", {}, name), h("span", { class: "soft small" }, about)));
  const mini = () => [h("span", { class: "s-card" }, h("span", { class: "s-line" }), h("span", { class: "s-bar" }, ["covered", "temporary", "exposed"].map(c => h("i", { style: { background: `var(--${c})` } })))), h("span", { class: "s-btn" })];
  return [h("div", { class: "head" }, h("h1", {}, "Appearance")), h("div", { class: "stack" },
    h("p", { class: "soft" }, "Saved on this device only, so you can each have your own look."),
    h("section", { class: "card stack" }, h("h2", {}, "Theme"), h("div", { class: "picks" }, THEMES.map(t => pick("theme", t, t[0] === "auto" ? { class: "sample halves" } : { "data-look": t[0] },
      t[0] === "auto" ? ["light", "dark"].map(x => h("span", { "data-look": x }, mini())) : mini())))),
    h("section", { class: "card stack" }, h("h2", {}, "Font"), h("div", { class: "picks" }, FONTS.map(f => pick("font", f, { class: "sample words", "data-font": f[0] }, [h("b", {}, "Our home"), h("span", {}, "£120,000")]))),
      h("p", { class: "soft small" }, "These use fonts already on your device, so they can look a little different on a phone.")))];
}

// ---- settings
function settings() {
  const s = S.settings, r = S.refresh, failed = r ? r.results.filter(x => !x.ok) : [];
  const nameBox = k => h("input", { value: s[k], maxlength: 30, onchange: e => act(() => api("POST", "settings", { [k]: e.target.value }), "Saved") });
  const update = h("div", { class: "stack tight" });
  const only = h("p", { class: "soft" }, "Change this on the computer that runs the app.");
  return [h("div", { class: "head" }, h("h1", {}, "Settings"), h("button", { class: "btn only-phone", onclick: () => go("appearance") }, "Appearance")), h("div", { class: "stack" },
    h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Language", lang.now === "ko" ? " / Language" : " / 언어"), langPicker()), h("p", { class: "soft small" }, "Each device remembers its own choice, so you can each use a different language. ", "Names of banks, schools and places stay in English, and so does anything you typed yourselves.")),
    h("section", { class: "card stack" }, h("h2", {}, "Your names"), h("div", { class: "grid2", style: { "max-width": "480px" } }, field("First person", nameBox("name_a")), field("Second person", nameBox("name_b")))),
    h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Bank data"), h("button", { class: "btn", disabled: !!S.progress, onclick: refreshNow }, S.progress ? `Refreshing ${S.progress.done}/${S.progress.total}` : "Refresh now")),
      h("div", { style: { "max-width": "240px" } }, field("Check sources", select([["1", "Every day"], ["7", "Every week"], ["30", "Every month"], ["0", "Only when I ask"]], String(s.every_days), { onchange: e => act(() => api("POST", "settings", { every_days: +e.target.value }), "Saved") }), "Runs while the app is open.")),
      r ? [h("p", {}, `Last checked ${nice(r.at.slice(0, 10))} at ${r.at.slice(11)}. ${r.results.length - failed.length} of ${r.results.length} sources worked.`),
        failed.length > 0 && h("p", { class: "soft" }, "Where a source fails, the last good figures stay in place. You can paste a report link or type figures in from the bank's page."),
        h("details", {}, h("summary", {}, "What happened"), h("table", { class: "small", style: { "margin-top": "8px" } }, h("tbody", {}, [...failed, ...r.results.filter(x => x.ok)].map(x => h("tr", {}, h("td", {}, x.name), h("td", {}, x.ok ? "Worked" : h("b", {}, "Failed")), h("td", { class: "soft", style: { "overflow-wrap": "anywhere" } }, x.detail))))))]
        : h("p", { class: "soft" }, "Not checked yet. The app is using the figures it came with.")),
    h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "School data"), h("button", { class: "btn", disabled: !!S.homes.busy, onclick: () => act(() => api("POST", "schools", {}), "Updating the school list") }, "Update now")),
      h("div", { style: { "max-width": "240px" } }, field("Check for new data", select([["7", "Every week"], ["30", "Every month"], ["90", "Every three months"], ["0", "Only when I ask"]], String(s.schools_days), { onchange: e => act(() => api("POST", "settings", { schools_days: +e.target.value }), "Saved") }), "Runs while the app is open.")),
      h("p", {}, S.homes.busy ? S.homes.busy + "…" : S.homes.checked ? `Last checked ${nice(S.homes.checked.at)}.` : `The school list is dated ${nice(S.homes.as_of)}.`), S.homes.checked?.problem && h("p", { class: "note" }, S.homes.checked.problem),
      h("p", { class: "soft small" }, "Covers the school list, exam results, Ofsted inspections and the fees at schools on your list. Results files from the ISC still need the button on the Homes & schools page, because its site only gives them to a person in a browser.")),
    h("section", { class: "card stack" }, h("h2", {}, "Use on your other devices"), !S.local ? only : [
      h("p", { class: "soft" }, "Turn this on to open the app from phones and computers on your home network. They need the PIN; this computer does not. Traffic is not encrypted, so only use it on a network you trust."),
      h("form", { class: "row", onsubmit: e => { e.preventDefault(); const pin = e.target.pin.value; act(() => api("POST", "settings", { pin }), "PIN saved"); } }, h("input", { type: "password", name: "pin", autocomplete: "new-password", "aria-label": "PIN", placeholder: S.has_pin ? "New PIN" : "Choose a PIN (6+ characters)", minlength: 6, required: true, style: { width: "250px" } }), h("button", { class: "btn" }, S.has_pin ? "Change PIN" : "Set PIN")),
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: s.sharing, onchange: async e => { const on = e.target.checked; const x = await act(() => api("POST", "settings", { sharing: on })); if (x?.restarting) waitForRestart(on ? "Sharing is on" : "Sharing is off"); } }), "Share on this network"),
      s.sharing && h("div", {}, h("p", {}, "On the other device, open:"), S.addresses.map(x => h("p", {}, h("b", {}, x))), h("p", { class: "soft small" }, "If it does not load: in Windows, open Settings > Network & internet, choose your home network and set it to Private. Then allow Python on private networks in Windows Firewall."))]),
    S.local && h("section", { class: "card stack" }, h("h2", {}, "Move to another computer"),
      h("p", { class: "soft" }, "A transfer file holds everything: accounts, calendar, to-dos, shortlist, reports and the private school results you loaded. Install Couple Hub on the other computer, then load the file there. The two copies do not stay in step afterwards."),
      h("div", { class: "row" }, h("a", { class: "btn", href: "/api/transfer", download: "" }, "Save a transfer file"), h("label", { class: "btn", tabindex: 0 }, "Load a transfer file", h("input", { type: "file", accept: ".couplehub", hidden: true, onchange: async e => {
        const f = e.target.files[0]; e.target.value = "";
        if (!f || !ask("Replace everything in this copy with the transfer file? A backup of what is here now is kept in the data folder.")) return;
        try { const r = await fetch("/api/transfer", { method: "POST", body: f }), d = await r.json(); if (!r.ok) throw new Error(d.error); toast("Loaded. Restarting…"); waitForRestart("Everything has been loaded", true); } catch (x) { toast(x.message); } } }))),
      h("p", { class: "soft small" }, "The file is not locked and includes your account balances, so keep it somewhere private, such as your own cloud storage or a USB stick. Never put it on GitHub.")),
    S.local && S.windows && h("section", { class: "card stack" }, h("h2", {}, "Desktop shortcut"), h("p", { class: "soft" }, "Start Couple Hub by double-clicking its logo on your desktop. If you move the app's folder, add the shortcut again."),
      h("div", {}, h("button", { class: "btn", onclick: async e => { const b = e.currentTarget; b.disabled = true; await act(() => api("POST", "shortcut", {}), "Added to your desktop"); b.disabled = false; } }, "Add to desktop"))),
    h("section", { class: "card stack" }, h("h2", {}, "Updates"), h("p", {}, `You have version ${S.version}.`), !S.local ? only : [
      h("form", { class: "row", onsubmit: e => { e.preventDefault(); act(() => api("POST", "settings", { repo: e.target.repo.value, branch: e.target.branch.value }), "Saved"); } }, h("input", { name: "repo", "aria-label": "GitHub repository", placeholder: "GitHub repository, e.g. yourname/couple-hub", value: s.repo, style: { flex: "1 1 280px" } }), h("input", { name: "branch", "aria-label": "Branch", value: s.branch, style: { width: "110px" } }), h("button", { class: "btn" }, "Save")),
      h("div", { class: "row" }, h("button", { class: "btn", disabled: !s.repo, onclick: async e => {
        const b = e.currentTarget; b.disabled = true; update.replaceChildren(tr("Checking…"));
        try { const x = await api("POST", "update/check"); update.replaceChildren(x.available ? h("div", { class: "row" }, h("span", {}, `Version ${x.latest} is available.`), h("button", { class: "btn main", onclick: () => install(() => api("POST", "update/apply")) }, "Install and restart")) : `Version ${x.latest} is the latest.`); }
        catch (x) { update.replaceChildren(tr(x.message)); }
        b.disabled = false;
      } }, "Check for updates"),
        h("label", { class: "btn", tabindex: 0 }, "Install from a zip file", h("input", { type: "file", accept: ".zip", hidden: true, onchange: e => { const f = e.target.files[0]; if (f && ask(`Install ${f.name}? Only use a copy of Couple Hub you trust.`)) install(async () => { const x = await fetch("/api/update/upload", { method: "POST", body: f }); const d = await x.json(); if (!x.ok) throw new Error(d.error); return d; }); } }))), update,
      h("p", { class: "soft small" }, "Updates are tested before they replace anything. Your accounts, calendar and to-dos stay on this computer in the data folder, with a backup taken each time. The repository has to be public.")]))];
  async function install(fn) { update.replaceChildren(tr("Installing…")); try { const r = await fn(); update.replaceChildren(tr("Restarting…")); waitForRestart(`Updated to version ${r.version}`, true); } catch (e) { update.replaceChildren(h("p", { class: "note" }, e.message)); } }
}
async function waitForRestart(msg, reload) {
  toast("Restarting…");
  await new Promise(r => setTimeout(r, 3000));
  for (let i = 0; i < 40; i++) {
    try { await load(); if (reload) location.reload(); toast(msg); return; } catch { await new Promise(r => setTimeout(r, 1000)); }
  }
  toast("The app has not come back. Close its window and open start.bat again.");
}

function loginPage() {
  S = null;
  $("#app").replaceChildren(h("form", { class: "login stack", onsubmit: async e => { e.preventDefault(); try { await api("POST", "login", { pin: e.target.pin.value }); await load(); } catch (x) { toast(x.message); } } },
    h("img", { src: "icon.svg", alt: "", width: 56, height: 56 }), h("h1", {}, "Couple Hub"), langPicker(), field("PIN", h("input", { type: "password", name: "pin", autocomplete: "current-password", autofocus: true, required: true }), "Set in Settings on the computer that runs the app."), h("button", { class: "btn main" }, "Open")));
}

// ---- keep both of your screens in step
let polling;
async function poll() {
  clearTimeout(polling);
  if (S && !document.hidden) {
    try {
      const r = await api("GET", "rev"), busy = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName) || $("#dialog").open || tipFor?.card || $(":popover-open") || [...document.querySelectorAll("main form input:not([type=hidden],[type=checkbox]), main input[type=search]")].some(i => i.value && i.value !== i.defaultValue && !["repo", "branch"].includes(i.name) && document.activeElement === i || ["title", "postcode"].includes(i.name) && i.value);
      if (!busy && (r.rev !== S.rev || JSON.stringify(r.progress) !== JSON.stringify(S.progress) || r.homes_busy !== S.homes.busy)) await load();
    } catch { /* offline: try again next time */ }
  }
  polling = setTimeout(poll, S?.progress || S?.homes.busy ? 2000 : 8000);
}

// ---- tooltips for anything with data-tip
let tipFor = null;
const hideTip = () => { tipFor = null; $("#tip").hidden = true; };
function tip(e) {
  const el = e.target.closest?.("[data-tip]"), t = $("#tip");
  if (el?.card && e.pointerType === "touch") return;
  t.hidden = !el;
  if (!el) { tipFor = null; return; }
  ($("#dialog").open ? $("#dialog") : document.body).append(t);
  if (el !== tipFor) { tipFor = el; t.className = el.card ? "facts-tip" : ""; t.replaceChildren(el.card ? el.card() : el.dataset.tip); }
  const r = el.getBoundingClientRect(), beside = el.card && r.left > t.offsetWidth + 24;      // a school's card sits beside its list, not over it
  if (beside) { t.style.left = r.left - t.offsetWidth - 12 + "px"; t.style.top = Math.max(8, Math.min(r.top, innerHeight - t.offsetHeight - 8)) + "px"; return; }
  const x = e.clientX || r.left + r.width / 2, y = e.clientY || r.top;
  t.style.left = Math.max(8, Math.min(x + 12, innerWidth - t.offsetWidth - 8)) + "px";
  t.style.top = Math.max(8, y - t.offsetHeight - 12 < 4 ? Math.min(y + 18, innerHeight - t.offsetHeight - 8) : y - t.offsetHeight - 12) + "px";
}
document.addEventListener("pointermove", tip);
document.addEventListener("focusin", tip);
document.addEventListener("focusout", hideTip);
$("#dialog").addEventListener("close", () => { document.body.append($("#tip")); hideTip(); });
window.addEventListener("hashchange", () => { const p = location.hash.slice(1); if (p !== ui.page) { ui.page = p; render(); } });

load().then(poll).catch(e => { if (e.message !== "signed out") $("#app").replaceChildren(h("p", { class: "login" }, "Can't reach the app. Check its window is still open, then reload this page.")); else poll(); });
