"use strict";
/* Homes & schools: map, filters, shortlist and journey times. Loaded before app.js and uses its helpers. */

const STAGES = [["", "Any age"], ["p", "Primary"], ["ponly", "Primary only"], ["s", "Secondary"], ["sonly", "Secondary only"], ["ps", "All-through (primary and secondary)"], ["n", "Nursery classes"], ["x", "Sixth form"]];
const STATUS = [["considering", "Considering"], ["booked", "Visit booked"], ["visited", "Visited"], ["applying", "Applying"], ["out", "Ruled out"]];
const NO_FILTERS = { shade: "", home: "", stage: "", type: "", sex: "", faith: "", within: "", ofsted: "", sort: "", find: "", special: false, selective: false, boarding: false };
const H = { list: null, as_of: null, filters: { ...NO_FILTERS }, map: null };
try { H.filters = { ...NO_FILTERS, ...JSON.parse(localStorage.schoolFilters || "{}"), find: "" }; } catch { /* no saved filters */ }

const miles = (a, b) => {
  const r = Math.PI / 180, x = Math.sin((b.lat - a.lat) * r / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin((b.lon - a.lon) * r / 2) ** 2;
  return 7917.5 * Math.asin(Math.sqrt(x));
};
const has = (s, k) => (s.stages || "").includes(k);
const isPrivate = s => !!s.private;
const kindOf = s => s.special ? "special" : s.private ? "private" : "state";
const typeText = s => (s.private ? "Private" : "State") + (s.special ? ", special or alternative" : s.selective && !s.private ? ", selective" : "");
const sexText = s => ({ girls: "Girls", boys: "Boys" })[s.sex] || "Mixed";
const ages = s => s.lo != null && s.hi != null ? `Ages ${s.lo}–${s.hi}` : "Ages not listed";
const listed = urn => S.homes.shortlist.find(x => x.urn === urn);
const school = urn => H.byUrn?.get(urn);
const home = () => S.homes.places.find(p => String(p.id) === String(H.filters.home));

function matches(s) {
  const f = H.filters, st = f.stage, text = f.find.trim().toLowerCase();
  if (s.special && !f.special) return false;
  if (f.type && (f.type === "private") !== isPrivate(s)) return false;
  if (st === "ponly" ? !has(s, "p") || has(s, "s") : st === "sonly" ? !has(s, "s") || has(s, "p") : st === "ps" ? !(has(s, "p") && has(s, "s")) : st && !has(s, st)) return false;
  if (f.sex && s.sex !== f.sex) return false;
  if (f.faith === "none" ? s.faith : f.faith === "any" && !s.faith) return false;
  if (f.selective && !s.selective) return false;
  if (f.boarding && !s.boarding) return false;
  if (text && !`${s.name} ${s.postcode} ${s.borough}`.toLowerCase().includes(text)) return false;
  if (f.ofsted && !ofstedFine(s)) return false;
  return !(f.within && home() && miles(home(), s) > +f.within);
}

async function loadSchools() {
  if (H.loading || H.version === S.homes.version) return;
  H.loading = true; H.failed = null;
  try {
    const d = await api("GET", "schools");
    H.list = d.schools; H.version = d.version; H.averages = d.averages; H.byUrn = new Map(d.schools.map(s => [s.urn, s]));
  } catch (e) { H.failed = e.message; }
  H.loading = false;
  if (ui.page === "homes" && !H.failed) render();
}

function homes() {
  if (H.version !== S.homes.version && !H.failed) loadSchools();
  if (!home()) H.filters.home = S.homes.places[0] ? String(S.homes.places[0].id) : "";
  const top = h("div", { class: "head" }, h("h1", {}, "Homes & schools"), S.homes.busy && h("span", { class: "soft", role: "status" }, S.homes.busy + "…"));
  if (!H.list) return [top, h("p", { class: "soft" }, H.failed || "Loading London's schools…")];
  setTimeout(drawResults);
  fillFees();
  return [top, h("div", { class: "stack" },
    S.homes.error && h("div", { class: "note row between" }, h("span", {}, S.homes.error), h("button", { class: "btn", onclick: () => act(() => api("POST", "journeys", {})) }, "Try again")),
    placesCard(), h("section", { class: "card stack" }, filterRow(), h("div", { class: "mapgrid" }, mapBox(), h("div", { class: "results", id: "results" }))), shortlistCard(), reportsCard(), iscCard(), topCard(),
    h("p", { class: "soft small row" }, `School list dated ${nice(S.homes.as_of)}, from the government's Get Information About Schools register. Results are from the Department for Education, and inspections are from Ofsted, up to ${nice(S.homes.ofsted_as_of)}.`,
      h("button", { class: "btn plain", disabled: !!S.homes.busy, onclick: () => act(() => api("POST", "schools", {}), "Updating the school list") }, "Update the list")))];
}

// ---- places you might live
function placesCard() {
  return h("section", { class: "card stack" }, h("h2", {}, "Places you might live"),
    S.homes.places.length > 0 && h("div", { class: "row" }, S.homes.places.map(p => h("button", { class: "place", "aria-pressed": String(p === home()), onclick: () => { H.filters.home = String(p.id); keepFilters(); render(); H.map?.flyTo({ center: [p.lon, p.lat], zoom: 13 }); } },
      h("b", {}, raw(p.title)), h("span", { class: "soft small" }, [p.codes ? p.codes.filter(c => c !== p.title).join(", ") : p.title !== p.postcode && p.postcode, p.area].filter(Boolean).join(", "))))),
    h("form", { class: "row", onsubmit: async e => { e.preventDefault(); const f = e.target, r = await act(() => api("POST", "places", { places: f.places.value })); if (r?.missed?.length) toast(r.missed.join(" ")); if (r?.ids) { H.filters.home = String(r.ids[0]); keepFilters(); render(); const p = home(); if (p) H.map?.flyTo({ center: [p.lon, p.lat], zoom: 13 }); } } },
      h("input", { name: "places", "aria-label": "Areas or postcodes", placeholder: "Area or postcode, e.g. Chiswick, Richmond", required: true, maxlength: 200, autocomplete: "off", style: { width: "330px", "max-width": "100%" } }), h("button", { class: "btn main" }, "Add"),
      home() && h("button", { type: "button", class: "btn", onclick: () => placeDialog(home()) }, `Edit ${home().title}`)),
    h("p", { class: "soft small" }, "For an area, the app fills in its postcodes and measures journeys from its centre. Only the area or postcode goes to postcodes.io, and only its location goes to Transport for London."));
}
function placeDialog(p) {
  formDialog("Edit place", [h("div", { class: "grid2" }, field("Name", h("input", { name: "title", maxlength: 60, value: p.title })), field("Area or postcode", h("input", { name: "postcode", required: true, maxlength: 60, value: p.postcode }), p.codes && `Centre of ${p.codes.join(", ")}`)),
    field("Notes", h("textarea", { name: "notes", rows: 3, value: p.notes || "" }))], d => api("POST", "place/" + p.id, d),
    { remove: async () => { if (ask(`Remove ${p.title}?`)) { closeDialog(); await act(() => api("DELETE", "place/" + p.id), "Place removed"); } } });
}

// ---- filters
function keepFilters() { try { localStorage.schoolFilters = JSON.stringify(H.filters); } catch { /* not saved */ } }
function filterRow() {
  const f = H.filters, set = (k, v) => { f[k] = v; keepFilters(); drawResults(); };
  const pick = (k, options, label) => h("label", { class: "f" }, label, select(options, f[k], { onchange: e => set(k, e.target.value) }));
  const tick = (k, label) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: f[k], onchange: e => set(k, e.target.checked) }), label);
  return h("div", { class: "stack", style: { gap: "12px" } }, h("div", { class: "filters" },
    pick("stage", STAGES, "Age"), pick("type", [["", "State and private"], ["state", "State only"], ["private", "Private only"]], "Type"),
    pick("sex", [["", "Any"], ["mixed", "Mixed"], ["girls", "Girls"], ["boys", "Boys"]], "Pupils"), pick("faith", [["", "Any"], ["none", "No faith"], ["any", "Faith schools"]], "Faith"),
    home() && pick("within", [["", "Any distance"], ["0.5", "Within ½ mile"], ["1", "Within 1 mile"], ["2", "Within 2 miles"], ["3", "Within 3 miles"], ["5", "Within 5 miles"]], "From " + home().title),
    pick("ofsted", [["", "Any or none"], ["fine", "Nothing below Good or Expected"]], "Ofsted"),
    pick("sort", [["", "Nearest first"], ["rating", "Rating"], ["k2", "Primary results"], ["k4", "GCSE results"], ["k5", "A-level results"]], "Order by"),
    h("label", { class: "f" }, "Search", h("input", { type: "search", placeholder: "Name, postcode or borough", value: f.find, oninput: e => { f.find = e.target.value; drawResults(); } }))),
  h("div", { class: "row between" }, h("div", { class: "row", style: { gap: "8px 20px" } }, tick("selective", "Listed as selective"), tick("boarding", "Boarding"), tick("special", "Include special and alternative schools")),
    h("button", { class: "btn plain", onclick: () => { H.filters = { ...NO_FILTERS, home: f.home, shade: f.shade }; keepFilters(); render(); } }, "Clear filters")));
}

