// The Savings rates tab on the Banks page. Rates come from savings.py.
const PAYS = {
  prize: ["Prize draw", "warn", "A monthly lottery. No interest is paid, and you may win nothing. The rate is the share of all savings paid out as prizes, not what you will earn."],
  fixed: ["Guaranteed interest", "good", "The rate is fixed for the whole term, so you know what you will get."],
  variable: ["Interest paid, rate can change", "", "Interest is always paid, but the rate can go up or down."],
  profit: ["Expected profit", "", "An Islamic account. The bank expects to pay this rate and normally does, but it is not guaranteed the way interest is."],
  bill: ["Fixed return", "good", "Bought at a discount and repaid in full at the end, so the return is known when you buy and hold to the end."],
};
const KINDS = [["all", "All"], ["easy", "Easy access"], ["notice", "Notice"], ["fixed", "Fixed"]];
const BY_HAND = ["bank-of-scotland", "coventry", "yorkshire", "paragon", "investec", "revolut", "secure-trust", "hampshire-trust", "ford-money", "handelsbanken"];     // tried, and could not be read
const termOf = x => x.kind === "bill" ? "Up to 6 months" : x.kind === "fixed" ? (x.months % 12 ? `${x.months} months` : x.months === 12 ? "1 year" : `${x.months / 12} years`) : x.kind === "notice" ? (x.days ? `${x.days} days' notice` : "Notice") : "Easy access";
const limits = x => x.least && x.most ? `${short(x.least)} to ${short(x.most)}` : x.least ? `From ${short(x.least)}` : x.most ? `Up to ${short(x.most)}` : "";
const pct = n => n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "%";

function coverOf(x) {
  if (S.banks[x.bank_id].type === "treasury") return h("span", { class: "tag good", "data-tip": "Backed by the Treasury, with no £120,000 limit" }, "100% government-backed");
  const r = S.savings.room[x.bank_id];
  if (!r) return h("span", { class: "soft" }, "–");
  return h("span", { class: "small", "data-tip": "How much more each of you could hold at this bank and stay within the FSCS limit" }, ["a", "b"].map(o => h("div", { class: "num" }, raw(person(o)), " ", h("b", {}, gbp(r[o])))));
}

function rateRows(list, { maker = true } = {}) {
  const amount = amountOf(ui.rateAmount);
  return h("table", { class: "rates" }, h("thead", {}, h("tr", {}, h("th", {}, "Rate (AER)"), h("th", {}, "Account"), maker && h("th", {}, "Rating"), h("th", {}, "Access"), h("th", {}, "How it pays"), maker && h("th", {}, "FSCS cover left"), h("th", {}, "Checked"))),
    h("tbody", {}, list.map(x => h("tr", {},
      h("td", { class: "num" }, x.rate == null ? h("button", { class: "linkish", onclick: () => rateDialog(x) }, "Add rate") : [h("b", {}, pct(x.rate)),
        amount > 0 && x.pays !== "prize" && h("div", { class: "soft small", "data-tip": "Before tax, if the rate stays the same" }, `about ${gbp(amount * x.rate / 100)} a year`)]),
      h("td", {}, x.maker ? h("b", {}, x.maker) : maker && h("button", { class: "linkish", onclick: () => bankDialog(x.bank_id) }, bank(x.bank_id).name.split(" (")[0]), h("div", { class: maker ? "small" : "" }, link(x.url, x.own ? raw(x.name) : x.name)),
        x.note && h("div", { class: "soft small" }, x.own ? raw(x.note) : x.note)),
      maker && h("td", {}, x.kind === "bill" ? "–" : chip(bank(x.bank_id).result.score, bank(x.bank_id).result.band)),
      h("td", { class: "small" }, termOf(x), h("div", { class: "soft" }, limits(x))),
      h("td", {}, h("span", { class: "tag wrap " + PAYS[x.pays][1], "data-tip": PAYS[x.pays][2] }, PAYS[x.pays][0])),
      maker && h("td", {}, coverOf(x)),
      h("td", { class: "small soft num" }, x.at ? nice(x.at) : "–", h("div", {}, h("button", { class: "linkish small", "aria-label": `Change the rate for ${bank(x.bank_id).name}, ${x.name}`, onclick: () => rateDialog(x) }, x.item ? "Typed in" : "Change")))))));
}

