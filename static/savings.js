// The Savings rates tab on the Banks page. Rates come from savings.py.
const PAYS = {
  prize: ["Prize draw", "warn", "A monthly lottery. No interest is paid, and you may win nothing. The rate is the share of all savings paid out as prizes, not what you will earn."],
  fixed: ["Guaranteed interest", "good", "The rate is fixed for the whole term, so you know what you will get."],
  variable: ["Interest paid, rate can change", "", "Interest is always paid, but the rate can go up or down."],
  profit: ["Expected profit", "", "An Islamic account. The bank expects to pay this rate and normally does, but it is not guaranteed the way interest is."],
  bill: ["Fixed return", "good", "Bought at a discount and repaid in full at the end, so the return is known when you buy and hold to the end."],
};
const KINDS = [["all", "All"], ["easy", "Easy access"], ["notice", "Notice"], ["fixed", "Fixed"]];
const BY_HAND = ["arbuthnot", "c-hoare", "cynergy", "monmouthshire", "chorley", "paragon", "investec", "revolut", "secure-trust", "hampshire-trust", "handelsbanken"];     // tried, and could not be read
const termOf = x => x.kind === "bill" ? "Up to 6 months" : x.kind === "fixed" ? (x.months % 12 ? `${x.months} months` : x.months === 12 ? "1 year" : `${x.months / 12} years`) : x.kind === "notice" ? (x.days ? `${x.days} days' notice` : "Notice") : "Easy access";
const limits = x => x.least && x.most ? `${short(x.least)} to ${short(x.most)}` : x.least ? `From ${short(x.least)}` : x.most ? `Up to ${short(x.most)}` : "";
const pct = n => n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "%";

const nameOf = x => x.maker || bank(x.bank_id).name.split(" (")[0];

// A round badge with the bank's initials. No logos: they belong to the banks.
function badge(x) {
  const words = nameOf(x).replace(/^The /, "").replace(/&/g, "").split(/\s+/).filter(Boolean), n = [...x.bank_id].reduce((s, c) => s + c.charCodeAt(0), 0) % 8 + 1;
  return h("span", { class: "initials", "aria-hidden": "true", style: { "--tint": `var(--c${n})` } }, raw(words.length > 1 ? words[0][0] + words[1][0] : words[0].slice(0, 2)));
}

function coverOf(x) {
  if (S.banks[x.bank_id].type === "treasury") return "100% government-backed";
  const r = S.savings.room[x.bank_id];
  return r ? ["a", "b"].map(o => h("div", { class: "num" }, raw(person(o)), " ", h("b", {}, gbp(r[o])))) : "–";
}