// ---- results list and dots (redrawn on their own, so typing in a filter is never interrupted)
function drawResults() {
  const box = $("#results");
  if (!box || !H.list) return;
  const from = home() || (H.map ? { lat: H.map.getCenter().lat, lon: H.map.getCenter().lng } : { lat: 51.5074, lon: -0.1278 });
  const found = H.list.filter(matches).map(s => [s, miles(from, s)]).sort((a, b) => a[1] - b[1]);
  const by = SORTS[H.filters.sort];
  if (by) found.sort((a, b) => (by(b[0]) ?? -1) - (by(a[0]) ?? -1));
  box.replaceChildren(h("p", { class: "soft small", role: "status" }, found.length ? `${found.length.toLocaleString("en-GB")} school${found.length === 1 ? "" : "s"}${found.length > 40 ? (by ? ", top 40 shown" : home() ? `, nearest 40 to ${home().title} shown` : ", nearest 40 to the middle of the map shown") : ""}` : "No schools match. Try fewer filters."),
    h("ul", { class: "list" }, found.slice(0, 40).map(([s, d]) => h("li", { card: () => factCard(s) }, h("span", { class: "rated" }, rate(s).score != null ? chip(rate(s).score) : s.special ? null : h("span", { class: "score none" }, "–")), h("span", { class: "grow" }, h("button", { class: "linkish key", style: { "--k": `var(--${kindOf(s)})` }, onclick: () => schoolDialog(s.urn) }, s.name),
      h("div", { class: "soft small" }, [ages(s), typeText(s), s.sex !== "mixed" && sexText(s), s.faith, home() && d.toFixed(1) + " miles"].filter(Boolean).join(" · ")), h("div", { class: "soft small" }, [ofstedShort(s), headline(s)].filter(Boolean).join(" · "))), star(s)))));
  H.found = found.map(x => x[0]);
  drawDots();
}
function star(s) {
  const mine = listed(s.urn);
  return h("button", { class: "star", "aria-pressed": String(!!mine), "aria-label": `${mine ? "Remove from" : "Add to"} shortlist: ${s.name}`, "data-tip": mine ? "On your shortlist" : "Add to shortlist",
    onclick: async e => { e.currentTarget.disabled = true; if (mine && (mine.notes || mine.status !== "considering" || mine.fee || mine.visit != null || mine.leavers != null || mine.standards || mine.press?.length) && !ask(`Remove ${s.name} and its notes from your shortlist?`)) { e.target.disabled = false; return; } await act(() => mine ? api("DELETE", "school/" + mine.id) : api("POST", "school", { urn: s.urn })); } }, mine ? "★" : "☆");
}

// ---- the map
const shade = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const BANDS = [[9, "9 to 10"], [7, "7 to 8.9"], [5, "5 to 6.9"], [3, "3 to 4.9"], [1, "Below 3"]], bandOf = v => v == null ? 0 : BANDS.find(b => v >= b[0])[0];
const DOT = { 9: "#1d8a4a", 7: "#8cc152", 5: "#f0c330", 3: "#ee8a3a", 1: "#d13b3b", 0: "#97a1ab" };
const dotColour = () => H.filters.shade ? ["match", ["get", "band"], ...[9, 7, 5, 3, 1].flatMap(b => [b, DOT[b]]), DOT[0]] : ["match", ["get", "kind"], "private", shade("--private"), "special", shade("--special"), shade("--state")];
const mapStyle = () => `https://tiles.openfreemap.org/styles/${["dark", "pine", "plum"].includes(document.documentElement.dataset.look) ? "dark" : "positron"}`;
function mapBox() {
  if (!H.box) { H.box = h("div", { class: "mapbox" }, h("p", { class: "soft mapnote" }, "Loading the map…")); startMap(); }
  else if (H.map) {
    if (H.style !== mapStyle()) { H.style = mapStyle(); H.map.setStyle(H.style); }
    setTimeout(() => { H.map.resize(); drawHomes(); });
  }
  const recolour = v => { H.filters.shade = v; keepFilters(); if (H.ready) for (const l of ["dots", "mine"]) H.map.setPaintProperty(l, "circle-color", dotColour()); render(); };
  return h("div", { class: "stack tight" }, H.box, h("div", { class: "legend" }, seg([["", "Type"], ["rating", "Rating"]], H.filters.shade, recolour, "Colour the map by"), H.filters.shade ? [...BANDS, [0, "Not rated"]].map(([b, t]) => h("span", { style: { "--k": DOT[b] } }, t)) : [["state", "State"], ["private", "Private"], ["special", "Special or alternative"]].filter(([k]) => k !== "special" || H.filters.special).map(([k, t]) => h("span", { style: { "--k": `var(--${k})` } }, t)), h("span", { class: "ringkey" }, "On your shortlist")));
}
async function startMap() {
  try {
    const lib = H.lib = await import("/vendor/maplibre-gl.mjs");
    lib.setWorkerUrl(new URL("/vendor/maplibre-gl-worker.mjs", location).href);
    const at = home(), el = h("div", { class: "mapcanvas" });
    H.box.append(el);
    H.style = mapStyle();
    const map = new lib.Map({ container: el, style: H.style, center: at ? [at.lon, at.lat] : [-0.118, 51.509], zoom: at ? 13 : 9.6, maxBounds: [[-1.2, 51.0], [0.9, 52.0]], dragRotate: false, pitchWithRotate: false, cooperativeGestures: innerWidth < 860 });
    map.touchZoomRotate.disableRotation();
    map.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new lib.ScaleControl({ unit: "imperial" }));
    H.map = map;
    map.on("style.load", () => {
      map.addSource("schools", { type: "geojson", data: H.dots || { type: "FeatureCollection", features: [] } });
      const size = extra => ["interpolate", ["linear"], ["zoom"], 9, 2 + extra, 12, 4.5 + extra, 15, 8 + extra];
      const paint = { "circle-color": dotColour(), "circle-stroke-color": shade("--card") };
      map.addLayer({ id: "dots", type: "circle", source: "schools", filter: ["!", ["get", "mine"]], paint: { ...paint, "circle-radius": size(0), "circle-stroke-width": 1 } });
      map.addLayer({ id: "mine", type: "circle", source: "schools", filter: ["get", "mine"], paint: { ...paint, "circle-radius": size(3), "circle-stroke-width": 3, "circle-stroke-color": shade("--ink") } });
      H.box.querySelector(".mapnote")?.remove();
      H.ready = true;
      drawDots(); drawHomes();
    });
    const label = new lib.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
    for (const layer of ["dots", "mine"]) {
      map.on("click", layer, e => { label.remove(); schoolDialog(e.features[0].properties.urn); });
      map.on("mousemove", layer, e => { const s = school(e.features[0].properties.urn); if (!s) return; map.getCanvas().style.cursor = "pointer"; label.setLngLat([s.lon, s.lat]).setText(`${s.name}. ${rate(s).score != null ? "Rated " + rate(s).score.toFixed(1) + ". " : ""}${ages(s)}, ${typeText(s).toLowerCase()}`).addTo(map); });
      map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; label.remove(); });
    }
    map.on("moveend", () => { if (!home()) drawResults(); });
    map.on("error", e => { if (!H.ready) { const n = H.box.querySelector(".mapnote"); if (n) n.textContent = tr("The map could not load. Check the internet connection. The list still works."); } console.warn("Map:", e.error?.message); });
  } catch (e) { console.warn(e); const n = H.box.querySelector(".mapnote"); if (n) n.textContent = tr("This browser could not show the map. The list still works."); }
}
function drawDots() {
  const mine = new Set(S.homes.shortlist.filter(x => x.status !== "out").map(x => x.urn));
  const show = [...(H.found || [])];
  for (const u of mine) if (school(u) && !show.includes(school(u))) show.push(school(u));    // the shortlist stays on the map whatever the filters
  H.dots = { type: "FeatureCollection", features: show.map(s => ({ type: "Feature", geometry: { type: "Point", coordinates: [s.lon, s.lat] }, properties: { urn: s.urn, kind: kindOf(s), band: bandOf(rate(s).score), mine: mine.has(s.urn) } })) };
  if (H.ready) H.map.getSource("schools")?.setData(H.dots);
}
function drawHomes() {
  if (!H.map) return;
  (H.pins || []).forEach(p => p.remove());
  H.pins = S.homes.places.map(p => new H.lib.Marker({ element: h("div", { class: "pin" + (p === home() ? " on" : "") }, h("span", {}, raw(p.title))), anchor: "bottom" }).setLngLat([p.lon, p.lat]).addTo(H.map));
}

