"use strict";
/* Homes & schools: map, filters, shortlist and journey times. Loaded before app.js and uses its helpers. */

const STAGES = [["", "Any age"], ["p", "Primary"], ["ponly", "Primary only"], ["s", "Secondary"], ["sonly", "Secondary only"], ["ps", "All-through (primary and secondary)"], ["n", "Nursery classes"], ["x", "Sixth form"]];
const STATUS = [["considering", "Considering"], ["booked", "Visit booked"], ["visited", "Visited"], ["applying", "Applying"], ["out", "Ruled out"]];
const NO_FILTERS = { home: "", stage: "", type: "", sex: "", faith: "", within: "", ofsted: "", sort: "", find: "", special: false, selective: false, boarding: false };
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
  return [top, h("div", { class: "stack" },
    S.homes.error && h("div", { class: "note row between" }, h("span", {}, S.homes.error), h("button", { class: "btn", onclick: () => act(() => api("POST", "journeys", {})) }, "Try again")),
    placesCard(), h("section", { class: "card stack" }, filterRow(), h("div", { class: "mapgrid" }, mapBox(), h("div", { class: "results", id: "results" }))), shortlistCard(),
    h("p", { class: "soft small row" }, `School list dated ${nice(S.homes.as_of)}, from the government's Get Information About Schools register. Results are from the Department for Education, and inspections are from Ofsted, up to ${nice(S.homes.ofsted_as_of)}.`,
      h("button", { class: "btn plain", disabled: !!S.homes.busy, onclick: () => act(() => api("POST", "schools", {}), "Updating the school list") }, "Update the list")))];
}

// ---- places you might live
function placesCard() {
  return h("section", { class: "card stack" }, h("h2", {}, "Places you might live"),
    S.homes.places.length > 0 && h("div", { class: "row" }, S.homes.places.map(p => h("button", { class: "place", "aria-pressed": String(p === home()), onclick: () => { H.filters.home = String(p.id); keepFilters(); render(); H.map?.flyTo({ center: [p.lon, p.lat], zoom: 13 }); } },
      h("b", {}, p.title), h("span", { class: "soft small" }, [p.title !== p.postcode && p.postcode, p.area].filter(Boolean).join(", "))))),
    h("form", { class: "row", onsubmit: async e => { e.preventDefault(); const f = e.target, r = await act(() => api("POST", "place", Object.fromEntries(new FormData(f)))); if (r?.id) { H.filters.home = String(r.id); keepFilters(); render(); const p = home(); if (p) H.map?.flyTo({ center: [p.lon, p.lat], zoom: 13 }); } } },
      h("input", { name: "postcode", "aria-label": "Postcode", placeholder: "Postcode, e.g. N1 9GU", required: true, maxlength: 10, autocomplete: "off", style: { width: "200px" } }),
      h("input", { name: "title", "aria-label": "Name for this place", placeholder: "Name (optional)", maxlength: 60, autocomplete: "off", style: { width: "200px" } }), h("button", { class: "btn main" }, "Add"),
      home() && h("button", { type: "button", class: "btn", onclick: () => placeDialog(home()) }, `Edit ${home().title}`)),
    h("p", { class: "soft small" }, "The postcode goes to postcodes.io to find its location, and that location goes to Transport for London for journey times. No names or other details are sent."));
}
function placeDialog(p) {
  formDialog("Edit place", [h("div", { class: "grid2" }, field("Name", h("input", { name: "title", maxlength: 60, value: p.title })), field("Postcode", h("input", { name: "postcode", required: true, maxlength: 10, value: p.postcode }))),
    field("Notes", h("textarea", { name: "notes", rows: 3, value: p.notes || "" }))], d => api("POST", "place/" + p.id, d),
    { remove: async () => { if (confirm(`Remove ${p.title}?`)) { closeDialog(); await act(() => api("DELETE", "place/" + p.id), "Place removed"); } } });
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
    pick("sort", [["", "Nearest first"], ["k2", "Primary results"], ["k4", "GCSE results"], ["k5", "A-level results"]], "Order by"),
    h("label", { class: "f" }, "Search", h("input", { type: "search", placeholder: "Name, postcode or borough", value: f.find, oninput: e => { f.find = e.target.value; drawResults(); } }))),
  h("div", { class: "row between" }, h("div", { class: "row", style: { gap: "8px 20px" } }, tick("selective", "Listed as selective"), tick("boarding", "Boarding"), tick("special", "Include special and alternative schools")),
    h("button", { class: "btn plain", onclick: () => { H.filters = { ...NO_FILTERS, home: f.home }; keepFilters(); render(); } }, "Clear filters")));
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
    h("ul", { class: "list" }, found.slice(0, 40).map(([s, d]) => h("li", {}, h("span", { class: "grow" }, h("button", { class: "linkish key", style: { "--k": `var(--${kindOf(s)})` }, onclick: () => schoolDialog(s.urn) }, s.name),
      h("div", { class: "soft small" }, [ages(s), typeText(s), s.sex !== "mixed" && sexText(s), s.faith, home() && d.toFixed(1) + " miles"].filter(Boolean).join(" · ")), h("div", { class: "soft small" }, [ofstedShort(s), headline(s)].filter(Boolean).join(" · "))), star(s)))));
  H.found = found.map(x => x[0]);
  drawDots();
}
function star(s) {
  const mine = listed(s.urn);
  return h("button", { class: "star", "aria-pressed": String(!!mine), "aria-label": `${mine ? "Remove from" : "Add to"} shortlist: ${s.name}`, "data-tip": mine ? "On your shortlist" : "Add to shortlist",
    onclick: async e => { e.currentTarget.disabled = true; if (mine && (mine.notes || mine.status !== "considering") && !confirm(`Remove ${s.name} and its notes from your shortlist?`)) { e.target.disabled = false; return; } await act(() => mine ? api("DELETE", "school/" + mine.id) : api("POST", "school", { urn: s.urn })); } }, mine ? "★" : "☆");
}