function offer(x, toggle) {
  const amount = amountOf(ui.rateAmount), b = bank(x.bank_id), room = S.savings.room[x.bank_id];
  const more = x.rate == null || !toggle || !ui.rateBest ? 0 : othersAt(x).length, open = ui.openRate === x.key;
  return h("li", { class: "offer" + (more ? " more" : "") + (more && open ? " open" : ""), onclick: e => more && !e.target.closest("a, button") && toggle(x) }, badge(x),
    h("div", { class: "who" }, more ? h("button", { class: "opener", "data-key": x.key, "aria-expanded": String(open), "data-tip": open ? "Hide its accounts" : "See all its accounts", onclick: () => toggle(x) }, h("b", {}, raw(nameOf(x))), h("span", { class: "chevron", "aria-hidden": "true" }, raw("›"))) : h("b", {}, raw(nameOf(x))), h("div", { class: "pills" }, x.kind !== "bill" && chip(b.result.score, b.result.score == null ? "Not enough data to score fairly" : `Safety rating: ${b.result.band}`),
      x.who && h("span", { class: "pill" }, x.who), amount > 0 && room && amount > Math.max(room.a, room.b) && h("span", { class: "pill warn", "data-tip": "This amount is more than either of you has left under the FSCS limit at this bank. A joint account counts as half each." }, amount / 2 <= Math.min(room.a, room.b) ? "FSCS covered only if joint" : "Over your FSCS cover"))),
    h("div", { class: "what" }, h("div", {}, x.own ? raw(x.name) : x.name), h("div", { class: "pills" }, h("span", { class: "tag wrap " + PAYS[x.pays][1], "data-tip": PAYS[x.pays][2] }, PAYS[x.pays][0]), x.kind !== "fixed" && h("span", { class: "soft small" }, termOf(x)))),
    h("div", { class: "aer", card: x.rate == null ? null : () => rateCard(x) }, x.rate == null ? h("span", { class: "soft small" }, "No rate yet") : [h("b", { class: "num" }, pct(x.rate)), x.promo && h("span", { class: "bolt", role: "img", "aria-label": "Promo rate" }, raw("⚡"))],
      h("div", { class: "soft small" }, amount > 0 && x.rate != null && x.pays !== "prize" ? `about ${gbp(amount * x.rate / 100)} a year` : { prize: "Prize rate", fixed: "Fixed", variable: "Variable", profit: "Expected", bill: "Fixed" }[x.pays])),
    h("div", { class: "least" }, h("span", { class: "label soft small" }, "Minimum"), h("span", { class: "num" }, x.least != null ? gbp(x.least) : h("span", { class: "soft small", "data-tip": "The bank's rates page does not say. Check before you apply." }, "Not stated"))),
    h("div", { class: "acts" }, h("button", { class: "btn go", "aria-label": `Details: ${nameOf(x)}, ${x.name}`, onclick: () => x.rate == null ? rateDialog(x) : offerDialog(x) }, x.rate == null ? "Add rate" : "Details"), http(x.url) && h("a", { class: "btn", href: x.url, target: "_blank", rel: "noopener noreferrer", "aria-label": `Visit ${nameOf(x)}` }, "Visit ↗")));
}

// Who can have an account and what it asks of you, as far as the bank's rates page says.
const rulesOf = x => [x.who || "No restriction on who can apply was noted", x.least || x.most ? `Balance: ${limits(x)}` : "Minimum balance not stated",
  x.kind === "fixed" ? `Locked in for ${termOf(x)}` : x.kind === "notice" && x.days ? `Give ${x.days} days' notice to withdraw` : null, x.note && (x.own ? raw(x.note) : x.note)].filter(Boolean);
// Ties your money up for more than six months: by its term, by the notice it needs, or by allowing one withdrawal a year or none.
const locked = x => x.kind === "fixed" ? x.months > 6 : x.kind === "notice" ? x.days > 180 : x.kind === "easy" && /\bsingle access|\baccess x1\b|\b(one|1|no) withdrawals?\b/i.test(`${x.name} ${x.note || ""}`);
const othersAt = x => x.maker ? [] : S.savings.rows.filter(y => y.bank_id === x.bank_id && !(ui.rateFree && locked(y)) && !y.maker && y.key !== x.key && y.rate != null).sort((p, q) => q.rate - p.rate);

const rateCard = x => h("div", { class: "stack tight" }, h("div", {}, h("b", {}, raw(nameOf(x))), h("div", { class: "soft" }, x.own ? raw(x.name) : x.name)),      // what appears when the mouse rests on a rate
  h("div", {}, h("b", { class: "small" }, "To qualify"), h("ul", { class: "rules" }, rulesOf(x).map(r => h("li", {}, r)))));

// Everything a bank offers, indented under its row: the account in the row first, then the rest.
function products(x) {
  const one = (y, main) => h("li", {}, h("div", { class: "what" }, h(main ? "b" : "span", {}, y.own ? raw(y.name) : y.name), h("div", { class: "pills" }, main && h("span", { class: "pill" }, "Main product"), h("span", { class: "tag wrap " + PAYS[y.pays][1], "data-tip": PAYS[y.pays][2] }, PAYS[y.pays][0]), y.who && h("span", { class: "pill" }, y.who))),
    h("div", { class: "aer", card: () => rateCard(y) }, h("b", { class: "num" }, pct(y.rate)), y.promo && h("span", { class: "bolt", role: "img", "aria-label": "Promo rate" }, raw("⚡"))),
    h("div", { class: "least small" }, h("span", { class: "label soft" }, "Minimum"), y.least != null ? gbp(y.least) : h("span", { class: "soft" }, "Not stated")),
    h("button", { class: "btn", "aria-label": `Details: ${nameOf(y)}, ${y.name}`, onclick: () => offerDialog(y) }, "Details"));
  return h("li", { class: "products" }, h("ul", { "aria-label": `Accounts at ${nameOf(x)}` }, one(x, true), othersAt(x).map(y => one(y))));
}