// ---- one school
function reportLink(s) {
  return s.inspector === "ISI" ? link("https://www.isi.net/reports/", "Search ISI reports") : link("https://reports.ofsted.gov.uk/search?q=" + s.urn, "Ofsted reports");
}
function trip(p, urn, brief) {
  const t = S.homes.travel[`${p.postcode}|${urn}`];
  if (!t) return S.homes.busy ? "Finding…" : "Not found yet";
  if (brief) return t.transit ? `${t.transit.min} min by public transport${t.walk != null && t.walk <= 45 ? `, ${t.walk} min on foot` : ""}` : t.walk != null ? `${t.walk} min on foot` : "No route found";
  return [h("b", {}, t.transit ? `${t.transit.min} min` : "No route found"), t.walk != null && (!t.transit || t.walk <= t.transit.min + 20) && !/^walk \d+ min$/.test(t.transit?.how || "") && ` or ${t.walk} min walk`, t.transit && h("div", { class: "soft small" }, t.transit.how)];
}
const STAGE_WORDS = { k2: "Age 11: ", k4: "GCSE: ", k5: "A level: " };
function schoolDialog(urn) {
  const s = school(urn), mine = listed(urn);
  if (!s) return;
  const r = rate(s), row = (k, v) => v && h("tr", {}, h("td", { class: "soft" }, k), h("td", {}, v)), more = (t, ...kids) => h("details", {}, h("summary", {}, t), h("div", { class: "stack", style: { "margin-top": "10px" } }, kids));
  const feeCell = feeBox(s, true);
  if (wantsFee(s)) getFee(s);
  const shut = () => { closeDialog(); };
  formDialog(h("span", { class: "titled" }, chip(r.score), h("span", {}, s.name)), [
    h("p", { class: "soft" }, [`Ages ${s.lo}–${s.hi}`, typeText(s), sexText(s), s.boarding && "Boarding", s.faith].filter(Boolean).join(" · ")),
    s.closing && h("p", { class: "note" }, "This school is due to close."), flagged(s, mine) && h("p", { class: "note" }, "Its latest inspection found standards that were not met. Read the report before relying on the rating."),
    h("table", { class: "small" }, h("tbody", {},
      row("Results", stagesOf(s).map(k => h("div", {}, h("span", { class: "soft" }, STAGE_WORDS[k]), cell(s, k, true)))),
      row("Inspection", [ofstedShort(s) || (s.inspector === "ISI" ? "By the Independent Schools Inspectorate" : "No grades on record"), " · ", reportLink(s)]),
      s.private && row("Fees", feeCell),
      S.homes.places.length > 0 && row("Journey", S.homes.places.map(p => h("div", {}, h("span", { class: "soft" }, raw(p.title + ": ")), mine ? trip(p, urn, true) : miles(p, s).toFixed(1) + " miles"))),
      row("Where", [[s.address, s.postcode].filter(Boolean).join(", "), s.web && h("div", {}, link(s.web, "School website"))]))),
    more("Why this rating", ratingTable(s, mine)),
    stagesOf(s).length > 0 && more("Results by year", resultsBlock(s)),
    (s.ofsted || s.pupils) && more("Inspection and school details", ofstedBlock(s), h("table", { class: "small" }, h("tbody", {}, row("Kind", s.kind), row("Borough", s.borough), row("Pupils", s.pupils && s.pupils.toLocaleString("en-GB") + (s.places ? ` (room for ${s.places.toLocaleString("en-GB")})` : "")), row("Free school meals", s.fsm != null && s.fsm + "%"), row("Official record", link("https://get-information-schools.service.gov.uk/Establishments/Establishment/Details/" + urn, "Open"))))),
    mine && [h("div", { class: "grid2" }, field("Status", select(STATUS, mine.status, { name: "status" })), markBox("visit", mine, "Your mark after visiting")),
      field("Your notes", h("textarea", { name: "notes", rows: 2, value: mine.notes || "" })), s.private && more("Correct the fees, or add what the app can't look up", privateFields(s, mine))],
    h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: () => { shut(); eventDialog({ title: tr("Visit " + s.name), notes: [s.address, s.postcode].filter(Boolean).join(", ") }); } }, "Add a visit"),
      h("button", { type: "button", class: "btn", onclick: () => { shut(); act(() => api("POST", "report", inEnglish(() => schoolReport(s))), "Report saved under your shortlist"); } }, "Save a report"))],
    d => api("POST", mine ? "school/" + mine.id : "school", { ...mine, ...d, ...(mine && s.private ? { press: [0, 1, 2].map(i => ({ name: d["press" + i], year: d["year" + i], url: d["url" + i] })) } : {}), urn }), { button: mine ? "Save" : "Add to shortlist",
      remove: mine && (async () => { if (ask(`Remove ${s.name} and its notes from your shortlist?`)) { closeDialog(); await act(() => api("DELETE", "school/" + mine.id), "Removed from your shortlist"); } }) });
}
const stagesOf = s => [s.k2 && "k2", (s.k4 || iscLatest(s, "gcse")) && "k4", (s.k5 || iscLatest(s, "alevel") || iscLatest(s, "ib")) && "k5"].filter(Boolean);

