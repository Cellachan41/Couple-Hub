// The Missing info page: what the app does not hold, and a place to hand it over yourself. The reading is done by missing.py.
const BLOCKED = "Doesn't allow automated reading", FEW = "Publishes too few figures", UNSEEN = "The site didn't load for the app", ELSE = "Publishes only its parent group's figures";
const REPORTS = {        // banks without a score: where their reports are, and why the app has not read them
  shawbrook: ["https://www.shawbrook.co.uk/about-us/investors/results-centre/", BLOCKED], monument: ["https://www.monument.co/annual-reports", BLOCKED], tandem: ["https://www.tandem.co.uk/newsroom", BLOCKED],
  "c-hoare": ["https://www.hoaresbank.co.uk/financial-reports", BLOCKED], arbuthnot: ["https://www.arbuthnotlatham.co.uk", BLOCKED], dudley: ["https://www.dudleybuildingsociety.co.uk", BLOCKED], hanley: ["https://www.thehanley.co.uk", BLOCKED],
  newbury: ["https://www.newbury.co.uk", BLOCKED], chorley: ["https://www.chorleybs.co.uk", BLOCKED], buckinghamshire: ["https://www.bucksbs.co.uk", "The report is an online booklet"],
  bath: ["https://www.bathbuildingsociety.co.uk", UNSEEN], cynergy: ["https://www.cynergybank.co.uk", UNSEEN], hampden: ["https://www.hampdenbank.com/about-us/shareholder-information", FEW], progressive: ["https://theprogressive.com", FEW],
  monmouthshire: ["https://www.monbs.com", FEW], scottish: ["https://www.scottishbs.co.uk", FEW], suffolk: ["https://www.suffolkbuildingsociety.co.uk", FEW], tipton: ["https://www.thetipton.co.uk", FEW], mansfield: ["https://www.mansfieldbs.co.uk", FEW],
  cambridge: ["https://www.cambridgebs.co.uk", FEW], loughborough: ["https://www.theloughborough.co.uk", FEW], harpenden: ["https://www.harpendenbs.co.uk", FEW], beverley: ["https://beverleybs.co.uk", FEW],
  "brown-shipley": ["https://www.brownshipley.com/en-gb/important-information", ELSE], "cater-allen": ["https://www.caterallen.co.uk", ELSE],
};
const RATE_PAGES = { chorley: "https://www.chorleybs.co.uk/savings", "hampshire-trust": "https://www.hampshiretrustbank.com/savings", paragon: "https://www.paragonbank.co.uk/savings", investec: "https://www.investec.com/en_gb/individuals/save-and-invest/savings.html",
  revolut: "https://www.revolut.com/savings/", handelsbanken: "https://www.handelsbanken.co.uk/en/personal/savings", "secure-trust": "https://www.securetrustbank.com", arbuthnot: "https://www.arbuthnotlatham.co.uk", "c-hoare": "https://www.hoaresbank.co.uk", cynergy: "https://www.cynergybank.co.uk", monmouthshire: "https://www.monbs.com" };
const OLD_REPORT = 455, OLD_RATE = 60;     // days
const daysOld = d => d ? (parse(S.today) - parse(d)) / 864e5 : 0;
let heard;      // how the reading went: one element, so a redraw keeps its words
const handed = [];         // what you have handed over and not yet saved: kept here so that redrawing the page does not lose it