// ---- the map
const shade = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const mapStyle = () => `https://tiles.openfreemap.org/styles/${["dark", "pine", "plum"].includes(document.documentElement.dataset.look) ? "dark" : "positron"}`;
function mapBox() {
  if (!H.box) { H.box = h("div", { class: "mapbox" }, h("p", { class: "soft mapnote" }, "Loading the map…")); startMap(); }
  else if (H.map) {
    if (H.style !== mapStyle()) { H.style = mapStyle(); H.map.setStyle(H.style); }
    setTimeout(() => { H.map.resize(); drawHomes(); });
  }
  return h("div", { class: "stack tight" }, H.box, h("div", { class: "legend" }, [["state", "State"], ["private", "Private"], ["special", "Special or alternative"]].filter(([k]) => k !== "special" || H.filters.special).map(([k, t]) => h("span", { style: { "--k": `var(--${k})` } }, t)), h("span", { class: "ringkey" }, "On your shortlist")));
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
      const paint = { "circle-color": ["match", ["get", "kind"], "private", shade("--private"), "special", shade("--special"), shade("--state")], "circle-stroke-color": shade("--card") };
      map.addLayer({ id: "dots", type: "circle", source: "schools", filter: ["!", ["get", "mine"]], paint: { ...paint, "circle-radius": size(0), "circle-stroke-width": 1 } });
      map.addLayer({ id: "mine", type: "circle", source: "schools", filter: ["get", "mine"], paint: { ...paint, "circle-radius": size(3), "circle-stroke-width": 3, "circle-stroke-color": shade("--ink") } });
      H.box.querySelector(".mapnote")?.remove();
      H.ready = true;
      drawDots(); drawHomes();
    });
    const label = new lib.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
    for (const layer of ["dots", "mine"]) {
      map.on("click", layer, e => { label.remove(); schoolDialog(e.features[0].properties.urn); });
      map.on("mousemove", layer, e => { const s = school(e.features[0].properties.urn); if (!s) return; map.getCanvas().style.cursor = "pointer"; label.setLngLat([s.lon, s.lat]).setText(`${s.name}. ${ages(s)}, ${typeText(s).toLowerCase()}`).addTo(map); });
      map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; label.remove(); });
    }
    map.on("moveend", () => { if (!home()) drawResults(); });
    map.on("error", e => { if (!H.ready) { const n = H.box.querySelector(".mapnote"); if (n) n.textContent = "The map could not load. Check the internet connection. The list still works."; } console.warn("Map:", e.error?.message); });
  } catch (e) { console.warn(e); const n = H.box.querySelector(".mapnote"); if (n) n.textContent = "This browser could not show the map. The list still works."; }
}
function drawDots() {
  const mine = new Set(S.homes.shortlist.filter(x => x.status !== "out").map(x => x.urn));
  const show = [...(H.found || [])];
  for (const u of mine) if (school(u) && !show.includes(school(u))) show.push(school(u));    // the shortlist stays on the map whatever the filters
  H.dots = { type: "FeatureCollection", features: show.map(s => ({ type: "Feature", geometry: { type: "Point", coordinates: [s.lon, s.lat] }, properties: { urn: s.urn, kind: kindOf(s), mine: mine.has(s.urn) } })) };
  if (H.ready) H.map.getSource("schools")?.setData(H.dots);
}
function drawHomes() {
  if (!H.map) return;
  (H.pins || []).forEach(p => p.remove());
  H.pins = S.homes.places.map(p => new H.lib.Marker({ element: h("div", { class: "pin" + (p === home() ? " on" : "") }, h("span", {}, p.title)), anchor: "bottom" }).setLngLat([p.lon, p.lat]).addTo(H.map));
}