// ---- fees: your own figure first, then the range read from the school's website
const VAT = { inc: "including VAT", ex: "including VAT", none: "no VAT", unknown: "check whether VAT is included" };
function feesFor(s, x) {
  if (x?.fee) return { lo: termly(x), hi: termly(x), vat: x.fee_vat, url: x.fee_url, note: x.fee_for, own: true };
  return S.homes.fees[s.urn] || null;
}
const range = (a, b) => a === b ? gbp(a) : `${gbp(a)} to ${gbp(b)}`;
function feeText(s, x) {
  const f = feesFor(s, x);
  if (!f) return !s.web ? "No website on record" : H.done?.has(s.urn) ? "Could not look up the fees" : "Looking on the school's website…";
  if (f.lo == null) return f.url ? ["The app could not read the figures. ", link(f.url, "Open the fees page")] : "No fees page found on its website";
  return [h("b", {}, range(f.lo * 3, f.hi * 3)), ` a year, ${VAT[f.vat] || VAT.unknown}`, h("div", { class: "soft small" }, `${range(f.lo, f.hi)} a term. ${f.own ? (f.note ? f.note + ". " : "") + "Your figure. " : `Read automatically on ${nice(f.at)}, so check it. `}`, f.url && link(f.url, "Fees page"))];
}
// Looking fees up: each school's own site is asked once, a few schools at a time, and every place showing that fee is then filled in
const wantsFee = s => s?.private && !s.special && s.web && !feesFor(s, listed(s.urn)) && !(H.asked ||= new Set()).has(s.urn);
async function getFee(s) {
  H.asked.add(s.urn);
  try { S.homes.fees[s.urn] = (await api("POST", "fees", { urn: s.urn })).fees; } catch { /* shown as not found */ }
  (H.done ||= new Set()).add(s.urn);
  for (const box of document.querySelectorAll(`[data-fee="${s.urn}"]`)) box.replaceWith(feeBox(s, box.dataset.full));
}
async function fillFees() {
  H.filling ||= 0;
  while (H.filling < 3) {
    const s = ui.page === "homes" && [...S.homes.shortlist.filter(x => x.status !== "out").map(x => school(x.urn)), ...(H.topShown || [])].find(wantsFee);
    if (!s) return;
    H.filling++;
    getFee(s).finally(() => { H.filling--; fillFees(); });
  }
}
function feeBox(s, full) {      // full: with the termly figure and where it came from; otherwise just the yearly figure
  return h("div", { "data-fee": s.urn, "data-full": full ? "1" : null }, full ? feeText(s, listed(s.urn)) : yearFee(s));
}
const vatWords = f => f.vat === "none" ? "no VAT" : f.vat === "unknown" ? "VAT not stated" : "including VAT";
function yearFee(s) {
  const f = feesFor(s, listed(s.urn));
  if (!s.private) return "No fees";
  if (f?.lo != null) return [h("b", {}, range(f.lo * 3, f.hi * 3)), h("div", { class: "soft small" }, vatWords(f))];
  if (!s.web) return "No website on record";
  if (!f) return H.asked?.has(s.urn) && H.done?.has(s.urn) ? link(s.web, "See the school's website") : "Looking…";
  return f.url ? link(f.url, "See the fees page") : link(s.web, "See the school's website");
}
function factCard(s) {      // what appears when the mouse rests on a school
  const r = rate(s), x = listed(s.urn), row = (k, v) => v && h("tr", {}, h("td", { class: "soft" }, k), h("td", {}, v));
  if (wantsFee(s)) setTimeout(() => tipFor?.isConnected && $("#tip [data-fee]")?.dataset.fee === String(s.urn) && wantsFee(s) && getFee(s), 500);      // not while the mouse is only passing over
  return h("div", { class: "stack tight" }, h("div", { class: "titled" }, chip(r.score), h("b", {}, s.name)),
    h("div", { class: "soft" }, [ages(s), typeText(s), sexText(s), s.boarding && "Boarding", s.faith].filter(Boolean).join(" · ")),
    h("table", {}, h("tbody", {},
      row("Results", stagesOf(s).length ? stagesOf(s).map(k => h("div", {}, h("span", { class: "soft" }, STAGE_WORDS[k]), cell(s, k, true))) : "No official results are published for this school."),
      row("Inspection", ofstedShort(s) || (s.inspector === "ISI" ? "By the Independent Schools Inspectorate" : "No grades on record")),
      s.private && row("Fees a year", feeBox(s)),
      S.homes.places.length > 0 && row("Journey", S.homes.places.map(p => h("div", {}, h("span", { class: "soft" }, raw(p.title + ": ")), x ? trip(p, s.urn, true) : miles(p, s).toFixed(1) + " miles"))))),
    (s.closing || flagged(s, x)) && h("div", { class: "tag warn wrap" }, s.closing ? "This school is due to close." : "Its latest inspection found standards that were not met"));
}

// ---- results and inspections
const newest = (s, stage, key) => { const y = Object.keys(s[stage]?.years || {}).filter(y => s[stage].years[y][key] != null).sort().pop(); return y && [y, s[stage].years[y]]; };
const SORTS = { rating: s => rate(s).raw, k2: s => { const n = newest(s, "k2", "met"); return n && (n[1].avg3 ?? n[1].met); }, k4: s => newest(s, "k4", "em5")?.[1].em5, k5: s => newest(s, "k5", "aps")?.[1].aps };
const mean = (stage, y, key, place = "London") => H.averages[stage]?.[place]?.[y]?.[key];
function headline(s) {
  const a = newest(s, "k2", "met"), b = newest(s, "k4", "em5"), c = newest(s, "k5", "aps"), g = iscLatest(s, "gcse");
  return [a && `Year 6 tests ${a[1].met}%`, g ? `GCSE ${g[1].top}% at 9–7` : b && `GCSE ${b[1].em5}% at grade 5+`, c && `A level ${c[1].grade}`].filter(Boolean).join(" · ");
}
function cell(s, stage, line) {
  const extra = t => line ? h("span", { class: "soft" }, " (" + t + ")") : h("div", { class: "soft small" }, t);
  const own = stage === "k4" && iscLatest(s, "gcse");
  if (own) return [h("b", {}, own[1].top + "%"), ` at grades 9–7 in ${own[0]}`, !line && extra("Reported to the ISC")];
  const ib = stage === "k5" && iscLatest(s, "ib"), al = stage === "k5" && iscLatest(s, "alevel");
  if (line && al) return [h("b", {}, al[1].ab + "%"), ` at A*–B in ${al[0]}`, ib && ib[1].avg && `, IB average ${ib[1].avg} of 45`];
  const n = newest(s, stage, { k2: "met", k4: "em5", k5: "aps" }[stage]);
  if (!n) return h("span", { class: "soft" }, stage === "k4" && s.private && has(s, "s") ? "Not reported" : "–");
  const [y, v] = n, place = stage === "k5" ? "England" : "London";
  return [h("b", {}, stage === "k2" ? v.met + "%" : stage === "k4" ? v.em5 + "%" : v.grade), stage === "k5" ? "" : line ? stage === "k2" ? " met the standard" : " got grade 5+ in English and maths" : "", ` in ${y}`, extra(stage === "k5" ? `${v.aps} points. ${place} ${mean(stage, y, "aps", place)}` : `${place} average ${mean(stage, y, stage === "k2" ? "met" : "em5")}%`)];
}
const LOW = ["Needs attention", "Urgent improvement", "Requires improvement", "Inadequate"], TOP = ["Exceptional", "Strong standard", "Outstanding"];
function ofstedFine(s) {
  const o = s.ofsted;
  if (!o || o.concern || o.safe === false || o.standards === false) return false;
  if (o.visit && !(/^(School remains|Standards maintained|Improved)/.test(o.visit.outcome) && !/Concerns/.test(o.visit.outcome))) return false;
  return !!(o.card || o.old || o.visit) && ![...Object.values({ ...o.card, ...o.old }), o.last?.grade].some(g => LOW.includes(g));
}
function ofstedShort(s) {
  const o = s.ofsted;
  if (!o) return "";
  if (o.visit && o.last && !/remains/.test(o.visit.outcome)) return `Ofsted: ${o.last.grade} (${o.last.when.slice(0, 4)}), ${o.visit.outcome.toLowerCase()} in ${o.visit.when.slice(0, 4)}`;
  if (o.visit) return `Ofsted ${o.visit.when.slice(0, 4)}: ${o.visit.outcome.replace("School remains", "remains")}`;
  if (o.old) return `Ofsted ${o.when.slice(0, 4)}: ${o.old.Overall || (o.old["Quality of education"] ? o.old["Quality of education"] + " for quality of education" : "see report")}`;
  if (!o.card) return "";
  const c = {}; Object.values(o.card).forEach(g => { c[g] = (c[g] || 0) + 1; });
  return `Ofsted ${o.when.slice(0, 4)}: ` + [["Exceptional", "exceptional"], ["Strong standard", "strong"], ["Expected standard", "expected"], ["Needs attention", "need attention"], ["Urgent improvement", "urgent"]].filter(([k]) => c[k]).map(([k, t]) => `${c[k]} ${t}`).join(", ");
}
function ofstedBlock(s) {
  const o = s.ofsted, title = h("h3", {}, "Inspection");
  if (s.inspector === "ISI") return h("div", { class: "stack tight" }, title, h("p", { class: "soft small" }, "Inspected by the Independent Schools Inspectorate, which has no data file to bring in here. Use the link above to find its reports."));
  if (!o) return h("div", { class: "stack tight" }, title, h("p", { class: "soft small" }, "Ofsted's file has no graded inspection for this school."));
  const grades = Object.entries(o.card || o.old || {});
  return h("div", { class: "stack tight" }, title, o.concern && h("p", { class: "note" }, o.concern), o.safe === false && h("p", { class: "note" }, "Safeguarding standards were not met."), o.standards === false && h("p", { class: "note" }, "Did not meet all the independent school standards at its latest standard inspection."),
    o.visit && h("p", {}, `${nice(o.visit.when)}: ${o.visit.outcome}. This visit gave no new grades.`),
    o.last && h("p", {}, `Last overall grade: ${o.last.grade}, from ${nice(o.last.when)}.`),
    grades.length > 0 && [h("p", { class: "soft small" }, `Graded on ${nice(o.when)}${o.card ? "" : ", under Ofsted's earlier system"}`), h("table", { class: "small" }, h("tbody", {}, grades.map(([k, g]) => h("tr", {}, h("td", { class: "soft" }, k), h("td", {}, h("span", { class: "tag " + (LOW.includes(g) ? "warn" : TOP.includes(g) ? "good" : "") }, g))))))],
    (o.earlier || o.visit?.earlier) && h("p", { class: "soft small" }, "This inspection was of the school that this one replaced."));
}
function yearTable(s, stage, title, lines, note) {
  const years = Object.keys(s[stage]?.years || {}).filter(y => lines.some(([, k]) => s[stage].years[y][k] != null)).sort().slice(-3);
  if (!years.length) return null;
  return h("div", { class: "stack tight" }, h("h3", {}, title), h("div", { class: "scroll" }, h("table", { class: "small years" }, h("thead", {}, h("tr", {}, h("th", {}), years.map(y => h("th", { class: "right" }, y)))),
    h("tbody", {}, lines.map(([label, k, unit = "", place]) => years.some(y => s[stage].years[y][k] != null) && [h("tr", {}, h("td", {}, label), years.map(y => h("td", { class: "num right" }, s[stage].years[y][k] != null ? h("b", {}, s[stage].years[y][k] + unit) : "–"))),
      place && years.some(y => mean(stage, y, k, place) != null) && h("tr", {}, h("td", { class: "soft" }, `${place} state average`), years.map(y => h("td", { class: "num right soft" }, mean(stage, y, k, place) != null ? mean(stage, y, k, place) + unit : "–")))])))),
    h("p", { class: "soft small" }, note, s[stage].earlier && " Some years are for the school that this one replaced."));
}
function resultsBlock(s) {
  const three = newest(s, "k2", "avg3");
  return [yearTable(s, "k2", "Year 6 tests", [["Expected standard in reading, writing and maths", "met", "%", "London"], ["Higher standard", "high", "%", "London"], ["Reading score", "reading", "", "London"], ["Maths score", "maths", "", "London"]],
    [three && `Three-year average for the expected standard: ${three[1].avg3}%. `, "One class can swing a year's figure a lot. Scores run from 80 to 120."]),
    yearTable(s, "k4", "GCSE", [["Grade 5 or above in English and maths", "em5", "%", "London"], ["Grade 4 or above in English and maths", "em4", "%", "London"], ["Attainment 8 score", "a8", "", "London"], ["Progress 8 score", "p8"]], "Attainment 8 is the average score across eight subjects. Progress 8 compares pupils with others who started at a similar level: 0 is average. It was not produced for 2025 or 2026. 2026 figures are provisional."),
    iscBlock(s),
    s.private && has(s, "p") && h("p", { class: "soft small" }, "There are no official Year 6 test results here for private schools."),
    yearTable(s, "k5", "A level", [["Average grade", "grade", "", "England"], ["Average points per A level", "aps", "", "England"], ["AAB or better, with two facilitating subjects", "aab", "%", "England"], ["Progress compared with similar students", "band"]], "An A* is 60 points, an A is 50 and a B is 40.")];
}