function savingsPage(tabs) {
  const all = S.savings.rows, box = h("div", { class: "scroll" }), count = h("p", { class: "soft small" });
  const terms = [...new Set(all.filter(x => x.kind === "fixed" && x.months).map(x => x.months))].sort((a, b) => a - b);
  const draw = () => {
    const amount = amountOf(ui.rateAmount), seen = new Set();
    const list = all.filter(x => x.pays !== "prize" && (ui.rateKind === "all" || x.kind === ui.rateKind || ui.rateKind === "fixed" && x.kind === "bill")
      && (ui.rateKind !== "fixed" || !ui.rateTerm || x.months === +ui.rateTerm) && (!amount || (x.least || 0) <= amount && (x.most || Infinity) >= amount))
      .sort((p, q) => (q.rate ?? -1) - (p.rate ?? -1) || (bank(q.bank_id).result.score ?? 0) - (bank(p.bank_id).result.score ?? 0))
      .filter(x => { const id = x.maker || x.bank_id; if (!ui.rateBest) return true; if (seen.has(id)) return false; seen.add(id); return true; });
    count.textContent = tr(ui.rateBest ? `Showing the highest rate from each of ${list.length} providers.` : `Showing ${list.length} accounts.`);
    box.replaceChildren(list.length ? rateRows(list) : h("p", { class: "soft" }, "No accounts match."));
  };
  draw();
  const nsandi = all.filter(x => x.bank_id === "nsandi" && !x.maker);
  return [h("div", { class: "head" }, h("div", { class: "row" }, h("h1", {}, "Banks"), tabs), h("div", { class: "row" },
    h("button", { class: "btn", disabled: !S.savings.sites.some(x => x.on), "data-tip": "Reads the banks you have switched on below", onclick: async e => { e.target.disabled = true; toast("Reading the banks' sites. This can take a minute."); await act(() => api("POST", "rates"), "Rates checked"); } }, "Check rates"),
    h("button", { class: "btn main", onclick: () => rateDialog() }, "Add a rate"))),
  h("div", { class: "stack" },
    h("section", { class: "card stack" }, h("div", { class: "row" },
      seg(KINDS, ui.rateKind, v => { ui.rateKind = v; render(); }, "Type of account"),
      ui.rateKind === "fixed" && select([["", "Any length"], ...terms.map(m => [String(m), termOf({ kind: "fixed", months: m })])], ui.rateTerm, { class: "fit", "aria-label": "Length", onchange: e => { ui.rateTerm = e.target.value; draw(); } }),
      h("label", { class: "row small" }, "Amount", moneyBox({ value: ui.rateAmount, placeholder: "Any", style: { width: "120px" }, oninput: e => { ui.rateAmount = e.target.value; draw(); } })),
      h("label", { class: "check small" }, h("input", { type: "checkbox", checked: ui.rateBest, onchange: e => { ui.rateBest = e.target.checked; draw(); } }), "Only the best from each bank")), count, box,
      h("p", { class: "soft small" }, "This covers the banks listed in this app, not the whole market. Cash ISAs, gilts and money market funds are not included. Check the rate and conditions with the bank before you open an account. For deals elsewhere, see ",
        link("https://moneyfactscompare.co.uk/savings-accounts/", raw("Moneyfacts")), " · ", link("https://www.moneysavingexpert.com/savings/savings-accounts-best-interest/", raw("MoneySavingExpert")))),
    h("section", { class: "card stack" }, h("h2", {}, "NS&I accounts"), h("p", { class: "soft" }, "All are 100% backed by the Treasury. Only Premium Bonds are a lottery: the others always pay interest."), h("div", { class: "scroll" }, rateRows(nsandi, { maker: false }))),
    sitesCard())];
}