// ---- one school
function reportLink(s) {
  return s.inspector === "ISI" ? link("https://www.isi.net/reports/", "Search ISI reports") : link("https://reports.ofsted.gov.uk/search?q=" + s.urn, "Ofsted reports");
}
function trip(p, urn) {
  const t = S.homes.travel[`${p.postcode}|${urn}`];
  if (!t) return S.homes.busy ? "Finding…" : "Not found yet";
  return [h("b", {}, t.transit ? `${t.transit.min} min` : "No route found"), t.walk != null && (!t.transit || t.walk <= t.transit.min + 20) && !/^walk \d+ min$/.test(t.transit?.how || "") && ` or ${t.walk} min walk`, t.transit && h("div", { class: "soft small" }, t.transit.how)];
}
function schoolDialog(urn) {
  const s = school(urn), mine = listed(urn);
  if (!s) return;
  const row = (k, v) => v && h("tr", {}, h("td", { class: "soft" }, k), h("td", {}, v));
  formDialog(s.name, [h("table", { class: "small" }, h("tbody", {}, row("Type", `${typeText(s)} (${s.kind.toLowerCase()})`), row("Ages", `${s.lo}–${s.hi}, ${sexText(s).toLowerCase()}${s.boarding ? ", boarding" : ""}`), row("Faith", s.faith),
    row("Pupils", s.pupils && s.pupils.toLocaleString("en-GB") + (s.places ? ` (room for ${s.places.toLocaleString("en-GB")})` : "")), row("Address", [s.address, s.postcode].filter(Boolean).join(", ")), row("Borough", s.borough),
    S.homes.places.map(p => row("From " + p.title, [`${miles(p, s).toFixed(1)} miles in a straight line`, mine && h("div", {}, trip(p, urn))])), row("Links", h("span", { class: "row" }, s.web && link(s.web, "School website"), reportLink(s), link("https://get-information-schools.service.gov.uk/Establishments/Establishment/Details/" + urn, "Official record"))))),
    s.closing && h("p", { class: "note" }, "This school is due to close."), ofstedBlock(s), resultsBlock(s),
    h("div", { class: "grid2" }, field("Status", select(STATUS, mine?.status || "considering", { name: "status" }))), field("Your notes", h("textarea", { name: "notes", rows: 3, value: mine?.notes || "" })),
    h("div", {}, h("button", { type: "button", class: "btn", onclick: () => { closeDialog(); eventDialog({ title: "Visit " + s.name, notes: [s.address, s.postcode].filter(Boolean).join(", ") }); } }, "Add a visit to the calendar"))],
    d => api("POST", mine ? "school/" + mine.id : "school", { ...d, urn }), { button: mine ? "Save" : "Add to shortlist",
      remove: mine && (async () => { if (confirm(`Remove ${s.name} and its notes from your shortlist?`)) { closeDialog(); await act(() => api("DELETE", "school/" + mine.id), "Removed from your shortlist"); } }) });
}