// ---- private school results files
const iscLatest = (s, kind) => { const y = Object.keys(s.isc?.[kind] || {}).sort().pop(); return y && [y, s.isc[kind][y]]; };
const termly = x => x.fee * (x.fee_vat === "ex" ? 1.2 : 1), yearly = x => termly(x) * 3;
function iscBlock(s) {
  if (!s.private || s.special || !has(s, "s")) return null;
  const list = (kind, title, lines, note) => {
    const years = Object.keys(s.isc?.[kind] || {}).sort().slice(-3);
    return years.length > 0 && h("div", { class: "stack tight" }, h("h3", {}, title), h("table", { class: "small years" }, h("thead", {}, h("tr", {}, h("th", {}), years.map(y => h("th", { class: "right" }, y)))),
      h("tbody", {}, lines.map(([t, k, unit]) => h("tr", {}, h("td", {}, t), years.map(y => h("td", { class: "num right" }, s.isc[kind][y][k] != null ? s.isc[kind][y][k] + unit : "–")))))), h("p", { class: "soft small" }, note));
  };
  return [list("gcse", "GCSE, reported to the ISC", [["Grades at 9 to 7", "top", "%"], ["Average grade", "pts", ""], ["Pupils", "n", ""]], "Includes International GCSEs."),
    list("alevel", "A level, reported to the ISC", [["Grades at A* or A", "top", "%"], ["Grades at A* to B", "ab", "%"], ["Students", "n", ""]], "The ISC is the Independent Schools Council."),
    list("ib", "International Baccalaureate, reported to the ISC", [["Average diploma points, out of 45", "avg", ""], ["Students", "n", ""]], "Higher level grades count towards the A-level part of the rating."),
    !iscLatest(s, "gcse") && h("p", { class: "soft small" }, "GCSE results are not shown, because this school is not in the ISC files you have loaded and the official tables leave out most International GCSEs.")];
}
function iscCard() {
  const have = S.homes.isc, names = { gcse: "GCSE", alevel: "A level", ib: "IB" }, out = h("p", { role: "status", hidden: true });
  const send = async files => {
    const lines = []; out.hidden = false;
    for (const f of files) {
      out.textContent = tr(`Reading ${lines.length + 1} of ${files.length}…`);
      try {
        const r = await fetch("/api/private-results", { method: "POST", headers: { "X-File-Name": f.name.replace(/[^\w.-]/g, "_") }, body: f }), d = await r.json();
        lines.push(r.ok ? null : `${f.name}: ${d.error}`);
      } catch { lines.push(`${f.name}: could not be read`); }
    }
    const bad = lines.filter(Boolean);
    await load(); toast(bad.length ? bad.join(" ") : `${files.length} file${files.length === 1 ? "" : "s"} loaded and used in the ratings`);
  };
  const say = words => { H.iscSays = words; const p = $("#isc-says"); if (p) { p.textContent = tr(words); p.hidden = !words; } };
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const getAll = async () => {      // load what is already in Downloads, have the browser fetch the rest, then load those as they arrive
    if (H.iscBusy) return;
    H.iscBusy = true;
    try {
      say("Looking in your Downloads folder…");
      let r = await api("POST", "collect-isc", {}), count = r.loaded.length; const total = count + r.missing.length, problems = [...r.problems];
      for (const [i, f] of r.missing.entries()) {
        say(`Downloading ${i + 1} of ${r.missing.length} from the ISC. If your browser asks, allow several downloads and save them in Downloads.`);
        h("a", { href: f.url, rel: "noreferrer" }).click(); await wait(2000);
      }
      for (let tries = 0; r.missing.length && tries < 90; tries++) {
        r = await api("POST", "collect-isc", { names: r.missing.map(f => f.name) }); count += r.loaded.length; problems.push(...r.problems);
        if (r.missing.length) { say(`${count} of ${total} loaded. Waiting for the rest to reach your Downloads folder…`); await wait(2000); }
      }
      say(problems.length ? problems.join(" ") : r.missing.length ? `${count} of ${total} files loaded. The rest did not reach your Downloads folder. Press the button to try again, or choose the files yourself.` : `All ${total} files are loaded and used in the ratings.`);
    } catch (e) { say(e.message); }
    H.iscBusy = false;
    await load();
  };
  return h("section", { class: "card stack" }, h("h2", {}, "Private school exam results"),
    h("p", { class: "soft" }, Object.keys(have).length ? "Loaded: " + Object.keys(names).filter(k => have[k]).map(k => `${names[k]} ${have[k].join(", ")}`).join("; ") + "." : "Nothing loaded yet, so most private schools have no GCSE results in their rating."),
    h("div", { class: "row" }, S.local && h("button", { class: "btn main", onclick: getAll }, "Get results from the ISC"), h("label", { class: "btn", tabindex: 0 }, "Choose files myself", h("input", { type: "file", accept: ".xlsx", multiple: true, hidden: true, onchange: e => e.target.files.length && send([...e.target.files]) })), link("https://www.isc.co.uk/research/exam-results/", "ISC website")),
    h("p", { id: "isc-says", role: "status", hidden: !H.iscSays }, H.iscSays || ""), out,
    h("p", { class: "soft small" }, S.local ? "One press downloads the files in your browser and loads them from your Downloads folder. Files already there are not downloaded again. " : "To get them automatically, use the computer that runs the app. ", "The Independent Schools Council allows personal use only, so the results stay in your data folder and never go to GitHub."));
}
const markBox = (name, x, label, hint = "Out of 10") => field(label, select([["", "Not marked"], ...[10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0].map(n => [String(n), String(n)])], x[name] != null ? String(x[name]) : "", { name }), hint);
function privateFields(s, x) {
  const press = x.press || [];
  return [h("div", { class: "grid2" }, field("Day fee for one term", moneyBox({ name: "fee", value: x.fee ?? "" }), "Replaces the figure from the website"), field("VAT", select([["inc", "Includes VAT"], ["ex", "Before VAT"], ["none", "No VAT applies"]], x.fee_vat || "inc", { name: "fee_vat" })),
    field("Year group", h("input", { name: "fee_for", maxlength: 60, value: x.fee_for || "", placeholder: "e.g. Year 7" })), !has(s, "s") && markBox("leavers", x, "Leavers' destinations", "Out of 10: how well its senior schools suit you"),
    s.inspector === "ISI" && field("Meets the school standards?", select([["", "Not checked"], ["met", "All met"], ["not", "Not all met"]], x.standards || "", { name: "standards" }), "From its latest ISI report")),
    h("h3", {}, "Featured in other publications"), [0, 1, 2].map(i => h("div", { class: "pressrow" }, select([["", "None"], ...S.homes.press.map(p => [p, p])], press[i]?.name || "", { name: "press" + i, "aria-label": "Publication" }), h("input", { name: "year" + i, inputmode: "numeric", maxlength: 4, placeholder: "Year", "aria-label": "Year", value: press[i]?.year || "" }), h("input", { name: "url" + i, type: "url", maxlength: 500, placeholder: "Link (optional)", "aria-label": "Link", value: press[i]?.url || "" }))),
    press.some(p => p.url) && h("p", { class: "row small" }, press.filter(p => p.url).map(p => link(p.url, `${p.name}${p.year ? " " + p.year : ""}`)))];
}