function sitesCard() {
  const sites = [...S.savings.sites].sort((a, b) => bank(a.bank_id).name.localeCompare(bank(b.bank_id).name)), on = sites.filter(x => x.on).length;
  const say = x => x.error ? h("span", { class: "tag warn wrap" }, x.error) : x.missed?.length ? h("span", { class: "tag warn wrap" }, `Not found: ${x.missed.length}. Check by hand`) : x.at ? `Read on ${nice(x.at)}` : x.on ? "Reading…" : "";
  const hand = BY_HAND.filter(id => S.banks[id]).map(id => bank(id).name);
  return h("section", { class: "card stack" }, h("h2", {}, "Automatic updates"),
    h("p", { class: "soft" }, "Rates start as they were on 1 January 2027. To keep a bank's rates up to date, open its site, check that its terms allow automated reading, then switch it on. The app also follows the site's own rules for automated visits, unless you tick that the company has agreed. If it is turned away, type the rate in by hand."),
    h("details", { open: ui.sitesOpen, ontoggle: e => ui.sitesOpen = e.target.open }, h("summary", {}, `${on} of ${sites.length} banks switched on`), h("div", { class: "scroll", style: { "margin-top": "12px" } }, h("table", {}, h("tbody", {}, sites.map(x => h("tr", {},
      h("td", {}, h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!x.on, onchange: e => act(() => api("POST", "rate-site", { bank_id: x.bank_id, on: e.target.checked }), e.target.checked ? "Switched on. New rates appear here shortly." : "Switched off") }), bank(x.bank_id).name)),
      h("td", { class: "small" }, link(x.url, "Rates page"), " · ", link(new URL("/", x.url).href, "Website"), " · ", link(new URL("/robots.txt", x.url).href, "Rules for automated visits"),
        x.on && h("label", { class: "check", "data-tip": "Tick only if the company has told you the app may read its rates. Its general rules for automated visits are then not applied." }, h("input", { type: "checkbox", checked: !!x.agreed, onchange: e => act(() => api("POST", "rate-site", { bank_id: x.bank_id, on: true, agreed: e.target.checked }), "Saved") }), "This company has agreed")),
      h("td", { class: "small soft" }, say(x)))))))),
    hand.length > 0 && h("p", { class: "soft small" }, "The app could not read these, so add their rates by hand: ", raw(hand.join(", ")), ". The smaller societies are not set up yet and can be added the same way."));
}

function rateDialog(x) {
  const remove = x?.item && (async () => { if (await act(() => api("DELETE", `rate/${x.item}`), x.own ? "Deleted" : "Back to the bank's own rate")) closeDialog(); });
  const rate = field("Rate (AER %)", h("input", { name: "rate", inputmode: "decimal", required: true, value: x?.rate ?? "", autocomplete: "off" }));
  if (x && !x.own) return formDialog(`${x.maker || bank(x.bank_id).name}: ${x.name}`, [h("p", { class: "soft" }, x.kind === "bill" ? "Sold at weekly auctions through banks and brokers. Enter the latest yearly yield." : "Your rate is used until you delete it.", " ", link(x.url, "Open the page")), rate], d => api("POST", "rate", { ...d, key: x.key }), { remove });
  const kind = select(KINDS.slice(1), x?.kind || "easy", { name: "kind" }), months = field("Months fixed", h("input", { name: "months", inputmode: "numeric", value: x?.months || "" }));
  const sync = () => months.hidden = kind.value !== "fixed"; kind.onchange = sync; sync();
  const choices = Object.values(S.banks).filter(b => ["bank", "society", "treasury"].includes(b.type)).sort((a, b) => a.name.localeCompare(b.name)).map(b => [b.id, b.name]);
  formDialog(x ? "Change rate" : "Add a rate", [h("div", { class: "grid2" }, field("Bank", select(choices, x?.bank_id, { name: "bank_id" })), field("Account name", h("input", { name: "name", required: true, maxlength: 80, value: x?.name || "" })), field("Type", kind), rate, months,
    field("Minimum", moneyBox({ name: "least", value: x?.least ?? "" })), field("Maximum", moneyBox({ name: "most", value: x?.most ?? "" }))), field("Conditions", h("input", { name: "note", maxlength: 200, value: x?.note || "", placeholder: "e.g. New customers only" })), field("Link", h("input", { type: "url", name: "url", value: x?.url || "", placeholder: "https://" }))],
    d => api("POST", "rate" + (x ? "/" + x.item : ""), d), { remove });
}