function missing() {
  const kin = Object.values(S.banks).filter(b => ["bank", "society"].includes(b.type)).sort((a, b) => a.name.localeCompare(b.name));
  const none = kin.filter(b => b.result.score == null), has = new Set(S.savings.rows.filter(x => x.rate != null).map(x => x.bank_id));
  const line = (b, why, url, button) => h("tr", {}, h("td", {}, h("button", { class: "linkish", onclick: () => bankDialog(b.id) }, raw(b.name.split(" (")[0]))), h("td", { class: "small soft" }, why),
    h("td", { class: "small" }, link(url, "Open page")), h("td", { class: "right" }, button));
  const figures = b => h("button", { class: "btn", onclick: () => factsDialog(b.id) }, "Type figures in"), rate = b => h("button", { class: "btn", onclick: () => rateDialog(null, b.id) }, "Type a rate in");
  const part = (key, title, text, rows) => rows.length > 0 && h("details", { open: ui[key], ontoggle: e => ui[key] = e.target.open }, h("summary", {}, title, " ", h("span", { class: "tag" }, rows.length)), h("p", { class: "soft small" }, text), h("div", { class: "scroll" }, h("table", {}, h("tbody", {}, rows))));
  const why = b => REPORTS[b.id]?.[1] || "No figures found yet", useful = none.filter(b => ![FEW, ELSE].includes(why(b))), little = none.filter(b => !useful.includes(b));
  const old = kin.filter(b => b.metrics && b.result.score != null && daysOld(b.metrics.as_of) > OLD_REPORT), newer = kin.filter(b => b.newer);
  const auto = new Set(S.savings.sites.filter(x => x.on && !x.error).map(x => x.bank_id)), stale = new Map();
  for (const x of S.savings.rows) if (x.rate != null && !x.maker && !auto.has(x.bank_id) && daysOld(x.at) > OLD_RATE) stale.set(x.bank_id, x);
  const parts = [
    part("gapNewer", "Newer figures than yours", "You entered figures for these banks, and the app has since got newer ones.", newer.map(b => line(b, `Yours: ${nice(b.metrics.as_of)}. Newer: ${nice(b.newer)}`, null, h("button", { class: "btn", onclick: () => act(() => api("POST", `bank/${b.id}/clear`, { only: "metrics" }), "Now using the newer figures") }, "Use the newer ones")))),
    part("gapScore", "No safety score: the report needs you", "Open the page, save the latest Pillar 3 report or annual report to your computer, then drop it in the box above.", useful.map(b => line(b, why(b), REPORTS[b.id]?.[0], figures(b)))),
    part("gapRates", "No savings rates", "Open the savings page, copy everything on it, then paste it above.", kin.filter(b => !has.has(b.id)).map(b => line(b, BY_HAND.includes(b.id) ? "The app could not read the site" : "No personal savings accounts seen on the site", RATE_PAGES[b.id], rate(b)))),
    part("gapOld", "Reports more than 15 months old", "A newer report is probably out.", old.map(b => line(b, `Dated ${nice(b.metrics.as_of)}`, REPORTS[b.id]?.[0] || b.metrics.source, figures(b)))),
    part("gapStale", "Savings rates more than two months old", "Switch on automatic updates on the Savings rates tab, or paste the page above.", [...stale].map(([id, x]) => line(bank(id), `Dated ${nice(x.at)}`, x.url, h("button", { class: "btn", onclick: () => { ui.bankTab = "savings"; go("banks"); } }, "Savings rates")))),
    part("gapFew", "No safety score: too little is published", "Their latest reports gave fewer than two of the four ratios the score needs, or only figures for a parent group. Worth another look when a new report comes out.", little.map(b => line(b, why(b), REPORTS[b.id]?.[0], figures(b)))),
  ].filter(Boolean);
  return [h("div", { class: "head" }, h("h1", {}, "Missing info")), h("div", { class: "stack" }, handOver(kin), handed.map(x => x.card),
    h("section", { class: "card stack gaps" }, h("h2", {}, "What is missing"), parts.length ? parts : h("p", { class: "soft" }, "Nothing is missing.")))];
}