// ---- ratings. The server marks each factor from 1 to 10; the weights here combine them
const FACTORS = { progress: "Pupils' progress", alevel: "A-level grades", gcse: "GCSE grades", primary: "Results at age 11", inspection: "Ofsted inspection" }, OWN = { visit: "Your mark after visiting", press: "Other publications" };
function rate(s) {
  const w = S.homes.weights, parts = (s.parts || []).filter(p => w[p.k] > 0), known = parts.filter(p => p.mark != null), sum = list => list.reduce((n, p) => n + w[p.k], 0), have = sum(known);
  const enough = known.some(p => p.k !== "inspection") && have >= sum(parts) / 2, raw = have ? known.reduce((n, p) => n + p.mark * w[p.k], 0) / have : null;
  return { parts, known, raw: enough ? raw : null, have, score: enough ? Math.round(raw * 10) / 10 : null };
}
function own(s, x) {      // the same rating with your own marks added, for the shortlist
  if (!x || s.special) return null;
  const w = S.homes.weights, r = rate(s), add = [x.visit != null && [x.visit, w.visit], !has(s, "s") && s.private && x.leavers != null && [x.leavers, w.primary]].filter(Boolean), base = r.raw != null ? [[r.raw, r.have]] : [];
  const recent = new Set((x.press || []).filter(p => !p.year || p.year > new Date().getFullYear() - 3).map(p => p.name)).size, all = [...base, ...add], total = all.reduce((n, [, k]) => n + k, 0);
  if (!(add.length || recent && base.length) || !total) return null;
  return Math.max(1, Math.min(10, Math.round((all.reduce((n, [v, k]) => n + v * k, 0) / total + w.press / 10 * Math.min(recent, 3) / 3) * 10) / 10));
}
const flagged = (s, x) => x?.standards === "not" || s.ofsted?.standards === false || s.ofsted?.safe === false || s.ofsted?.concern;
function ratingTable(s, x) {
  const r = rate(s), mine = own(s, x);
  return [s.special ? h("p", { class: "soft small" }, "Special and alternative schools are not rated, because their results can't be compared fairly.")
    : !r.parts.length ? h("p", { class: "soft small" }, "No official results are published for this school.")
      : h("table", { class: "small" }, h("tbody", {}, r.parts.map(p => h("tr", {}, h("td", {}, FACTORS[p.k], h("div", { class: "soft small" }, p.why)), h("td", { class: "soft num right" }, "Weight " + S.homes.weights[p.k]), h("td", { class: "right" }, p.mark != null ? chip(p.mark) : "–"))),
        mine != null && h("tr", {}, h("td", {}, h("b", {}, "With your own marks")), h("td", {}), h("td", { class: "right" }, chip(mine))))),
    h("p", { class: "soft small" }, r.score == null && !s.special && r.parts.length ? "There is too little published for a fair rating. " : "", "Each mark is the school's place among London schools: 5.5 is the middle and 9 beats about nine in ten. Missing results are left out. Ofsted grades are marked on a fixed scale instead: Exceptional is 10, Outstanding 9, Strong standard 8.5, and Good or Expected standard 6.5.")];
}
function weightsPanel() {
  const w = { ...S.homes.weights }, save = () => act(() => api("POST", "settings", { weights: w }));
  return h("details", { open: H.weightsOpen, ontoggle: e => { H.weightsOpen = e.target.open; } }, h("summary", {}, "What counts towards the rating"), h("div", { class: "stack", style: { "margin-top": "12px" } },
    h("p", { class: "soft small" }, "Shared by both of you. Set anything to 0 to ignore it. Results are averaged over up to three years. Fees and journeys never affect the rating."),
    h("div", { class: "weights" }, Object.entries({ ...FACTORS, ...OWN }).map(([k, t]) => { const n = h("b", { class: "num" }, w[k]); return h("label", {}, h("span", { class: "row between" }, k in OWN ? t + " (shortlist only)" : t, n), h("input", { type: "range", min: 0, max: 50, step: 5, value: w[k], oninput: e => { w[k] = +e.target.value; n.textContent = w[k]; }, onchange: save })); })),
    h("div", {}, h("button", { class: "btn plain", onclick: () => act(() => api("POST", "settings", { weights: S.homes.weights_start }), "Weights reset") }, "Reset weights"))));
}

// ---- top schools, whatever the map or filters show
const TOP_FOR = [["s", "Secondary"], ["p", "Primary"], ["x", "Sixth form"]];
function topCard() {
  const f = H.top ||= { stage: "s", type: "", n: 20 }, set = (k, v) => { f[k] = v; if (k !== "n") f.n = 20; render(); };
  const list = H.list.filter(s => !s.special && has(s, f.stage) && (f.stage !== "p" || s.parts?.some(p => p.k === "primary" && p.mark != null)) && (!f.type || (f.type === "private") === isPrivate(s))).map(s => [s, rate(s)]).filter(x => x[1].raw != null).sort((a, b) => b[1].raw - a[1].raw || a[0].name.localeCompare(b[0].name));
  let place = 0, last;
  H.topShown = list.slice(0, f.n).map(x => x[0]);
  setTimeout(fillFees);
  return h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Top-rated schools in London"), h("div", { class: "row" }, seg(TOP_FOR, f.stage, v => set("stage", v), "Age"), seg([["", "All"], ["state", "State"], ["private", "Private"]], f.type, v => set("type", v), "Type"))),
    h("p", { class: "soft small" }, `${list.length.toLocaleString("en-GB")} schools have enough published results to rate. This list covers all of London and ignores the map and filters. `, f.stage === "p" ? "Private primary and prep schools publish no official results, so they are not rated." : "Schools that choose pupils by ability tend to rank higher.", f.type !== "state" && f.stage !== "p" && " Fees are three terms of day fees, with VAT included unless marked. They are read automatically from each school's website, so check them there."),
    list.length > 0 && h("div", { class: "scroll" }, h("table", { class: "top" }, h("thead", { class: "not-phone" }, h("tr", {}, h("th", {}), h("th", {}, "Rating"), h("th", {}, "School"), h("th", {}, "Results"), h("th", {}, "Fees a year"), h("th", {}))), h("tbody", {}, list.slice(0, f.n).map(([s, r], i) => { if (r.score !== last) { place = i + 1; last = r.score; } return h("tr", { card: () => factCard(s) }, h("td", { class: "num soft right" }, place), h("td", {}, chip(r.score)), h("td", {}, h("button", { class: "linkish key", style: { "--k": `var(--${kindOf(s)})` }, onclick: () => schoolDialog(s.urn) }, s.name), h("div", { class: "soft small" }, [s.borough, typeText(s), s.sex !== "mixed" && sexText(s), `based on ${r.known.length} of ${r.parts.length}`].filter(Boolean).join(" · ")), s.private && h("div", { class: "small only-phone" }, feeBox(s))), h("td", { class: "soft small not-phone" }, headline(s)), h("td", { class: "small not-phone" }, s.private ? feeBox(s) : h("span", { class: "soft" }, "No fees")), h("td", { class: "right" }, star(s))); })))),
    h("div", { class: "row" }, list.length > f.n && h("button", { class: "btn", onclick: () => set("n", f.n + 30) }, "Show more"), f.n > 20 && h("button", { class: "btn plain", onclick: () => set("n", 20) }, "Show fewer")), weightsPanel());
}