// ---- results and inspections
const newest = (s, stage, key) => { const y = Object.keys(s[stage]?.years || {}).filter(y => s[stage].years[y][key] != null).sort().pop(); return y && [y, s[stage].years[y]]; };
const SORTS = { k2: s => { const n = newest(s, "k2", "met"); return n && (n[1].avg3 ?? n[1].met); }, k4: s => newest(s, "k4", "em5")?.[1].em5, k5: s => newest(s, "k5", "aps")?.[1].aps };
const mean = (stage, y, key, place = "London") => H.averages[stage]?.[place]?.[y]?.[key];
function headline(s) {
  const a = newest(s, "k2", "met"), b = newest(s, "k4", "em5"), c = newest(s, "k5", "aps");
  return [a && `Year 6 tests ${a[1].met}%`, b && `GCSE ${b[1].em5}%`, c && `A level ${c[1].grade}`].filter(Boolean).join(" · ");
}
function cell(s, stage) {
  const n = newest(s, stage, { k2: "met", k4: "em5", k5: "aps" }[stage]);
  if (!n) return h("span", { class: "soft" }, stage === "k4" && s.private && has(s, "s") ? "Not comparable" : "–");
  const [y, v] = n, place = stage === "k5" ? "England" : "London";
  return [h("b", {}, stage === "k2" ? v.met + "%" : stage === "k4" ? v.em5 + "%" : v.grade), ` in ${y}`, h("div", { class: "soft small" }, stage === "k5" ? `${v.aps} points. ${place} ${mean(stage, y, "aps", place)}` : `${place} average ${mean(stage, y, stage === "k2" ? "met" : "em5")}%`)];
}
const LOW = ["Needs attention", "Urgent improvement", "Requires improvement", "Inadequate"], TOP = ["Exceptional", "Strong standard", "Outstanding"];
function ofstedFine(s) {
  const o = s.ofsted;
  if (!o || o.concern || o.safe === false || o.standards === false) return false;
  if (o.visit && !(/^(School remains|Standards maintained|Improved)/.test(o.visit.outcome) && !/Concerns/.test(o.visit.outcome))) return false;
  return !!(o.card || o.old || o.visit) && !Object.values({ ...o.card, ...o.old }).some(g => LOW.includes(g));
}
function ofstedShort(s) {
  const o = s.ofsted;
  if (!o) return "";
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
    s.private && !s.special && has(s, "s") && h("div", { class: "stack tight" }, h("h3", {}, "GCSE"), h("p", { class: "soft small" }, "Not shown for private schools. Many take International GCSEs, which the official tables leave out, so a strong school can appear as 0%. Check the school's own website.")),
    s.private && has(s, "p") && h("p", { class: "soft small" }, "There are no official Year 6 test results here for private schools."),
    yearTable(s, "k5", "A level", [["Average grade", "grade", "", "England"], ["Average points per A level", "aps", "", "England"], ["AAB or better, with two facilitating subjects", "aab", "%", "England"], ["Progress compared with similar students", "band"]], "An A* is 60 points, an A is 50 and a B is 40.")];
}