function handOver(kin) {
  const say = heard ||= h("p", { class: "small", role: "status" }), which = select([["", "Work it out"], ...kin.map(b => [b.id, b.name])], ui.pasteBank || "", { onchange: e => ui.pasteBank = e.target.value });
  const box = h("textarea", { rows: 4, placeholder: "Paste the words from a bank's page here", "aria-label": "Words copied from a page", oninput: e => ui.paste = e.target.value }); box.value = ui.paste || "";
  const take = async files => {
    const bad = []; let n = 0;
    for (const f of files) {
      say.textContent = tr(`Reading ${++n} of ${files.length}. A long report can take a minute.`);
      try {
        const r = await fetch("/api/missing-file", { method: "POST", headers: { "X-File-Name": encodeURIComponent(f.name) }, body: f }), d = await r.json();
        if (r.ok) check(d, f.name); else bad.push([f.name, d.error]);
      } catch { bad.push([f.name, "Could not be read"]); }
    }
    say.replaceChildren(...bad.map(([f, e]) => h("div", {}, raw(f + ": "), e)));
    if (handed.length) render();
  };
  const input = h("input", { type: "file", accept: ".pdf", multiple: true, hidden: true, onchange: e => take([...e.target.files]) });
  return h("section", { class: "card stack" }, h("h2", {}, "Add what you have"),
    h("p", { class: "soft" }, "Some banks don't let apps read their sites. Open the page yourself, then give the app what you saved or copied. It stays on this computer, and nothing is saved until you have checked it."),
    h("div", { class: "drop", ondragover: e => { e.preventDefault(); e.currentTarget.classList.add("over"); }, ondragleave: e => e.currentTarget.classList.remove("over"), ondrop: e => { e.preventDefault(); e.currentTarget.classList.remove("over"); take([...e.dataTransfer.files]); } },
      h("b", {}, "Drop reports here"), h("span", { class: "soft small" }, "PDF files, one or several. The app works out which bank each is from."), h("label", { class: "btn", tabindex: 0, onkeydown: e => { if (["Enter", " "].includes(e.key)) { e.preventDefault(); input.click(); } } }, "Choose files", input)), say,
    h("details", { open: ui.pasteOpen, ontoggle: e => ui.pasteOpen = e.target.open }, h("summary", {}, "Or paste words from a page"), h("div", { class: "stack", style: { "margin-top": "12px" } },
      h("p", { class: "soft small" }, "On the bank's page press Ctrl+A to select everything, then Ctrl+C to copy. Works for savings rates and for figures in a report."), box, h("div", { class: "row" }, field("Bank", which),
        h("button", { class: "btn main", onclick: async e => { const b = e.target; b.disabled = true; say.textContent = ""; try { check(await api("POST", "missing-words", { words: box.value, bank_id: which.value }), null); ui.paste = ""; render(); } catch (x) { say.textContent = tr(x.message); } b.disabled = false; } }, "Read it")))));
}