// ---- side by side
function shortlistCard() {
  const all = S.homes.shortlist.filter(x => school(x.urn)), list = all.filter(x => x.status !== "out"), out = all.filter(x => x.status === "out"), gone = S.homes.shortlist.filter(x => !school(x.urn));
  const row = (k, fn, tip) => h("tr", {}, h("th", { scope: "row", "data-tip": tip }, k), list.map(x => h("td", {}, fn(school(x.urn), x))));
  return h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Your shortlist"), list.length > 1 && h("button", { class: "btn", onclick: () => act(() => api("POST", "report", inEnglish(() => shortlistReport(list))), "Report saved below") }, "Save a report")),
    !list.length ? h("p", { class: "soft" }, "Press the star beside a school to compare it here, with journey times from each place.")
      : h("div", { class: "scroll" }, h("table", { class: "compare" }, h("thead", {}, h("tr", {}, h("td", {}), list.map(x => h("th", { scope: "col" }, h("button", { class: "linkish key", style: { "--k": `var(--${kindOf(school(x.urn))})` }, onclick: () => schoolDialog(x.urn) }, x.title))))),
        h("tbody", {}, row("Status", (s, x) => select(STATUS, x.status, { "aria-label": "Status of " + s.name, onchange: e => act(() => api("POST", "school/" + x.id, { ...x, status: e.target.value })) })),
          row("Rating", s => rate(s).score != null ? h("button", { class: "linkish", onclick: () => schoolDialog(s.urn) }, chip(rate(s).score)) : h("span", { class: "soft" }, s.special ? "Not rated" : "Too little published"), "Out of 10, compared with other London schools. Published results and inspections only"),
          list.some(x => own(school(x.urn), x) != null) && row("With your marks", (s, x) => own(s, x) != null ? chip(own(s, x)) : "–", "The rating with your visit mark and publications added"),
          list.some(x => school(x.urn).private) && row("Fees", s => s.private ? feeBox(s, true) : "–"),
          row("Type", typeText), row("Ages", s => `${s.lo}–${s.hi}`), row("Pupils", s => [sexText(s), s.pupils && `, ${s.pupils.toLocaleString("en-GB")}`]), row("Faith", s => s.faith || "None listed"),
          row("Inspection", s => [ofstedShort(s) || (s.inspector === "ISI" ? "Inspected by ISI" : "None on record"), s.ofsted?.concern && h("div", {}, h("span", { class: "tag warn" }, s.ofsted.concern))]),
          list.some(x => school(x.urn).k2) && row("Year 6 tests", s => cell(s, "k2"), "Pupils meeting the expected standard in reading, writing and maths"),
          list.some(x => has(school(x.urn), "s")) && row("GCSE", s => cell(s, "k4"), "State schools: pupils getting grade 5 or above in both English and maths. Private schools: share of all GCSE and International GCSE grades at 9 to 7. The two cannot be compared"),
          list.some(x => school(x.urn).k5) && row("A level", s => cell(s, "k5"), "Average grade for each A level taken"),
          row("Free school meals", s => s.fsm != null ? s.fsm + "%" : "–", "Share of pupils who qualify, from the official register. State schools only"),
          S.homes.places.map(p => row(`From ${p.title}`, s => [trip(p, s.urn), h("div", { class: "soft small" }, miles(p, s).toFixed(1) + " miles in a straight line")], "Public transport on a school-day Tuesday, arriving by 8:30am")),
          row("Reports", s => h("div", { class: "stack", style: { gap: "2px" } }, h("span", {}, reportLink(s)), s.web && h("span", {}, link(s.web, "Website")))), list.some(x => x.notes) && row("Your notes", (s, x) => raw(x.notes))))),
    list.length > 0 && S.homes.places.length > 0 && h("p", { class: "soft small" }, "Journey times are Transport for London's quickest public transport route on a Tuesday, arriving by 8:30am. Distances are straight lines, not a guarantee of a place."),
    list.length > 0 && !S.homes.places.length && h("p", { class: "soft small" }, "Add a place above to see journey times."),
    out.length > 0 && h("details", {}, h("summary", {}, `Ruled out (${out.length})`), h("ul", { class: "list" }, out.map(x => h("li", {}, h("button", { class: "linkish grow", onclick: () => schoolDialog(x.urn) }, x.title), x.notes && h("span", { class: "soft small" }, raw(x.notes)))))),
    gone.length > 0 && h("div", {}, h("p", { class: "soft" }, "No longer in the official list, so they may have closed or changed:"), h("ul", { class: "list" }, gone.map(x => h("li", {}, h("span", { class: "grow" }, x.title), h("button", { class: "btn plain danger slim", onclick: () => act(() => api("DELETE", "school/" + x.id), "Removed") }, "Remove"))))));
}