function offerDialog(x) {
  const b = bank(x.bank_id), row = (t, v) => v && h("tr", {}, h("th", {}, t), h("td", {}, v));
  openDialog(h("div", { class: "stack" }, h("div", { class: "row" }, badge(x), h("div", {}, h("h2", {}, raw(nameOf(x))), h("div", { class: "soft" }, x.own ? raw(x.name) : x.name))),
    h("div", { class: "aer big" }, h("b", { class: "num" }, pct(x.rate)), " AER"),
    h("table", { class: "offer-facts" }, h("tbody", {}, row("How it pays", [h("b", {}, PAYS[x.pays][0]), h("div", { class: "soft small" }, PAYS[x.pays][2])]), row("Access", termOf(x)), row("Balance allowed", limits(x) || "Not stated"),
      row("Who can apply", x.who), row("Conditions", x.note && (x.own ? raw(x.note) : x.note)), row("Safety rating", x.kind !== "bill" && [chip(b.result.score, b.result.band), " ", h("button", { class: "linkish", onclick: () => bankDialog(x.bank_id) }, "See why")]),
      row(b.type === "treasury" ? "Protection" : "FSCS cover left", coverOf(x)), row("Checked", x.at && [nice(x.at), x.item && [" · ", "Typed in"]]))),
    h("div", { class: "row between" }, h("button", { class: "btn", onclick: () => rateDialog(x) }, "Change rate"), h("div", { class: "row" }, h("button", { class: "btn", onclick: closeDialog }, "Close"), http(x.url) && h("a", { class: "btn go", href: x.url, target: "_blank", rel: "noopener noreferrer" }, "Visit ↗")))));
}

// Your own accounts, slotted in where their rates rank.
function ownRow(x, list) {
  const place = list.filter(y => y.rate > x.rate).length + 1;
  return h("li", { class: "offer-mine" }, h("button", { onclick: () => go("accounts") }, h("b", {}, "Your account"), h("span", {}, raw([bank(x.bank_id).name.split(" (")[0], x.label].filter(Boolean).join(", "))), h("b", { class: "num" }, pct(x.rate)), h("span", { class: "soft" }, place > list.length ? "Below every rate shown" : `Would rank ${place} of ${list.length + 1}`)));
}

// Part of a banking or company group based outside the UK. Everything else counts as a UK bank, including those with private investors from abroad.
const OVERSEAS = ["santander", "tsb", "cater-allen", "handelsbanken", "chase", "marcus", "aldermore", "aib-ni", "bank-of-ireland-uk", "al-rayan", "brown-shipley", "danske", "ford-money", "gatehouse", "rci", "triodos"];
// The groups in the Bank of England's 2025 Bank Capital Stress Test, which hold about 75% of UK lending. The seventh, Standard Chartered, is not in this app.
const MAJOR = ["barclays", "hsbc", "lloyds", "bank-of-scotland", "nationwide", "natwest", "rbs", "coutts", "santander", "tsb", "cater-allen"];

