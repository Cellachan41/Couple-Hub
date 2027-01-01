"""Savings rates, read from each bank's own website.

Every account below is found by its own name on the bank's page, so a stray percentage is never picked up. If the name has
gone, or the rate has jumped oddly, the last rate seen is kept and shown with its date. A site that refuses automated visits,
in its robots.txt or by turning the request away, is left alone. Only sites switched on in the app are read. Where you have ticked that a
company has agreed, its robots.txt is not consulted, but being turned away is still final. Cash ISAs are not included.
"""
import html
import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.robotparser
from datetime import date
from pathlib import Path

import sources

SEED = Path(__file__).with_name("savings.json")      # the rates found when this version was made
LOW, HIGH = 0.3, 9          # anything outside this is not a believable savings rate
JUMP = 1.5                  # nor is a move bigger than this between two checks
EDGE = [Path(p) for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")]
LIST = []


def bank(bank_id, url, *accounts, note=None, who=None, least=None, most=None, browser=False):
    """accounts: (name, "easy" | "notice" | months fixed, pattern, {extras}). In a pattern ~ stands for the rate, after at most a few characters."""
    for name, kind, find, *more in accounts:
        extra = more[0] if more else {}
        LIST.append({"key": f"{bank_id}:{name}", "bank_id": bank_id, "name": name, "url": url, "browser": browser, "note": note, "who": who, "promo": False, "least": least, "most": most,
                     "kind": "fixed" if isinstance(kind, int) else kind, "months": kind if isinstance(kind, int) else None, "pays": "profit" if note == PROFIT else "fixed" if isinstance(kind, int) else "variable",
                     **extra, "find": find.replace("~", r".{0,6}?(?<![\d.])(\d(?:\.\d\d?)?)%")})


# The smallest and largest balance each bank's page gives for a type of account, where it is not set with the account itself.
LIMITS = {
    "lloyds": {"fixed": (500, None), "easy": (1, None)}, "leeds": {"fixed": (100, None), "easy": (1_000, None)}, "aldermore": {"fixed": (1_000, None), "easy": (1_000, None)},
    "chase": {"easy": (None, 3_000_000)}, "metro": {"fixed": (500, None), "easy": (1, None)}, "principality": {"fixed": (500, None)}, "utb": {"fixed": (5_000, 1_000_000), "easy": (5_000, 150_000)},
    "rci": {"fixed": (1_000, 1_000_000), "easy": (100, 250_000)}, "allica": {"fixed": (10_000, None), "notice": (10_000, None)}, "newcastle": {"fixed": (1, None), "easy": (1, None)},
    "gb-bank": {k: (1_000, 100_000) for k in ("fixed", "notice", "easy")}, "hodge": {"fixed": (1_000, 1_000_000), "easy": (1, 250_000)}, "shawbrook": {"fixed": (1_000, 2_000_000), "notice": (1_000, None)},
    "atom": {"easy": (1, None)}, "zopa": {"easy": (1, 250_000)}, "oaknorth": {"easy": (1, None)}, "starling": {"easy": (1, 1_000_000)}, "monzo": {"easy": (1, None)},
    "kent-reliance": {"fixed": (1_000, None), "notice": (1_000, None), "easy": (1, None)}, "santander": {"easy": (1, 2_000_000)}, "co-op-bank": {"fixed": (1_000, None)},
}


def years(words, *ns, name="{} year fixed"):
    return [(name.format(n), n * 12, words.replace("#", str(n))) for n in ns]


NEW, OWN = "New customers only", "Existing customers only"
BONUS = {"note": "Includes a bonus for the first 12 months.", "promo": True}
LIMITED = "The rate drops if you make more than the allowed withdrawals."
PROFIT = "Islamic bank: pays profit, not interest."

bank("nationwide", "https://www.nationwide.co.uk/savings/compare-savings-accounts-and-isas",
     ("1 year fixed", 12, r"Lock it away for a year and earn interest\. ~"), *years(r"Lock it away for # years and earn interest\. ~", 2, 3, 5),
     ("Triple Access saver", "easy", r"Access Saver Make up to 3 withdrawals without your interest rate reducing\. ~", {"note": LIMITED}))
bank("lloyds", "https://www.lloydsbank.com/savings/fixed-rate.html", ("1 year fixed", 12, r"Account Online Fixed Bond Interest rate ~"))
bank("lloyds", "https://www.lloydsbank.com/savings/instant-access.html", ("Limited Access Saver", "easy", r"Account Limited Access Saver Interest rate ~", {"note": LIMITED}))
bank("skipton", "https://www.skipton.co.uk/savings/compare-all-savings-rates", *years(r"\b# Year Fixed Rate Bond ~", 2, 3),
     ("Two Access Saver", "easy", r"Two Access Saver ~", {"note": "Two withdrawals a year."}), least=1)
bank("leeds", "https://www.leedsbuildingsociety.co.uk/savings/compare-our-savings-accounts/", *years(r"\b# Year Fixed Rate Bond \(Issue \d+\) Interest rate ~", 1, 2),
     ("Online Access Saver", "easy", r"Online Access Saver \(Issue \d+\) Interest rate ~"))
bank("aldermore", "https://www.aldermore.co.uk/savings-accounts/personal-savings-accounts/fixed-rate-savings-accounts/",
     ("9 month fixed", 9, r"\b9 Month Fixed Rate Savings Account Interest rate \(AER\*\) ~"), *years(r"\b# Year Fixed Rate Savings Account Interest rate \(AER\*\) ~", 1, 2, 3, 4, 5),
     ("18 month fixed", 18, r"\b18 Month Fixed Rate Savings Account Interest rate \(AER\*\) ~"))
bank("aldermore", "https://www.aldermore.co.uk/savings-accounts/personal-savings-accounts/easy-access-savings-accounts/",
     ("Double Access Account", "easy", r"Double Access Account Issue \d+ Interest rate \(AER\*\) ~", {"note": LIMITED}))
bank("close-brothers", "https://www.closesavings.co.uk/personal/savings-accounts/fixed-rate-bond", *years(r"\b# Year ~", 1, 2, 3, 5))
bank("close-brothers", "https://www.closesavings.co.uk/personal/savings-accounts/easy-access-account", ("Easy Access Account", "easy", r"Easy Access Account Easy Access ~", {"least": 10_000}))
bank("close-brothers", "https://www.closesavings.co.uk/personal/savings-accounts/notice-account", ("95 day notice", "notice", r"95 Day Notice Account ~", {"days": 95, "least": 10_000}))
bank("chase", "https://www.chase.co.uk/gb/en/product/chase-saver-account/",
     ("Chase Saver", "easy", r"It['’]ll give you ~", {"who": "Needs their current account", "note": "New customers may get a boost, which is not counted here."}))
bank("metro", "https://www.metrobankonline.co.uk/savings/products/fixed-term-savings/", ("1 year fixed", 12, r"\b1 year Fixed Term Savings account Annual ~"),
     ("18 month fixed", 18, r"\b18 month Fixed Term Savings account Annual ~"), ("3 year fixed", 36, r"\b3 years Fixed Term Savings account Annual ~"))
bank("metro", "https://www.metrobankonline.co.uk/savings/products/instant-access-savings/", ("Instant Access Savings", "easy", r"Make your money grow with ~"))
bank("charter-savings", "https://www.chartersavingsbank.co.uk/AtAGlance", *years(r"\b# Year Fixed Rate Bond AER\* ~", 1, 2),
     ("Easy Access", "easy", r"Easy Access Issue \d+ AER\* ~", {"least": 1}), least=5_000, most=1_000_000)
bank("principality", "https://www.principality.co.uk/home/savings/savings-accounts", *years(r"\b# Year Fixed Rate Bond Fixed term bond ~", 1, 2, 3, 5))
_T = r"1 year 18 months 2 years 3 years 5 years(?: \d\.\d\d?% AER){#} ~"
bank("tandem", "https://www.tandem.co.uk/save/fixed-saver", *[(n, m, _T.replace("#", str(i))) for i, (n, m) in enumerate((("1 year fixed", 12), ("18 month fixed", 18), ("2 year fixed", 24), ("3 year fixed", 36), ("5 year fixed", 60)))],
     ("Instant Access Saver", "easy", r"Instant Access Saver No term ~", BONUS))
bank("al-rayan", "https://www.alrayanbank.co.uk/whole-savings-range", *[(f"{m} month fixed", m, rf"\b{m} Month Fixed Term Deposit £[\d,]+ ~") for m in (12, 24, 36)],
     ("Everyday Saver", "easy", r"Everyday Saver \(Issue \d+\) £[\d,]+ ~"), note=PROFIT, least=10_000)
bank("triodos", "https://www.triodos.co.uk/savings", ("1 year Ethical Savings Bond", 12, r"Ethical Savings Bonds Fixed interest rate for 1 year ~", {"least": 500}))
bank("utb", "https://www.utbank.co.uk/deposits/personal/", ("6 month fixed", 6, r"UTB 6 Month Bond \S+ Gross ?/ ?~"), ("9 month fixed", 9, r"UTB 9 Month Bond \S+ Gross ?/ ?~"),
     ("15 month fixed", 15, r"UTB 15 Month Bond ~"), ("18 month fixed", 18, r"UTB 18 Month Bond ~"), *years(r"UTB # Year Bond ~", 1, 2, 3, 5),
     ("Easy Access Account", "easy", r"UTB Easy Access Account ~"), ("Limited Access Saver", "easy", r"UTB Limited Access Saver Accounts ~", {"note": LIMITED}))
bank("gatehouse", "https://gatehousebank.com/personal/savings/fixed-term-deposits", *years(r"\b# Year Fixed Term Woodland Saver ~", 1, 2, 3, 4, 5),
     ("18 month fixed", 18, r"\b18 Month Fixed Term Woodland Saver ~"), note=PROFIT)
bank("gatehouse", "https://gatehousebank.com/personal/savings/easy-access", ("Easy Access Account", "easy", r"Easy Access Account ~"), note=PROFIT)
bank("rci", "https://www.rcibank.co.uk/savings-accounts", *years(r"\b# Years? Fixed ~", 1, 2, 3, 4, 5), ("Freedom easy access", "easy", r"Easy access ~"),
     ("14 day notice", "notice", r"E-Volve Savings notice account ~", {"days": 14, "least": 100, "most": 1_000_000}), ("95 day notice", "notice", r"95 Day Notice Account ~", {"days": 95, "least": 1_000, "most": 1_000_000}))
bank("allica", "https://www.allica.bank/personal-savings", *[(f"{m} month fixed", m, rf"\b{m}-month fixed-rate ~") for m in (6, 12, 18, 24)],
     *[(f"{d} day notice", "notice", rf"\b{d}-day notice ~", {"days": d}) for d in (95, 180)])
bank("cambridge", "https://www.cambridgebs.co.uk/savings", *years(r"\b# Year Fixed Rate Bond ~", 1, 2, 5), ("18 month fixed", 18, r"\b18 Month Fixed Rate Bond ~"),
     ("Double Access Saver", "easy", r"Double Access Saver ~", {"note": LIMITED}))
bank("newcastle", "https://newcastle.co.uk/savings/all-savings-products", *years(r"\b# Year Fixed Rate Bond \(Issue \d+\) ~", 1, 2, 5), ("18 month fixed", 18, r"\b18 Month Fixed Rate Bond \(Issue \d+\) ~"),
     ("Double Access Saver", "easy", r"Double Access Saver \(Issue \d+\) With 2 or less withdrawals ~", {"note": LIMITED}))
bank("west-brom", "https://www.westbrom.co.uk/savings/fixed-rate-savings", *years(r"\b# Year Fixed Rate Bond £1 ~", 1, 2), least=1, most=1_000_000)
bank("nottingham", "https://www.thenottingham.com/savings/compare-savings-accounts", *years(r"\b# Year Fixed Rate Bond Fixed until [\d/]+ Interest rate gross/tax-free p\.a\./AER\* ~", 1, 2, 3, 5), least=1)
bank("vanquis", "https://www.vanquis.com/savings/fixed-rate-accounts/", *years(r"\b# Year Fixed Bond ~", 1, 2, 3, 4, 5), least=1_000)
bank("vanquis", "https://www.vanquis.com/savings/easy-access-accounts/", ("Triple Access Saver", "easy", r"Triple Access Saver \(issue \d+\) ~", {"note": LIMITED}), ("Easy Access Account", "easy", r"Easy Access Account \(issue \d+\) ~"), least=1_000)
bank("vanquis", "https://www.vanquis.com/savings/notice-accounts/", ("30 day notice", "notice", r"30 Day Notice Account \(issue \d+\) ~", {"days": 30}), least=1_000)
bank("gb-bank", "https://www.gbbank.co.uk/customer/savings-customer/fixed-rate-bonds/", ("6 month fixed", 6, r"(\d\.\d\d?)% AER \* 6 month fixed rate bond"), *years(r"(\d\.\d\d?)% AER \* # year fixed rate bond", 1, 2, 3, 5))
bank("gb-bank", "https://www.gbbank.co.uk/customer/savings-customer/notice-account/", *[(f"{d} day notice", "notice", rf"(\d\.\d\d?)% AER \* {d} day notice account", {"days": d}) for d in (120, 150)])
bank("gb-bank", "https://www.gbbank.co.uk/customer/savings-customer/easy-access-account/", ("Easy Access Account", "easy", r"(\d\.\d\d?)% AER \* Easy access account"))
bank("recognise", "https://recognisebank.co.uk/personal-savings-accounts/", *years(r"Our personal savings accounts .{0,260}?\b# Year Fixed ~", 1, 2), ("95 day notice", "notice", r"95 Day Notice - Issue \d+ ~", {"days": 95}))
bank("monument", "https://www.monument.co/savings/fixed-term-deposits", ("6 month fixed", 6, r"\b6 Months ~"), ("12 month fixed", 12, r"\b12 Months ~"), least=25_000)
bank("monument", "https://www.monument.co/savings/notice-accounts", *[(f"{d} day notice", "notice", rf"\b{d} Day ~", {"days": d}) for d in (35, 95)], least=25_000)
bank("hodge", "https://hodgebank.co.uk/savings/", ("Easy Access", "easy", r"More Easy Access ~"), *years(r"\b# Year Fixed Rate Bond ~", 1, 2, 3, 5))
bank("oxbury", "https://www.oxbury.com/savings-accounts/personal-savings/", *years(r"Personal # Year Bond Account \(Issue \d+\): ~", 2, 3, 5),
     *[(f"{d} day notice", "notice", rf"Personal {d} Day Notice Account \(Issue \d+\): ~", {"days": d}) for d in (35, 65, 90, 120)], ("Easy Access Account", "easy", r"Personal Easy Access Account \(Issue \d+\): ~"), least=1_000, most=500_000)
bank("saffron", "https://www.saffronbs.co.uk/savings/savings-accounts/all-savings-rates", ("1 year fixed", 12, r"One Year Fixed Rate Bond Minimum deposit £500\.00 Gross p\.a / AER\* ~"),
     ("2 year fixed", 24, r"Two Year Fixed Rate Bond Minimum deposit £500\.00 Gross p\.a / AER\* ~"), least=500)
bank("marcus", "https://www.marcus.co.uk/uk/en/savings", ("1 year fixed", 12, r"1 Year Fixed Rate Saver ~", {"most": 250_000}), ("Online Savings Account", "easy", r"Online Savings Account ~", BONUS))
bank("shawbrook", "https://www.shawbrook.co.uk/savings/", ("9 month fixed", 9, r"\b9 Month Fixed Rate Bond ~"), *years(r"\b# Year Fixed Rate Bond ~", 1, 2, 3, 5),
     *[(f"{d} day notice", "notice", rf"\b{d} Day Notice Account ~", {"days": d}) for d in (45, 120)], ("Bonus Easy Access", "easy", r"Bonus Easy Access Savings Account ~", {**BONUS, "who": NEW, "least": 1}), ("Easy Access Plus", "easy", r"Easy Access Plus ~", {"who": NEW, "least": 10_000}))
_A = r" Fixed Saver Monthly interest Access to funds only at end of term Min deposit £[\d.]+ AER †† Fixed ~"
bank("atom", "https://www.atombank.co.uk/savings/", ("6 month fixed", 6, r"\b6 Month" + _A), ("9 month fixed", 9, r"\b9 Month" + _A), *years(r"\b# Year" + _A, 1, 2, 3, 5),
     ("Instant Saver Reward", "easy", r"Reward rate ~", {"note": "The rate drops in any month you take money out.", "least": None}), least=50)
bank("zopa", "https://www.zopa.com/savings", ("Limited Access pot", "easy", r"existing savings customer, you['’]ll earn ~", {"note": "Three withdrawals a year. New customers may get a bonus, which is not counted here."}))
bank("oaknorth", "https://oaknorth.co.uk/personal-savings/fixed-term/", *[(f"{m} month fixed", m, rf"Fixed Term {m} months Term ~") for m in (6, 9, 12, 15, 18, 24)], least=1)
bank("oaknorth", "https://oaknorth.co.uk/personal-savings/", ("Easy Access Tracker", "easy", r"Easy Access Tracker Next business day access Term ~", {"note": "New customers may get a boost, which is not counted here."}))
bank("starling", "https://www.starlingbank.com/savings/", ("Easy Saver", "easy", r"Easy Saver Withdraw anytime\. ~", {"who": "Needs their current account"}))
bank("monzo", "https://monzo.com/savings", ("Instant Access pot", "easy", r"Instant Access Savings Pot ~"), ("2 year fixed", 24, r"Fixed Rate Savings Pot (\d\.\d\d?)% AER \(fixed\), 2 years"), who="Needs their current account")
bank("kent-reliance", "https://www.kentreliance.co.uk/savings", ("6 month fixed", 6, r"\b6 Month Fixed Rate Bond - Issue \d+ ~"), ("9 month fixed", 9, r"\b9 Month Fixed Rate Bond - Issue \d+ ~"),
     ("1 year fixed", 12, r"(?:\b1|One) year fixed rate bond - Issue \d+ ~"), ("2 year fixed", 24, r"(?:\b2|Two) year fixed rate bond - Issue \d+ ~"),
     ("35 day notice", "notice", r"35 Day Notice Account - Issue \d+ ~", {"days": 35}), ("Easy Access Savings", "easy", r"Name Easy Access Savings Account - Issue \d+ ~"))
bank("natwest", "https://www.natwest.com/savings/fixed-term-savings-account.html", *years(r"\b# year term - earn ~", 1, 2, 3), least=1, most=99_999)
bank("natwest", "https://www.natwest.com/savings/fixed-term-savings-account.html",
     *years(r"\b# year term - earn (\d\.\d\d?)% / \S+ AER / Gross p\.a\. \(fixed\) on balances between £100,000", 1, 2, 3, name="{} year fixed, £100,000 or more"), least=100_000, most=3_000_000)
bank("barclays", "https://www.barclays.co.uk/savings/", ("1 year fixed", 12, r"1-Year Fixed-Rate Bond [^%]{0,160}?(\d\.\d\d?)% for one year", {"least": 500}))
bank("hsbc", "https://www.hsbc.co.uk/savings/", ("1 year fixed", 12, r"1-year term: ~"), ("2 year fixed", 24, r"2-year term: ~"), who=OWN, least=2_000, most=1_000_000)
bank("santander", "https://www.santander.co.uk/personal/savings-and-investments/savings", ("Easy Access Saver", "easy", r"Easy Access Saver Savings account with instant, penalty-free access ~"))
bank("tsb", "https://www.tsb.co.uk/savings.html", ("2 or 3 year fixed", 24, r"Earn (\d\.\d\d?)% gross/AER fixed \(for a 2 or 3 year"))
bank("co-op-bank", "https://www.co-operativebank.co.uk/products/savings/", *years(r"\b# Year Fixed Term Deposit Sole and joint accounts available\. ~", 1, 2, 3), browser=True)

# NS&I. "pays" says how the return works: fixed and variable are interest that is always paid, prize is a lottery, profit is an Islamic bank's expected profit.
_N = "https://www.nsandi.com/products"
bank("nsandi", _N, ("Premium Bonds", "easy", r"Premium Bonds (\d\.\d\d?)% annual prize", {"pays": "prize", "least": 25, "most": 50_000}),
     ("Direct Saver", "easy", r"Direct Saver (\d\.\d\d?)% gross/AER", {"least": 1, "most": 2_000_000}), ("Income Bonds", "easy", r"Income Bonds \S+ gross/ ?(\d\.\d\d?)% AER, variable", {"least": 500, "most": 1_000_000, "note": "Pays interest every month."}))
bank("nsandi", _N, *years(r"Guaranteed Growth Bonds .{0,220}?(\d\.\d\d?)% gross/AER, #-year fixed", 1, 2, 3, 5, name="Guaranteed Growth Bond, {} year"), least=500, most=1_000_000)
bank("nsandi", _N, *years(r"Guaranteed Income Bonds .{0,260}?(\d\.\d\d?)% AER, #-year fixed", 1, 2, 3, 5, name="Guaranteed Income Bond, {} year"), least=500, most=1_000_000, note="Pays interest every month.")
bank("nsandi", _N, ("Green Savings Bond, 3 year", 36, r"Green Savings Bonds (\d\.\d\d?)% gross/AER 3-year", {"least": 100, "most": 100_000}))
# Treasury bills are sold at weekly auctions, and the official site does not allow automated reading, so this one is always entered by hand.
LIST.append({"key": "treasury:bill", "bank_id": "nsandi", "name": "UK Treasury bills", "maker": "UK government", "url": "https://www.dmo.gov.uk/responsibilities/money-markets/", "kind": "bill", "months": None, "pays": "bill",
             "note": None, "who": None, "promo": False, "least": None, "most": None, "find": None, "browser": False})
for _x in LIST:
    _low, _high = LIMITS.get(_x["bank_id"], {}).get(_x["kind"], (None, None))
    _x.update(least=_x["least"] or _low, most=_x["most"] or _high)


def words(page):
    t = re.sub(r"(?s)<!--.*?-->|<(script|style|noscript|svg).*?</\1>", " ", page)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    return re.sub(r"(\d) %", r"\1%", t)


def read(text, item):
    """The rate for one account in a page's words, or None."""
    m = re.search(item["find"], text, re.I)
    rate = float(m[1]) if m else None
    return rate if rate and LOW <= rate <= HIGH else None


def permitted(url):
    """What the site's robots.txt says. Being turned away from that file counts as a no."""
    p, rules = urllib.parse.urlsplit(url), urllib.robotparser.RobotFileParser()
    try:
        rules.parse(sources.fetch(f"{p.scheme}://{p.netloc}/robots.txt", 20, 2_000_000).decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as e:
        return e.code in (404, 410)
    return rules.can_fetch("CoupleHub", url)


def through_browser(url):
    """The page as Microsoft Edge shows it, for sites that only fill in their rates inside a browser. Edge runs unseen and as itself."""
    edge = next((p for p in EDGE if p.exists()), None) if sys.platform == "win32" else None
    if not edge:
        raise ValueError("this page needs Microsoft Edge")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        out = subprocess.run([str(edge), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={d}", "--virtual-time-budget=12000", "--dump-dom", url],
                             capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    return out.stdout.decode("utf-8", "replace")


def pages():
    """{address: its accounts}"""
    out = {}
    for x in LIST:
        if x["find"]:
            out.setdefault(x["url"], []).append(x)
    return out


def check(url, items, have, agreed=False):
    """Reads one page. agreed: the company has given you permission, so its general robots.txt rules do not apply. Gives {key: {rate, at}} for the accounts found, and the names of those that were not."""
    if not agreed and not permitted(url):
        raise ValueError("the site does not allow automated reading")
    text = words(sources.fetch(url, 30, 12_000_000).decode("utf-8", "replace"))      # a refusal stops here
    if items[0]["browser"] or agreed and not any(read(text, x) for x in items):
        text = words(through_browser(url))
    got, missed = {}, []
    for x in items:
        rate, old = read(text, x), have.get(x["key"])
        if rate is None or old and abs(rate - old["rate"]) > JUMP:
            missed.append(x["name"])
        else:
            got[x["key"]] = {"rate": rate, "at": date.today().isoformat()}
    return got, missed


def seed():
    return json.loads(SEED.read_text(encoding="utf-8")) if SEED.exists() else {}