// ---- side by side
function shortlistCard() {
  const all = S.homes.shortlist.filter(x => school(x.urn)), list = all.filter(x => x.status !== "out"), out = all.filter(x => x.status === "out"), gone = S.homes.shortlist.filter(x => !school(x.urn));
  const row = (k, fn, tip) => h("tr", {}, h("th", { scope: "row", "data-tip": tip }, k), list.map(x => h("td", {}, fn(school(x.urn), x))));
  return h("section", { class: "card stack" }, h("h2", {}, "Your shortlist"),
    !list.length ? h("p", { class: "soft" }, "Press the star beside a school to compare it here, with journey times from each place.")
      : h("div", { class: "scroll" }, h("table", { class: "compare" }, h("thead", {}, h("tr", {}, h("td", {}), list.map(x => h("th", { scope: "col" }, h("button", { class: "linkish key", style: { "--k": `var(--${kindOf(school(x.urn))})` }, onclick: () => schoolDialog(x.urn) }, x.title))))),
        h("tbody", {}, row("Status", (s, x) => select(STATUS, x.status, { "aria-label": "Status of " + s.name, onchange: e => act(() => api("POST", "school/" + x.id, { ...x, status: e.target.value })) })),
          row("Type", typeText), row("Ages", s => `${s.lo}–${s.hi}`), row("Pupils", s => [sexText(s), s.pupils && `, ${s.pupils.toLocaleString("en-GB")}`]), row("Faith", s => s.faith || "None listed"),
          row("Inspection", s => [ofstedShort(s) || (s.inspector === "ISI" ? "Inspected by ISI" : "None on record"), s.ofsted?.concern && h("div", {}, h("span", { class: "tag warn" }, s.ofsted.concern))]),
          list.some(x => school(x.urn).k2) && row("Year 6 tests", s => cell(s, "k2"), "Pupils meeting the expected standard in reading, writing and maths"),
          list.some(x => school(x.urn).k4) && row("GCSE", s => cell(s, "k4"), "Pupils getting grade 5 or above in both English and maths"),
          list.some(x => school(x.urn).k5) && row("A level", s => cell(s, "k5"), "Average grade for each A level taken"),
          row("Free school meals", s => s.fsm != null ? s.fsm + "%" : "–", "Share of pupils who qualify, from the official register. State schools only"),
          S.homes.places.map(p => row(`From ${p.title}`, s => [trip(p, s.urn), h("div", { class: "soft small" }, miles(p, s).toFixed(1) + " miles in a straight line")], "Public transport on a school-day Tuesday, arriving by 8:30am")),
          row("Reports", s => h("div", { class: "stack", style: { gap: "2px" } }, h("span", {}, reportLink(s)), s.web && h("span", {}, link(s.web, "Website")))), list.some(x => x.notes) && row("Your notes", (s, x) => x.notes || "")))),
    list.length > 0 && S.homes.places.length > 0 && h("p", { class: "soft small" }, "Journey times are Transport for London's quickest public transport route on a Tuesday, arriving by 8:30am. Distances are straight lines, not a guarantee of a place."),
    list.length > 0 && !S.homes.places.length && h("p", { class: "soft small" }, "Add a place above to see journey times."),
    out.length > 0 && h("details", {}, h("summary", {}, `Ruled out (${out.length})`), h("ul", { class: "list" }, out.map(x => h("li", {}, h("button", { class: "linkish grow", onclick: () => schoolDialog(x.urn) }, x.title), x.notes && h("span", { class: "soft small" }, x.notes))))),
    gone.length > 0 && h("div", {}, h("p", { class: "soft" }, "No longer in the official list, so they may have closed or changed:"), h("ul", { class: "list" }, gone.map(x => h("li", {}, h("span", { class: "grow" }, x.title), h("button", { class: "btn plain danger slim", onclick: () => act(() => api("DELETE", "school/" + x.id), "Removed") }, "Remove"))))));
}