const TABS = [...KINDS, ["nsandi", "NS&I"]];
function savingsPage(tabs) {
  const all = S.savings.rows, box = h("ul", { class: "offers" }), count = h("p", { class: "soft small" }), head = h("div", { class: "offer-head soft small" }), gov = ui.rateKind === "nsandi";
  const terms = [...new Set(all.filter(x => x.kind === "fixed" && x.months).map(x => x.months))].sort((a, b) => a - b);
  const sorter = (k, t) => h("button", { class: k, "aria-label": `Sort by ${t}`, onclick: () => { ui.rateUp = ui.rateSort === k ? !ui.rateUp : k === "least"; ui.rateSort = k; draw(); } }, t, " ", raw(ui.rateSort === k ? ui.rateUp ? "↑" : "↓" : "↕"));
  const toggleBank = x => { ui.openRate = ui.openRate === x.key ? null : x.key; draw(); hideTip(); [...box.querySelectorAll(".opener")].find(b => b.dataset.key === x.key)?.focus({ preventScroll: true }); };
  const draw = () => {
    const amount = amountOf(ui.rateAmount), seen = new Set(), up = ui.rateUp ? 1 : -1, get = x => ui.rateSort === "least" ? x.least : ui.rateSort === "safety" ? x.maker ? null : bank(x.bank_id).result.score : x.rate;
    const list = all.filter(x => gov ? x.bank_id === "nsandi" && !x.maker : x.pays !== "prize" && (ui.rateKind === "all" || x.kind === ui.rateKind || ui.rateKind === "fixed" && x.kind === "bill")
      && (ui.rateKind !== "fixed" || !ui.rateTerm || x.months === +ui.rateTerm) && (ui.ratePromo || !x.promo) && (!ui.rateSafe || bank(x.bank_id).result.band === "Very strong") && (!ui.rateFree || !locked(x)) && (!ui.rateUK || !OVERSEAS.includes(x.bank_id)) && (!ui.rateMajor || MAJOR.includes(x.bank_id)))
      .filter(x => !amount || (x.least || 0) <= amount && (x.most || Infinity) >= amount)
      .sort((p, q) => (q.rate ?? -1) - (p.rate ?? -1) || (bank(q.bank_id).result.score ?? 0) - (bank(p.bank_id).result.score ?? 0))
      .filter(x => { const id = x.maker || x.bank_id; if (gov || !ui.rateBest) return true; if (seen.has(id)) return false; seen.add(id); return true; })
      .sort((p, q) => { const a = get(p), b = get(q); return (a == null) - (b == null) || (a == null ? 0 : (a - b) * up); });
    const rows = [], mine = gov || ui.rateSort !== "rate" ? [] : S.holdings.filter(x => x.rate > 0 && S.banks[x.bank_id] && (ui.rateKind === "all" || x.access === ui.rateKind)).sort((p, q) => (p.rate - q.rate) * up);
    for (const x of list) {
      while (mine.length && (x.rate == null || (x.rate - mine[0].rate) * up >= 0)) rows.push(ownRow(mine.shift(), list));
      rows.push(offer(x, !gov && toggleBank));
      if (!gov && ui.rateBest && ui.openRate === x.key && othersAt(x).length) rows.push(products(x));
    }
    if (list.length) rows.push(...mine.map(x => ownRow(x, list)));
    if (!gov && !S.holdings.some(x => x.rate > 0) && list.length) rows.splice(3, 0, h("li", { class: "offer-mine" }, h("button", { onclick: () => go("accounts") }, h("b", {}, "+ Add your account"), h("span", { class: "soft" }, "Enter its interest rate to see where it ranks"))));
    head.replaceChildren(h("div", { class: "wide" }, h("span", {}, "Provider"), sorter("safety", "Safety rating")), h("span", { class: "what" }, tr("Product")), sorter("rate", "AER"), sorter("least", "Minimum"));
    count.textContent = tr(gov ? "All are 100% backed by the Treasury. Only Premium Bonds are a lottery: the others always pay interest." : ui.rateBest ? `Showing the highest rate from each of ${list.length} providers.` : `Showing ${list.length} accounts.`);
    box.replaceChildren(...(list.length ? rows : [h("li", { class: "soft" }, "No accounts match.")]));
  };
  const toggle = (k, t, tip) => h("label", { class: "toggle", "data-tip": tip }, t, h("input", { type: "checkbox", role: "switch", checked: ui[k], onchange: e => { ui[k] = e.target.checked; draw(); } }));
  draw();
  return [h("div", { class: "head" }, h("div", { class: "row" }, h("h1", {}, "Banks"), tabs), h("div", { class: "row" },
    h("button", { class: "btn", disabled: !S.savings.sites.some(x => x.on), "data-tip": "Reads the banks you have switched on below", onclick: async e => { e.target.disabled = true; toast("Reading the banks' sites. This can take a minute."); await act(() => api("POST", "rates"), "Rates checked"); } }, "Check rates"),
    h("button", { class: "btn main", onclick: () => rateDialog() }, "Add a rate"))),
  h("div", { class: "stack" },
    h("section", { class: "card market" }, h("div", { class: "kinds", role: "group", "aria-label": "Type of account" }, TABS.map(([v, t]) => h("button", { type: "button", "aria-pressed": String(ui.rateKind === v), onclick: () => { ui.rateKind = v; render(); } }, ui.rateKind === v && raw("✓ "), t))),
      h("div", { class: "options" }, h("label", { class: "saving" }, "Saving", moneyBox({ value: ui.rateAmount, placeholder: "10,000", oninput: e => { ui.rateAmount = e.target.value; draw(); } })),
        ui.rateKind === "fixed" && select([["", "Any length"], ...terms.map(m => [String(m), termOf({ kind: "fixed", months: m })])], ui.rateTerm, { class: "fit", "aria-label": "Length", onchange: e => { ui.rateTerm = e.target.value; draw(); } }),
        toggle("rateFree", "No lock-in over 6 months", "Hides accounts that tie your money up for more than 6 months: longer fixed terms, notice of more than 180 days, and easy access accounts that allow one withdrawal a year or none. Accounts that allow two or more withdrawals a year stay."),
        !gov && [toggle("rateSafe", "Very strong banks only", "Safety rating of 8.2 or more out of 10. Banks without a score are left out."),
          toggle("rateUK", "UK banks only", "Leaves out banks owned by a group based outside the UK, such as Santander, TSB, Chase and Marcus. Their UK savings can still be FSCS protected."),
          toggle("rateMajor", "Major banks only", "The groups in the Bank of England's 2025 stress test, which hold about 75% of UK lending: Barclays, HSBC, Lloyds, Nationwide, NatWest and Santander UK, with the banks they own."), toggle("ratePromo", "Promo rates"), toggle("rateBest", "One row per bank", "On: each bank shows its best rate, and selecting it opens its other accounts. Off: every account has its own row.")]),
      count, head, box,
      h("p", { class: "soft small" }, "This covers the banks listed in this app, not the whole market. Cash ISAs, gilts and money market funds are not included. Check the rate and conditions with the bank before you open an account. For deals elsewhere, see ",
        link("https://moneyfactscompare.co.uk/savings-accounts/", raw("Moneyfacts")), " · ", link("https://www.moneysavingexpert.com/savings/savings-accounts-best-interest/", raw("MoneySavingExpert")))),
    sitesCard(), gapsCard())];
}