// ---- saved reports: plain tables, kept exactly as they were on the day
const tripWords = (p, s) => S.homes.travel[`${p.postcode}|${s.urn}`] ? said(trip(p, s.urn, true)) : "";
const plain = v => v == null || v === false ? "" : Array.isArray(v) ? v.map(plain).join("") : v.nodeType ? v.innerText || v.textContent : String(v);
const said = (v, none = "Not available") => plain(v).replace(/\s+/g, " ").trim() || none;
function schoolReport(s) {
  const x = listed(s.urn), r = rate(s), f = feesFor(s, x), years = (stage, k, unit) => Object.keys(s[stage]?.years || {}).filter(y => s[stage].years[y][k] != null).sort().reverse().slice(0, 3).map(y => `${s[stage].years[y][k]}${unit} (${y})`).join(", ");
  const isc = (kind, k, unit) => Object.keys(s.isc?.[kind] || {}).filter(y => s.isc[kind][y][k] != null).sort().reverse().slice(0, 3).map(y => `${s.isc[kind][y][k]}${unit} (${y})`).join(", ");
  const DFE = "Department for Education", ISC = "Independent Schools Council", list = rows => rows.filter(z => z && z[1]);
  const sections = [
    { title: "Rating", rows: [["Overall, out of 10", r.score != null ? r.score.toFixed(1) : "Too little published to rate", "Couple Hub, compared with London schools"], ...r.parts.map(p => [`${FACTORS[p.k]} (weight ${S.homes.weights[p.k]})`, p.mark != null ? `${p.mark.toFixed(1)}: ${p.why}` : p.why, ""]), own(s, x) != null && ["With your own marks", own(s, x).toFixed(1), "Yours"]].filter(Boolean) },
    { title: "The school", rows: list([["Type", `${typeText(s)} (${s.kind})`, "School register"], ["Ages and pupils", `${s.lo}–${s.hi}, ${sexText(s).toLowerCase()}${s.boarding ? ", boarding" : ""}${s.pupils ? `, ${s.pupils.toLocaleString("en-GB")} pupils` : ""}`, "School register"], ["Faith", s.faith || "None listed", "School register"], ["Address", [s.address, s.postcode, s.borough].filter(Boolean).join(", "), "School register"], ["Website", s.web, ""]]) },
    { title: "Results", rows: list([["Age 11: met the expected standard", years("k2", "met", "%"), DFE], ["GCSE: grade 5 or above in English and maths", years("k4", "em5", "%"), DFE], ["GCSE: grades at 9 to 7, with International GCSEs", isc("gcse", "top", "%"), ISC], ["A level: average grade", years("k5", "grade", ""), DFE], ["A level: grades at A* to B", isc("alevel", "ab", "%"), ISC], ["IB: average diploma points", isc("ib", "avg", ""), ISC], ["A level: progress", years("k5", "band", ""), DFE]]) },
    { title: "Inspection", rows: list([["Latest", ofstedShort(s) || (s.inspector === "ISI" ? "Inspected by the ISI" : "No grades on record"), s.inspector === "ISI" ? "" : "Ofsted"], ["Concerns", flagged(s, x) ? "Its latest inspection found standards that were not met" : "", x?.standards === "not" ? "Yours" : "Ofsted"]]) },
    s.private && { title: "Fees", rows: [["A year", f?.lo != null ? range(f.lo * 3, f.hi * 3) : "Not available", f?.own ? "Yours" : f?.url || ""], f?.lo != null && ["A term", `${range(f.lo, f.hi)}, ${VAT[f.vat] || VAT.unknown}`, f.own ? "Yours" : `Read from the school's website on ${nice(f.at)}`]].filter(Boolean) },
    S.homes.places.length > 0 && { title: "Journeys", rows: S.homes.places.map(p => ["From " + p.title, `${x && tripWords(p, s) ? tripWords(p, s) + ", " : ""}${miles(p, s).toFixed(1)} miles in a straight line`, x ? "Transport for London" : ""]) },
    x && { title: "Your view", rows: list([["Status", STATUS.find(z => z[0] === x.status)?.[1], ""], ["Mark after visiting", x.visit != null && `${x.visit} out of 10`, ""], ["Leavers' destinations", x.leavers != null && `${x.leavers} out of 10`, ""], ["Featured in", (x.press || []).map(p => `${p.name}${p.year ? " " + p.year : ""}`).join(", "), ""], ["Notes", x.notes, ""]]) },
  ].filter(z => z && z.rows.length);
  return { title: s.name, urns: [s.urn], sections };
}
function shortlistReport(list) {
  const all = list.map(x => [school(x.urn), x]).filter(z => z[0]), line = (k, fn) => [k, ...all.map(([s, x]) => said(fn(s, x), "–"))];
  return { title: `Shortlist of ${all.length} schools`, urns: all.map(z => z[0].urn), sections: [{ title: "Side by side", head: ["", ...all.map(z => z[0].name)], rows: [
    line("Rating out of 10", s => rate(s).score?.toFixed(1)), all.some(([s, x]) => own(s, x) != null) && line("With your marks", (s, x) => own(s, x)?.toFixed(1)), line("Status", (s, x) => STATUS.find(z => z[0] === x.status)?.[1]), line("Type", typeText), line("Ages", s => `${s.lo}–${s.hi}, ${sexText(s).toLowerCase()}`),
    line("Inspection", s => ofstedShort(s) || (s.inspector === "ISI" ? "Inspected by the ISI" : "")), ...["k2", "k4", "k5"].map((k, i) => all.some(([s]) => stagesOf(s).includes(k)) && line(["Age 11", "GCSE", "A level"][i], s => stagesOf(s).includes(k) ? cell(s, k, true) : "")),
    all.some(([s]) => s.private) && line("Fees a year", (s, x) => { const f = s.private && feesFor(s, x); return f?.lo != null ? range(f.lo * 3, f.hi * 3) : ""; }), ...S.homes.places.map(p => line("From " + p.title, s => tripWords(p, s))), all.some(([, x]) => x.notes) && line("Your notes", (s, x) => x.notes)].filter(Boolean) }] };
}
function nowReport(r) {      // the same report made from today's information
  if (r.sections[0].head?.length) return shortlistReport(r.urns.map(u => listed(u) || { urn: u, status: "" }));
  const s = school(r.urns[0]); return s ? schoolReport(s) : null;
}
function savedReport(r, compare) {
  const now = compare && inEnglish(() => nowReport(r)), find = {};
  for (const s of now?.sections || []) for (const row of s.rows) row.slice(1).forEach((v, i) => { if (s.head || i === 0) find[[s.title, row[0], s.head?.[i + 1] ?? ""].join("|")] = v; });
  let changes = 0;
  const added = s => { const was = new Set(s.rows.map(row => row[0])); return ((now?.sections || []).find(n => n.title === s.title)?.rows || []).filter(row => !was.has(row[0])); };
  const fresh = (now?.sections || []).filter(n => !r.sections.some(s => s.title === n.title));
  const typed = (row, i) => row[0] === "Your notes" || i === 0 && ["Notes", "Address", "Website"].includes(row[0]);      // your words and addresses are not translated
  const value = (s, row, v, i) => {
    if (!now || !(s.head.length || i === 0)) return typed(row, i) ? raw(v) : v;
    const fresh = find[[s.title, row[0], s.head[i + 1] ?? ""].join("|")];
    if ((fresh ?? "") === v) return typed(row, i) ? raw(v) : v;
    changes++; return [typed(row, i) ? raw(v) : v, h("div", {}, h("span", { class: "tag warn wrap" }, fresh ? typed(row, i) ? ["Now: ", raw(fresh)] : "Now: " + fresh : "No longer shown"))];
  };
  const body = r.sections.map(s => h("section", { class: "stack tight" }, h("h3", {}, s.title), h("div", { class: "scroll" }, h("table", { class: "small report" + (s.head.length ? " wide" : "") }, s.head.length > 0 && h("thead", {}, h("tr", {}, s.head.map(x => h("th", {}, x)))),
    h("tbody", {}, s.rows.map(row => h("tr", {}, h("td", { class: "soft" }, row[0]), row.slice(1).map((v, i) => h("td", { class: !s.head.length && i ? "soft small" : null }, value(s, row, v, i))))), added(s).map(row => { changes++; return h("tr", {}, h("td", { class: "soft" }, row[0]), h("td", { colspan: s.head.length ? s.head.length - 1 : 2 }, h("span", { class: "tag warn wrap" }, "New: " + (s.head.length ? row.slice(1).map((v, i) => `${now.sections[0].head[i + 1]} ${v}`).join("; ") : row[1])))); }))))));
  fresh.forEach(n => { changes++; body.push(h("section", { class: "stack tight" }, h("h3", {}, n.title), h("p", {}, h("span", { class: "tag warn wrap" }, "New: " + n.rows.map(row => `${row[0]}: ${row[1]}`).join("; "))))); });
  openDialog(h("div", { class: "stack printable" }, h("div", {}, h("h2", {}, r.title), h("p", { class: "soft small" }, `Saved ${nice(r.at.slice(0, 10))} at ${r.at.slice(11)}`)),
    compare && h("p", { class: "note", role: "status" }, !now ? "This school is no longer in the list, so there is nothing to compare." : changes ? `${changes} thing${changes === 1 ? " has" : "s have"} changed since this was saved.` : "Nothing has changed since this was saved."), body,
    h("div", { class: "row between noprint" }, h("button", { class: "btn plain danger", onclick: async () => { if (ask("Delete this saved report?")) { closeDialog(); await act(() => api("DELETE", "report/" + r.id), "Report deleted"); } } }, "Delete"),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => savedReport(r, !compare) }, compare ? "Hide changes" : "See what's changed"), h("button", { class: "btn", onclick: () => print() }, "Print or save as PDF"), h("button", { class: "btn main", onclick: closeDialog }, "Close")))));
}
function reportsCard() {
  const list = [...S.homes.reports].reverse();
  return h("section", { class: "card stack" }, h("h2", {}, "Saved reports"), !list.length ? h("p", { class: "soft" }, "Open a school and choose Save a report, or save one for your whole shortlist. Each keeps the facts as they were that day, ready to print.")
    : h("ul", { class: "list" }, list.map(r => h("li", {}, h("button", { class: "linkish grow", onclick: () => savedReport(r) }, r.title), h("span", { class: "soft small" }, nice(r.at.slice(0, 10)))))));
}