// One thing handed over: what was found, beside the line it came from, to correct and save.
function check(d, file) {
  const kin = Object.values(S.banks).filter(b => ["bank", "society"].includes(b.type)).sort((a, b) => a.name.localeCompare(b.name));
  const first = d.maybe.filter(x => S.banks[x]), whose = select([["", "Choose the bank"], ...first.map(x => [x, bank(x).name]), ...kin.filter(b => !first.includes(b.id)).map(b => [b.id, b.name])], d.bank_id || "", { required: true });
  const shown = Object.keys(d.ratios).length > 0 || !d.rates.length, dated = dateBox({ name: "as_of", label: "Figures dated", value: d.as_of, past: true }), boxes = {}, err = h("p", { role: "alert", style: { color: "var(--bad)" }, hidden: true }), now = h("p", { class: "soft small" });
  const held = () => { const b = S.banks[whose.value]; now.textContent = b?.metrics ? tr(`The app now has figures dated ${nice(b.metrics.as_of)} for this bank. Saving replaces them.`) : ""; now.hidden = !shown || !b?.metrics; };
  whose.onchange = held; held();
  const ratio = ([k, t, tip]) => {
    const found = d.ratios[k] || [], where = h("div", { class: "from small" }), input = boxes[k] = h("input", { inputmode: "decimal", autocomplete: "off", "aria-label": t, value: found[0]?.value ?? "" });
    const use = x => { input.value = x.value; tell(); }, tell = () => { const x = found.find(f => f.value === parseFloat(input.value.replace(",", ""))); where.replaceChildren(...(x ? [h("span", { class: "soft" }, d.pages > 1 ? `Page ${x.page}: ` : "", raw(x.line))] : [h("span", { class: "soft" }, found.length ? "Your own figure" : "Not found. Type it in if the report gives it.")]),
      ...(found.length > 1 ? [h("div", { class: "pills" }, h("span", { class: "soft" }, "Also in the report:"), found.filter(f => f !== x).map(f => h("button", { type: "button", class: "pill", "data-tip": f.line, onclick: () => use(f) }, fmt2(f.value))))] : [])); };
    input.oninput = tell; tell();
    return h("div", { class: "ratio" }, h("label", { class: "f", "data-tip": tip }, tr(t) + " %", input), where);
  };
  const rates = d.rates.map(x => ({ ...x, on: h("input", { type: "checkbox", checked: true, "aria-label": "Save this rate" }), rate: h("input", { inputmode: "decimal", value: x.rate, "aria-label": "Rate (AER %)" }), name: h("input", { value: x.name, disabled: !!x.key, "aria-label": "Account name" }) }));
  const source = h("input", { type: "url", placeholder: "https://" });
  const item = { card: h("form", { class: "card stack", onsubmit: async e => {
    e.preventDefault(); err.hidden = true;
    const button = e.submitter; if (button) button.disabled = true;
    try {
      const id = whose.value, metrics = shown ? Object.fromEntries(Object.entries(boxes).map(([k, x]) => [k, x.value.trim()]).filter(x => x[1])) : {}, mine = rates.filter(x => x.on.checked), date_ = dated.querySelector("input").value;
      if (!id) throw new Error("Choose the bank");
      if (Object.keys(metrics).length && !date_) throw new Error("Enter the date the figures are for. It is on the front of the report.");
      if (!Object.keys(metrics).length && !mine.length) throw new Error("There is nothing to save yet. Type in at least one figure.");
      if (Object.keys(metrics).length) await api("POST", `bank/${id}/facts`, { metrics, as_of: date_, source: source.value, file });
      for (const x of mine) {
        const own = S.savings.rows.find(r => r.own && r.bank_id === id && r.name === x.name.value.trim());
        await api("POST", "rate" + (own ? "/" + own.item : ""), x.key?.startsWith(id + ":") ? { key: x.key, rate: x.rate.value } : { bank_id: id, name: x.name.value, kind: x.kind, months: x.months || "", rate: x.rate.value, least: own?.least ?? "", most: own?.most ?? "", note: own?.note || "", url: source.value || own?.url || RATE_PAGES[id] || "" });
      }
      handed.splice(handed.indexOf(item), 1); await load();
      const score = bank(id).result.score;
      toast(!Object.keys(metrics).length ? "Rates saved" : score == null ? "Saved. A score needs at least two of the four ratios." : `Saved. Its safety score is ${score.toFixed(1)}.`);
    } catch (x) { err.textContent = tr(x.message); err.hidden = false; }
    if (button) button.disabled = false;
  } }, h("div", { class: "row between" }, h("h2", {}, "Check before saving"), h("span", { class: "soft small" }, file ? raw(file) : "Pasted words")),
    d.maybe.length !== 1 && h("p", { class: "note" }, "The app isn't sure which bank this is. Choose it below."),
    h("div", { class: "grid2" }, field("Bank", whose), shown && group("Figures dated", dated)), now,
    shown && [h("h3", {}, "Ratios for the safety score"), h("p", { class: "soft small" }, "Compare each figure with the line it came from. Use this year's figure, not last year's."), h("div", { class: "ratios" }, METRICS.map(ratio))],
    rates.length > 0 && [h("h3", {}, "Savings rates"), h("p", { class: "soft small" }, "Untick anything that is not an account you want listed. Use the AER where a page gives two rates."),
      h("div", { class: "scroll" }, h("table", { class: "found" }, h("tbody", {}, rates.map(x => h("tr", {}, h("td", {}, x.on), h("td", {}, x.name, h("div", { class: "soft small" }, termOf(x))), h("td", { class: "pc" }, x.rate, h("div", { class: "pills" }, (x.others || []).slice(0, 3).map(o => h("button", { type: "button", class: "pill", onclick: () => x.rate.value = o }, pct(o))))), h("td", { class: "small soft" }, raw(x.line)))))))],
    field("Link to the page (optional)", source), err,
    h("div", { class: "row between" }, h("button", { type: "button", class: "btn plain danger", onclick: () => { handed.splice(handed.indexOf(item), 1); render(); } }, "Discard"), h("button", { class: "btn main" }, "Save"))) };
  handed.unshift(item);
}
const fmt2 = n => n.toLocaleString("en-GB", { maximumFractionDigits: 2 }) + "%";