function sitesCard() {
  const sites = [...S.savings.sites].sort((a, b) => bank(a.bank_id).name.localeCompare(bank(b.bank_id).name)), on = sites.filter(x => x.on).length;
  const say = x => x.error ? h("span", { class: "tag warn wrap" }, x.error) : x.missed?.length ? h("span", { class: "tag warn wrap" }, `Not found: ${x.missed.length}. Check by hand`) : x.at ? `Read on ${nice(x.at)}` : x.on ? "Reading…" : "";
  return h("section", { class: "card stack" }, h("h2", {}, "Automatic updates"),
    h("p", { class: "soft" }, "Rates start as they were on 1 January 2027. To keep a bank's rates up to date, open its site, check that its terms allow automated reading, then switch it on. The app also follows the site's own rules for automated visits, unless you tick that the company has agreed. If it is turned away, type the rate in by hand."),
    h("details", { open: ui.sitesOpen, ontoggle: e => ui.sitesOpen = e.target.open }, h("summary", {}, `${on} of ${sites.length} banks switched on`), h("div", { class: "scroll", style: { "margin-top": "12px" } }, h("table", {}, h("tbody", {}, sites.map(x => h("tr", {},
      h("td", {}, h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!x.on, onchange: e => act(() => api("POST", "rate-site", { bank_id: x.bank_id, on: e.target.checked }), e.target.checked ? "Switched on. New rates appear here shortly." : "Switched off") }), bank(x.bank_id).name)),
      h("td", { class: "small" }, link(x.url, "Rates page"), " · ", link(new URL("/", x.url).href, "Website"), " · ", link(new URL("/robots.txt", x.url).href, "Rules for automated visits"),
        x.on && h("label", { class: "check", "data-tip": "Tick only if the company has told you the app may read its rates. Its general rules for automated visits are then not applied." }, h("input", { type: "checkbox", checked: !!x.agreed, onchange: e => act(() => api("POST", "rate-site", { bank_id: x.bank_id, on: true, agreed: e.target.checked }), "Saved") }), "This company has agreed")),
      h("td", { class: "small soft" }, say(x)))))))));
}

// What the app does not hold, worked out from the rates it has. Each name opens the form to add a rate.
function gapsCard() {
  const rows = S.savings.rows.filter(x => x.rate != null && !x.maker), has = (id, k) => rows.some(x => x.bank_id === id && x.kind === k);
  const banks_ = Object.values(S.banks).filter(b => ["bank", "society"].includes(b.type)).sort((a, b) => a.name.localeCompare(b.name));
  const none = banks_.filter(b => !rows.some(x => x.bank_id === b.id)), some = banks_.filter(b => !none.includes(b));
  const groups = [["No rates: the app could not read the site", none.filter(b => BY_HAND.includes(b.id))], ["No rates: no personal savings accounts seen on the site", none.filter(b => !BY_HAND.includes(b.id))],
    ["No easy access rate", some.filter(b => !has(b.id, "easy"))], ["No fixed rate", some.filter(b => !has(b.id, "fixed"))],
    ["Minimum deposit not stated for some accounts", some.filter(b => rows.some(x => x.bank_id === b.id && x.least == null))]].filter(g => g[1].length);
  return h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Missing savings data"), h("button", { class: "btn", onclick: () => go("missing") }, "Missing info")),
    h("p", { class: "soft" }, `${none.length} of ${banks_.length} banks have no savings rate here. A missing type may mean the bank does not offer it, or that the app has not found it. Select a bank to add a rate by hand.`),
    h("details", { open: ui.gapsOpen, ontoggle: e => ui.gapsOpen = e.target.open }, h("summary", {}, "See what is missing"), groups.map(([t, list]) => h("div", { class: "gap" }, h("h3", {}, t, " ", h("span", { class: "tag" }, list.length)),
      h("div", { class: "pills" }, list.map(b => h("button", { class: "pill", onclick: () => rateDialog(null, b.id) }, raw(b.name.split(" (")[0]))))))));
}

function rateDialog(x, bankId) {
  const remove = x?.item && (async () => { if (await act(() => api("DELETE", `rate/${x.item}`), x.own ? "Deleted" : "Back to the bank's own rate")) closeDialog(); });
  const rate = field("Rate (AER %)", h("input", { name: "rate", inputmode: "decimal", required: true, value: x?.rate ?? "", autocomplete: "off" }));
  if (x && !x.own) return formDialog(`${x.maker || bank(x.bank_id).name}: ${x.name}`, [h("p", { class: "soft" }, x.kind === "bill" ? "Sold at weekly auctions through banks and brokers. Enter the latest yearly yield." : "Your rate is used until you delete it.", " ", link(x.url, "Open the page")), rate], d => api("POST", "rate", { ...d, key: x.key }), { remove });
  const kind = select(KINDS.slice(1), x?.kind || "easy", { name: "kind" }), months = field("Months fixed", h("input", { name: "months", inputmode: "numeric", value: x?.months || "" }));
  const sync = () => months.hidden = kind.value !== "fixed"; kind.onchange = sync; sync();
  const choices = Object.values(S.banks).filter(b => ["bank", "society", "treasury"].includes(b.type)).sort((a, b) => a.name.localeCompare(b.name)).map(b => [b.id, b.name]);
  formDialog(x ? "Change rate" : "Add a rate", [h("div", { class: "grid2" }, field("Bank", select(choices, x?.bank_id || bankId, { name: "bank_id" })), field("Account name", h("input", { name: "name", required: true, maxlength: 80, value: x?.name || "" })), field("Type", kind), rate, months,
    field("Minimum", moneyBox({ name: "least", value: x?.least ?? "" })), field("Maximum", moneyBox({ name: "most", value: x?.most ?? "" }))), field("Conditions", h("input", { name: "note", maxlength: 200, value: x?.note || "", placeholder: "e.g. New customers only" })), field("Link", h("input", { type: "url", name: "url", value: x?.url || "", placeholder: "https://" }))],
    d => api("POST", "rate" + (x ? "/" + x.item : ""), d), { remove });
}
