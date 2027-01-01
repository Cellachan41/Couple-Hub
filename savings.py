"""Savings rates, read from each bank's own website.

Every account below is found by its own name on the bank's page, so a stray percentage is never picked up. If the name has
gone, or the rate has jumped oddly, the last rate seen is kept and shown with its date. A site that refuses automated visits,
in its robots.txt or by turning the request away, is left alone. Only sites switched on in the app are read. Where you have ticked that a
company has agreed, its robots.txt is not consulted, but being turned away is still final. Cash ISAs are not included.
"""
import html
import io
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


def bank(bank_id, url, *accounts, note=None, who=None, least=None, most=None, browser=False, pdf=None):
    """accounts: (name, "easy" | "notice" | months fixed, pattern, {extras}). In a pattern ~ stands for the rate, after at most a few characters.
    pdf: for a bank that keeps its rates in a PDF, a pattern for the address of that file, which the page at url links to."""
    for name, kind, find, *more in accounts:
        extra = more[0] if more else {}
        LIST.append({"key": f"{bank_id}:{name}", "bank_id": bank_id, "name": name, "url": url, "browser": browser, "pdf": pdf, "note": note, "who": who, "promo": False, "least": least, "most": most,
                     "kind": "fixed" if isinstance(kind, int) else kind, "months": kind if isinstance(kind, int) else None, "pays": "profit" if note == PROFIT else "fixed" if isinstance(kind, int) else "variable",
                     **extra, "find": find.replace("~", r".{0,6}?(?<![\d.])(\d(?:\.\d\d?)?)%")})


# The smallest and largest balance each bank's page gives for a type of account, where it is not set with the account itself.
LIMITS = {
    "nationwide": {"fixed": (1, 5_000_000), "easy": (None, 5_000_000)}, "cambridge": {"fixed": (1_000, 2_000_000), "easy": (100, 2_000_000)}, "recognise": {"fixed": (1_000, 250_000), "notice": (1_000, 250_000)},
    "gatehouse": {"fixed": (1_000, 1_000_000), "easy": (1, 250_000)}, "tandem": {"fixed": (None, 2_500_000), "easy": (None, 250_000)}, "marcus": {"easy": (1, 250_000)}, "close-brothers": {"fixed": (10_000, 2_000_000), "easy": (None, 2_000_000)},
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
# tied: sold as easy access, but the rate shown is only paid if the money stays in for more than six months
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
     ("Chase Saver", "easy", r"It['’]ll give you ~", {"who": "Needs their current account", "note": "New customers can get a higher rate, listed separately."}))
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
bank("zopa", "https://www.zopa.com/savings", ("Limited Access pot", "easy", r"existing savings customer, you['’]ll earn ~", {"note": "Three withdrawals a year. New customers can get a higher rate, listed separately."}))
bank("oaknorth", "https://oaknorth.co.uk/personal-savings/fixed-term/", *[(f"{m} month fixed", m, rf"Fixed Term {m} months Term ~") for m in (6, 9, 12, 15, 18, 24)], least=1)
bank("oaknorth", "https://oaknorth.co.uk/personal-savings/", ("Easy Access Tracker", "easy", r"Easy Access Tracker Next business day access Term ~", {"note": "New customers can get a higher rate, listed separately."}))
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
bank("co-op-bank", "https://www.co-operativebank.co.uk/products/savings/", *years(r"\b# Year Fixed Term Deposit Sole and joint accounts available\. ~", 1, 2, 3), browser=True)

# Added 1 January 2027 to fill gaps
ACCOUNT, AREA = "Needs their current account", "New customers must live locally"
TWO, MONTHLY, TIERS = "Two withdrawals a year.", "The rate drops in any month you take money out.", "Larger balances earn a higher rate."
_TERM = r"\b# Year Fixed Rate Bond ~"


def until(day, months, words):
    """A bond sold by its end date. When the bank replaces it, the app says it was not found instead of guessing."""
    d = date.fromisoformat(day)
    return f"Fixed until {d.day} {d:%b %Y}", months, words.replace("#", f"{d.day}(?:st|nd|rd|th)? {d:%B %Y}").replace("@", f"{d:%d\\.%m\\.%Y}")


bank("tsb", "https://www.tsb.co.uk/savings/fixed-bonds.html", *years(r"\b# year fixed rate ~", 1, 2, 3), least=1, most=1_000_000)
bank("tsb", "https://www.tsb.co.uk/savings/instant-access.html", ("Save Well Limited Access Account", "easy", r"Save Well Limited Access Account Earn [\d.]+%/(\d\.\d\d?)%", {"note": MONTHLY}), least=1)
bank("barclays", "https://www.barclays.co.uk/savings/", ("Everyday Saver", "easy", r"Everyday Saver AER/gross [^%]{0,120}?(\d\.\d\d?)%", {"most": 10_000_000}),
     ("Rainy Day Saver, up to £5,000", "easy", r"Rainy Day Saver AER/gross [^%]{0,140}?(\d\.\d\d?)%", {"most": 5_000, "who": "Needs Blue Rewards or Premier", "note": "Money above £5,000 earns much less."}), least=1)
bank("hsbc", "https://www.hsbc.co.uk/savings/easy-access-accounts/", ("Online Bonus Saver", "easy", r"Bonus rate up to £50,000: ~", {"most": 50_000, "note": MONTHLY, "who": OWN}),
     ("Flexible Saver", "easy", r"access your account the way you want\. Interest rate: ~"), least=1)
bank("co-op-bank", "https://www.co-operativebank.co.uk/products/savings/", ("Select Access Saver", "easy", r"Select Access Saver \d+ Sole and joint accounts available\. ~", {"note": LIMITED}),
     ("Online Saver", "easy", r"Online Saver Sole accounts only\. Current account holders only ~", {"who": ACCOUNT}), ("Smart Saver", "easy", r"Smart Saver Sole and joint accounts available\. ~"), least=1, most=1_000_000, browser=True)
bank("rbs", "https://www.rbs.co.uk/savings/fixed-term-savings-account.html", *years(r"\b# year term - earn ~", 1, 2, 3), least=1, most=99_999)
bank("rbs", "https://www.rbs.co.uk/savings/fixed-term-savings-account.html",
     *years(r"\b# year term - earn (\d\.\d\d?)% / \S+ AER/Gross p\.a\. \(fixed\) on balances between £100,000", 1, 2, 3, name="{} year fixed, £100,000 or more"), least=100_000, most=3_000_000)
for _b, _u in (("natwest", "https://www.natwest.com/savings/flexible-saver.html"), ("rbs", "https://www.rbs.co.uk/savings/flexible-saver.html")):
    bank(_b, _u, ("Flexible Saver", "easy", r"£1 - £24,999 ~", {"least": 1, "most": 24_999}), ("Flexible Saver, £25,000 or more", "easy", r"£25,000 - £99,999 ~", {"least": 25_000, "most": 99_999}),
         ("Flexible Saver, £100,000 or more", "easy", r"£100,000 - £249,999 ~", {"least": 100_000, "most": 249_999}), ("Flexible Saver, £250,000 or more", "easy", r"£250,000\+ ~", {"least": 250_000}), who=ACCOUNT)
bank("santander", "https://www.santander.co.uk/personal/savings-and-investments/savings/fixed-term-saver", *years(r"\b# Year Fixed Term Saver ~", 1, 2, 3), least=500, most=2_000_000)
bank("santander", "https://www.santander.co.uk/personal/savings-and-investments/savings", ("Limited Access Saver", "easy", r"make 2 or fewer withdrawals ~", {"note": LIMITED}))
bank("starling", "https://www.starlingbank.com/savings/fixed-rate-savings/", ("1 year fixed", 12, r"A fixed interest rate of ~"), who=ACCOUNT, least=2_000, most=1_000_000)
bank("zopa", "https://www.zopa.com/savings/fixed-term-savings", ("6 month fixed", 6, r"\b6 months ~"), *years(r"\b# years? ~", 1, 2, 3, 4, 5), least=1, most=250_000)
bank("zopa", "https://www.zopa.com/savings/interest-rates", ("Access pot", "easy", r"(?<!Limited )Access pots savings AER\* Gross\*\* Access money ~"),
     *[(f"{d} day notice", "notice", rf"(\d\.\d\d?)% \d\.\d\d?% {d} days ?' ?notice", {"days": d}) for d in (7, 31, 95)], least=1, most=250_000)
bank("monument", "https://www.monument.co/savings/easy-access-savings", ("Easy Access Savings", "easy", r"Our Easy Access rate ~"), least=25_000)
bank("nottingham", "https://www.thenottingham.com/savings/compare-savings-accounts", ("Triple Access Saver", "easy", r"Triple Access Saver Interest rate gross/tax-free p\.a\./AER\* Conditional bonus rate: ~", {"least": 500, "note": "The full rate is paid only if you make no more than three withdrawals in the year to 31 January."}),
     ("Online Easy Access", "easy", r"Online Easy Access Interest rate gross/tax-free p\.a\./AER\* ~", {"least": 10}))
bank("principality", "https://www.principality.co.uk/home/savings/savings-accounts", ("Online Bonus 5 Access", "easy", r"Online Bonus 5 Access Easy access ~", BONUS), ("Online Easy Access", "easy", r"Online Easy Access Easy access ~"), least=1)
_G = r" Minimum deposit £[\d.]+ Gross p\.a / AER\* ~"
bank("saffron", "https://www.saffronbs.co.uk/savings/savings-accounts/all-savings-rates", ("Enviro Saver", "easy", r"Enviro Saver Account \(Issue \d+\)" + _G, {"least": 10, "most": 500_000}),
     ("Online Saver", "easy", r"View savings account Online Saver \(Issue \d+\)" + _G, {"least": 1, "most": 2_000_000, "note": TIERS}))
bank("triodos", "https://www.triodos.co.uk/savings/everyday-savings", ("Online Saver Plus", "easy", r"Triodos Online Saver Plus ~", {"note": LIMITED}), ("Online Saver", "easy", r"Triodos Online Saver [\d.]+% gross / ~"), least=1)
bank("ford-money", "https://www.fordmoney.co.uk/", ("1 year fixed", 12, r"Fixed Saver 1 Year ~"), ("Flexible Saver", "easy", r"Flexible Saver ~", {"least": 1}))
bank("yorkshire", "https://www.ybs.co.uk/savings/fixed-rate-bonds", *[until(d, m, r"Fixed Rate eBond until # Interest Rate ~") for d, m in (("2028-01-31", 12), ("2029-01-31", 24), ("2030-01-31", 36))], browser=True)
bank("yorkshire", "https://www.ybs.co.uk/savings/easy-access-savings-accounts", ("Easy Access Saver", "easy", r"Easy Access Saver Issue \d+ Interest Rate ~"), browser=True)
_V = r".{0,260}?variable or fixed\. ~"
bank("coventry", "https://www.coventrybuildingsociety.co.uk/member/savings/all-savings.html", *[until(d, m, r"Fixed Rate Saver \(\d+\) @" + _V) for d, m in (("2027-12-31", 12), ("2028-12-31", 24), ("2029-12-31", 36))],
     ("5 Access Saver", "easy", r"5 Access Saver \(\d+\)" + _V, {"note": "Five free withdrawals a year, then a charge."}), ("Easy Access Saver", "easy", r"Easy Access Saver \(\d+\)" + _V), least=1, most=1_000_000)
bank("bank-of-scotland", "https://www.bankofscotland.co.uk/savings/accounts/fixed-rate-bond.html", *years(r"Earn (\d\.\d\d?)% AER for # year", 1, 2), least=500, most=9_000_000)
bank("bank-of-scotland", "https://www.bankofscotland.co.uk/savings/accounts/access-saver.html", ("Access Saver", "easy", r"(\d\.\d\d?)% AER/gross on balances from £1 ", {"least": 1, "most": 99_999}),
     ("Access Saver, £100,000 or more", "easy", r"(\d\.\d\d?)% AER/gross on balances of £100,000", {"least": 100_000}))
bank("cumberland", "https://www.cumberland.co.uk/savings/compare-all", *years(r"\b# Year Fixed Interest Fixed Term Fixed ~", 1, 2, 5), ("Instant Access", "easy", r"Cumberland Instant Access Instant Access ~", {"least": 1}), least=1_000, who=AREA)
bank("bath", "https://www.bathbuildingsociety.co.uk/personal-savings/accounts/compare-all-accounts/", *years(r"\b# Year Fixed Rate Bond \(Issue \d+\) £500 - £250,000 ~", 1, 2, 5),
     ("60 day notice", "notice", r"60 Day Notice Savings Account £500 - £150,000 £150,000\.01\+ ~", {"days": 60, "most": 150_000}),
     ("Limited Access Account", "easy", r"Limited Access Account £500-£120,000 ~", {"most": 120_000, "note": TWO}), ("Instant Access", "easy", r"Instant Access £1-£100,000 £100,000\.01\+ ~", {"least": 1, "most": 100_000}), least=500, most=250_000)
bank("darlington", "https://www.darlington.co.uk/savings-accounts/all-savings-accounts/", *years(_TERM, 1, 2), ("90 day notice", "notice", r"90 Day Notice Account ~", {"days": 90, "most": 500_000}),
     ("Double Access Saver", "easy", r"Double Access Saver ~", {"note": TWO}), ("Easy Access Saver", "easy", r"Easy Access Saver ~", {"least": 1, "note": TIERS}))
bank("ecology", "https://www.ecology.co.uk/savings", ("Triple Access Saver", "easy", r"Triple Access Saver - Monthly Interest ~", {"least": 1_000, "note": "Three withdrawals a year."}), ("Easy Access Account", "easy", r"Easy Access Account ~", {"least": 25}),
     ("180 day notice", "notice", r"180-Day Notice Account ~", {"days": 180, "least": 1_000}), ("35 day notice", "notice", r"35-Day Notice Account ~", {"days": 35, "least": 500}), most=500_000)
_F = r" Available Online Branch Post Interest Rate ~"
bank("furness", "https://www.furnessbs.co.uk/savings/bonds", *years(r"\b# Year Bond" + _F, 1, 2, 5), least=1_000, most=250_000)
bank("furness", "https://www.furnessbs.co.uk/savings/everyday-savings", ("Double Access Saver", "easy", r"Double Access Saver \(Issue \d+\)" + _F, {"note": TWO}), ("Everyday Saver", "easy", r"Everyday Saver \(Issue \d+\)" + _F), least=1, most=250_000)
_H = r" View account Rate .{0,230}?(\d\.\d\d?)% Gross"
bank("hinckley-rugby", "https://www.hrbs.co.uk/savings", *[until(d, m, r"Bond until #" + _H) for d, m in (("2028-02-15", 12), ("2029-04-12", 24))], ("5 year fixed", 60, r"\b5 Year Fixed Rate Bond \S Issue \d+" + _H),
     *[(f"{d} day notice", "notice", rf"\b{d} Day Notice (?:Savings )?Account" + _H, {"days": d}) for d in (60, 100, 160)], ("Easy Access", "easy", r"Easy Access Savings Account" + _H, {"least": 1}), least=1_000)
bank("leek", "https://www.leekbs.co.uk/savings/fixed-rate-bond/", *years(r"\b# Year Fixed Rate Bond Interest rate info ~", 1, 2, 5), least=1_000)
bank("leek", "https://www.leekbs.co.uk/savings/easy-access/", ("Easy Access Saver", "easy", r"Easy Access Saver Interest rate info ~"), least=1)
bank("progressive", "https://theprogressive.com/savings", *years(r"Personal Online # Year Fixed Rate Bond \(Issue \d+\) ~", 1, 2), ("3 year fixed", 36, r"Personal 3 Year Fixed Rate Bond \(Issue \d+\) ~"),
     ("Double Access Saver", "easy", r"1 Year Double Access Saver Account \(Issue \d+\) ~", {"note": "Two withdrawals during the year."}), ("Instant Access Saver, online", "easy", r"Personal Online Instant Access Saver Account \(Issue \d+\) ~"), least=1)
bank("scottish", "https://www.scottishbs.co.uk/savings", *[until(d, m, r"E-Savings Bond \d+ Online only Interest Rate (\d\.\d\d?)% Gross/AER Fixed Key Information [\d.]+% Gross/AER fixed until #") for d, m in (("2028-01-27", 12), ("2029-01-24", 24))], least=500, most=1_000_000)
bank("scottish", "https://www.scottishbs.co.uk/savings", ("E-Saver Plus", "easy", r"E-Saver Plus Online only Interest Rate ~", {"note": "Meant for four withdrawals a year or fewer."}), ("Online Saver", "easy", r"Online Saver Online only Interest Rate ~"), least=100, most=1_000_000)
bank("stafford", "https://www.srbs.co.uk/savings", ("Triple Access Pullman", "easy", r"Triple Access Pullman .{0,220}?£100 - £450,000 ~", {"least": 100, "note": "Three withdrawals a year."}),
     *[(f"{d} day notice", "notice", rf"\bNotice {d} (?!–).{{0,260}}?31st of October\. £5,000 - £450,000 ~", {"days": d, "least": 5_000}) for d in (35, 60, 90, 120)], most=450_000)
bank("suffolk", "https://www.suffolkbuildingsociety.co.uk/savings/fixed-rate-bonds-savings/", ("1 year fixed", 12, r"lock away your pot for a year\. Rate ~"), *years(r"Lock away your savings for # years with a fixed rate of interest\. Rate ~", 2, 3), least=1_000, most=250_000)
bank("suffolk", "https://www.suffolkbuildingsociety.co.uk/savings/easy-access-savings/", ("Everyday Saver", "easy", r"Everyday Saver .{0,100}? Rate ~"), least=10, most=500_000)
bank("bank-of-ireland-uk", "https://www.bankofirelanduk.com/savings/", ("6 month fixed", 6, r"\b6 month term [\d.]+% Gross ~"), ("1 year fixed", 12, r"\b12 month term [\d.]+% Gross ~"), ("2 year fixed", 24, r"\b2 year term [\d.]+% Gross ~"),
     ("Classic Saver", "easy", r"Classic Saver ~", {"least": 1}), least=2_000)
bank("danske", "https://danskebank.co.uk/personal/products/savings/danske-instant-access", ("Danske Instant Access", "easy", r"All credit balances ~"), who="New customers must live in Northern Ireland")
bank("vernon", "https://www.thevernon.co.uk/savings/all-savings-accounts/", *[until(d, m, r"Now Fixed-Rate Bond to # ~") for d, m in (("2027-12-31", 12), ("2028-12-31", 24))], ("Triple Access", "easy", r"Triple Access ~", {"least": 500, "most": 50_000, "note": "Three withdrawals a year."}),
     ("Easy Access", "easy", r"Easy Access ~", {"least": 100}), ("95 day notice", "notice", r"95-Day Notice ~", {"days": 95, "least": 1_000, "most": 50_000}), ("35 day notice", "notice", r"Now 35-Day Notice ~", {"days": 35, "least": 500}), least=5_000, most=250_000)
bank("penrith", "https://www.penrithbs.co.uk/savings", *[(f"{d} day notice", "notice", rf"\b{d} Day Notice Account(?: Issue \d+)? ~", {"days": d}) for d in (30, 60, 90)], ("Easy Access E-Saver", "easy", r"Easy Access E-Saver \(Issue \d+\) ~"))
_P = r" Interest Rate Information.{0,420}?Interest Rate ~"
bank("harpenden", "https://www.harpendenbs.co.uk/savings", until("2029-01-31", 24, r"\b2 Year Fixed Rate Bond \(Issue \d+\) \S @" + _P) + ({"least": 1_000, "most": 1_000_000},), ("90 day notice", "notice", r"90 Days' Notice \(Issue \d+\)" + _P, {"days": 90, "least": 1_000}),
     ("Online Single Access", "easy", r"Online Single Access Account \(Issue \d+\)" + _P, {"tied": True, "note": "Earns the lower rate during the year. The full rate is applied on 31 December, if you made no more than one withdrawal."}), ("Online Instant Access", "easy", r"Online Instant Access \(Issue \d+\)" + _P), least=100)
_Y = r" Maximum Balance .{0,260}?Interest Rate Open Tool Tip ~"
bank("hanley", "https://www.thehanley.co.uk/savings/fixed-term-savings", *years(r"\b# Year Fixed Rate Bond \(\w+\)" + _Y, 1, 2, 3, 5), least=1_000, most=300_000)
bank("hanley", "https://www.thehanley.co.uk/savings/easy-access", ("Dual Access Saver, online", "easy", r"Dual Access Saver Online \(\w+\)" + _Y, {"note": "Limits how often you can take money out."}), least=100, most=300_000)
bank("west-brom", "https://www.westbrom.co.uk/savings/easy-access", ("West Brom Saver", "easy", r"West Brom Saver £1 ~"), least=1, most=2_000_000)
bank("newbury", "https://www.newbury.co.uk/savings/products/", *[until(d, m, r"Fixed Rate Bond \(#\)' £5,000\+ ~") + ({"least": 5_000},) for d, m in (("2028-07-26", 19), ("2029-10-24", 34))],
     *[(f"{d} day notice", "notice", rf"about 'Access {d}' £[\d,]+\+ ~", {"days": d, "least": n}) for d, n in ((90, 1_000), (180, 10_000))])
bank("teachers", "https://www.teachersbs.co.uk/savings/savings-for-everyone", ("Easy Access Savings for Everyone", "easy", r"(\d\.\d\d?)% Gross p\.a\./AER Variable Easy Access Savings for Everyone"), least=100, most=100_000)

RANGE = "The bank gives a range of rates. This is the lowest in it."
bank("aib-ni", "https://aibni.co.uk/our-products/savings-and-deposits/interest-rates", ("6 month fixed", 6, r"\b6 month term rate [\d.]+% ~"), ("1 year fixed", 12, r"\b12 month term rate [\d.]+% ~"), ("2 year fixed", 24, r"\b24 month term rate [\d.]+% ~"), least=5_000, most=1_000_000)
bank("beverley", "https://beverleybs.co.uk/savings/1-year-fixed-rate-bond-issue-1/", ("1 year fixed", 12, r"One Year Fixed Rate Bond Issue \d+ ~"))
bank("beverley", "https://beverleybs.co.uk/savings/fixed-rate-bond-issue-16/", ("2 year fixed", 24, r"Summary Box Fixed Rate Bond Issue \d+ ~"), least=5_000)
bank("beverley", "https://beverleybs.co.uk/savings/instant-access/", ("Instant Access", "easy", r"Instant Access Account ~"), least=1)
bank("beverley", "https://beverleybs.co.uk/savings/30-day-notice-account/", ("30 day notice", "notice", r"Summary Box 30 Day Notice Account ~", {"days": 30}), least=1_000)
bank("buckinghamshire", "https://www.bucksbs.co.uk/savings/easy-access/", ("Online Single Access Saver", "easy", r"Account Name Online Single Access Saver Interest Rate ~", {"tied": True, "least": 10_000, "most": 500_000, "note": "The full rate needs £10,000 kept in for the calendar year and no more than one withdrawal, including closing the account."}),
     *[(n, "easy", rf"Account Name {n} Interest Rate ~") for n in ("Bucks Easy Access Tracker", "Single Access Saver", "Triple Access Saver")])
bank("buckinghamshire", "https://www.bucksbs.co.uk/savings/bonds/", until("2029-11-30", 35, r"Bucks Fixed Rate Bond Issue \d+ to 30/11/2029 Interest Rate ~"))
bank("buckinghamshire", "https://www.bucksbs.co.uk/savings/notice-accounts/", ("195 day notice", "notice", r"Gold 195 Day Notice Interest Rate ~", {"days": 195}), *[(f"{d} day notice", "notice", rf"Chiltern Notice {d} Interest Rate ~", {"days": d}) for d in (30, 90)])
bank("coutts", "https://www.coutts.com/private-banking/savings/fixed-term-deposit.html", *[(n, m, rf"\b{m} months ~") for n, m in (("3 month fixed", 3), ("6 month fixed", 6), ("9 month fixed", 9), ("1 year fixed", 12))], who=ACCOUNT, least=25_000, most=2_999_999)
bank("coutts", "https://www.coutts.com/private-banking/savings/private-notice-account.html", *[(f"{d} day notice", "notice", rf"{d} Day Notice AER p\.a\. \(variable\) Gross rate p\.a\. \(variable\) £1 – £2,999,999 ~", {"days": d}) for d in (35, 60, 95)], who=ACCOUNT, least=1, most=2_999_999)
_W = {1: "One", 2: "Two", 3: "Three", 5: "Five"}
bank("dudley", "https://www.dudleybuildingsociety.co.uk/savings/personal-savings/bonds/", *[(f"{n} year fixed", n * 12, rf"Account Name {w} Year Fixed Rate Bond Online Issue \d+ - \d+ Interest Rate ~") for n, w in _W.items()],
     ("18 month fixed", 18, r"Account Name 18 Month Fixed Rate Bond Online Issue \d+ - \d+ Interest Rate ~"), least=1_000, most=1_000_000)
bank("dudley", "https://www.dudleybuildingsociety.co.uk/savings/personal-savings/instant-access/", ("The Access Saver", "easy", r"The Access Saver - \d+ Interest Rate ~", {"note": "Lasts one year. You can take money out, but not close the account early.", "most": 1_000_000}), ("Easy Access Saver, online", "easy", r"Easy Access Saver Online Issue \d+ - \d+ Interest Rate ~"),
     ("Branch Instant Access Saver", "easy", r"Branch Instant Access Saver - \d+ Interest Rate ~"), least=1_000, most=500_000)
for _u, _a in (("fixed-rate-bond-online-until-31-01-29", until("2029-01-31", 24, r"online\. Rate ~") + ({"least": 1, "most": 250_000},)), ("instant-access-savings-account-3", ("Instant Access", "easy", r"by post\. Rate ~", {"least": 10, "most": 180_000})),
               ("180-day-notice-online-issue-2-2-3-2", ("180 day notice", "notice", r"online\. Rate ~", {"days": 180, "least": 5_000, "most": 250_000})), ("90-day-notice-online-issue-2-4-2", ("90 day notice", "notice", r"online\. Rate ~", {"days": 90, "least": 5_000, "most": 250_000}))):
    bank("earl-shilton", f"https://www.esbs.co.uk/{_u}/", _a)
bank("kroo", "https://www.kroo.com/", ("Current account", "easy", r"Open a free current account ~", {**BONUS, "who": NEW}), most=500_000)
_L = r" Rate .{0,140}?variable or fixed\. ~"
bank("loughborough", "https://www.theloughborough.co.uk/savings/all-savings/", ("Access x1", "easy", r"Easy access Access x1" + _L, {"note": "One withdrawal a year."}), ("Access x3", "easy", r"Easy access Access x3" + _L, {"note": "Three withdrawals a year."}), ("Instant Access", "easy", r"Easy access Instant Access" + _L, {"least": 10}), least=1_000)
_M = r" Interest Rate \(AER 1 /Gross 2 \) ~"
bank("mansfield", "https://www.mansfieldbs.co.uk/view-all-savings/", *[until(d, m, r"Product Fixed Rate Bond until # \(\w+ issue\) Account Levels £500 \+" + _M) for d, m in (("2027-12-15", 12), ("2028-12-13", 24))],
     ("Triple Access Bonus Saver", "easy", r"Triple Access Bonus Saver \(\w+ issue\) Account Levels £1" + _M, {**BONUS, "least": 1}), least=500)
_R = r" £[\d,]+ (\d\.\d\d?)% gross p\.a\./AER"
bank("marsden", "https://www.themarsden.co.uk/savings/all-savings-rates", *[until(d, m, r"Fixed Rate Bond \(Issue \d+\) No withdrawals, early closure or further deposits prior to maturity" + _R + r" fixed Rate shown from £5,000\. Maturity on #") for d, m in (("2027-12-31", 12), ("2028-12-31", 24), ("2031-11-30", 59))],
     ("120 day notice", "notice", r"Branch Saver 120 \(Issue \d+\) 120 days' notice" + _R, {"days": 120, "least": 1_000}), ("Branch Saver", "easy", r"Branch Saver \(Issue \d+\) Easy access" + _R, {"least": 10_000}), least=5_000)
_X = r" Effective from: \d+ \w+ \d{4} Balance Interest Paid Gross Interest % AER ?% £[\d,]+\+ (?:Annually|Monthly) [\d.]+ (\d\.\d\d)"
bank("melton", "https://www.themelton.co.uk/savings_information/current-interest-rates/", *[until(d, m, r"Fixed Rate Issue \d+ to # – \w+ interest – add interest to account – \w+" + _X) for d, m in (("2028-04-19", 15), ("2029-02-21", 25), ("2030-02-20", 37))],
     *[(n, "easy", n + _X, {"least": 1, **x}) for n, x in (("Single Access Saver", {"note": "One withdrawal a year."}), ("Double Access Saver", {"note": TWO}), ("Instant Access Share", {}))],
     ("180 day notice", "notice", r"180 Day Notice Account" + _X, {"days": 180, "least": 500}), ("90 day notice", "notice", r"90 Day Notice Issue \d+ \(Annual Interest\)" + _X, {"days": 90, "least": 100}), least=1_000)
bank("family", "https://familybuildingsociety.co.uk/savings/compare-savings-accounts", *years(r"\b# Year Fixed Rate Bond \(\d+\) Compare ~", 1, 2, 3, 5), least=1_000, note=RANGE)
bank("family", "https://familybuildingsociety.co.uk/savings/compare-savings-accounts", ("Online Saver", "easy", r"details Online Saver \(\d+\) Compare ~", {"least": 100}), ("Market Tracker Saver", "easy", r"Market Tracker Saver \(\d+\) Compare ~", {"least": 1}),
     ("35 day notice", "notice", r"35 Day Notice Saver \(\d+\) Compare ~", {"days": 35, "least": 1_000, "note": TIERS}))
bank("reliance", "https://www.reliancebankltd.com/personal-banking/personal-fixed-term-deposit-accounts", ("3 month fixed", 3, r"Fixed Term 3 Months Interest Rate ~"), ("6 month fixed", 6, r"Fixed Term 6 Months Interest Rate ~"), ("1 year fixed", 12, r"Fixed Term 1 Year Interest Rate ~"),
     ("2 year fixed", 24, r"Fixed Term 2 Years Interest Rate ~"), least=1_000, most=500_000)
bank("reliance", "https://www.reliancebankltd.com/personal-banking/instant-access-personal-savings-account", ("Instant Access", "easy", r"Applicable Interest Rate\? ~"))
bank("reliance", "https://www.reliancebankltd.com/personal-banking/90-day-notice-personal-savings-account", ("90 day notice", "notice", r"Applicable interest rate\? ~", {"days": 90}), least=1, most=500_000)
bank("reliance", "https://www.reliancebankltd.com/personal-banking/35-day-personal-notice-account", ("35 day notice", "notice", r"Applicable interest rate\? ~", {"days": 35}), least=1, most=500_000)
bank("swansea", "https://www.swansea-bs.co.uk/savings/range-savings-products", ("Online Instant Access Saver", "easy", r"Online Instant Access Saver £1 £1 ~"), ("90 day notice, online", "notice", r"Online 90 Day Notice £1 £1 GROSS = [\d.]+% AER = ~", {"days": 90}),
     ("Instant Access Saver, branch", "easy", r"(?<!Online )Instant Access Saver £1 £1 ~"), ("90 day notice, branch", "notice", r"(?<!Online )90 Day Notice £1 £1 GROSS = [\d.]+% AER = ~", {"days": 90}), least=1, who="New customers must live in Wales")
_Q = r".{0,420}?compounded once each year\. ~"
bank("tipton", "https://www.thetipton.co.uk/savings/current-savings-rates/fixed-rate-savings/", *[until(d, m, r"Fixed Rate Bond until @ No withdrawals" + _Q) for d, m in (("2028-01-31", 12), ("2029-01-31", 24), ("2030-01-31", 36), ("2032-01-31", 60))], least=1_000)
bank("tipton", "https://www.thetipton.co.uk/savings/current-savings-rates/easy-access-savings/", ("Double Access Saver", "easy", r"Double Access Saver \(issue \d+\)" + _Q, {"least": 1_000, "note": TWO}), ("Easy Access", "easy", r"Easy Access \(issue \d+\)" + _Q, {"least": 100, "note": TIERS}))
bank("weatherbys", "https://www.weatherbys.bank/private-banking/deposit-accounts/", ("6 month fixed", 6, r"\b6 Month Fixed Term Deposit Account More information Product overview ~"), *years(r"\b# Year Fixed Term Deposit Account More information Product overview ~", 1, 2, 3, 5), least=50_000, most=2_000_000)

_T = r" - Matures .{0,45}?£5,000\+ ~"
bank("cater-allen", "https://www.caterallen.co.uk/accounts/personal-banking/fixed-term-deposit-account", *[(n, m, rf"\b{m} months" + _T) for n, m in (("3 month fixed", 3), ("6 month fixed", 6), ("9 month fixed", 9), ("1 year fixed", 12), ("2 year fixed", 24))], least=5_000)
bank("cater-allen", "https://www.caterallen.co.uk/accounts/personal-banking/personal-notice-35-account", ("35 day notice", "notice", r"AER % p\.a\. £0\+ [\d.]+% ~", {"days": 35}))
_C = r" Fixed Rate Account \| Personal Savings ~"
bank("charity-bank", "https://www.charitybank.org/savings/personal-fixed-rate-accounts/", ("9 month fixed", 9, r"Ethical 9-Month" + _C), *[(f"{n} year fixed", n * 12, rf"Ethical {n}-Year" + _C) for n in (1, 2, 3, 5)], least=5_000)
bank("charity-bank", "https://www.charitybank.org/savings/personal-notice-accounts/", *[(f"{d} day notice", "notice", rf"Ethical {d}-Day Notice Account \| Personal Savings [\d.]+% / ~", {"days": d, "note": TIERS}) for d in (33, 93)], least=250)
bank("charity-bank", "https://www.charitybank.org/savings/ethical-easy-access-account-personal-savings-2/", ("Easy Access", "easy", r"Managed Rate Easy Access £5,000 - £500,000 [\d.]+% / ~"), least=5_000, most=500_000)
bank("market-harborough", "https://mhbs.co.uk/savings/fixed-term-bond-accounts/", until("2029-04-03", 27, r"Fixed Term Bond \d+ \(@\) ~"), least=5_000, most=500_000)
bank("market-harborough", "https://mhbs.co.uk/notice-account/", ("90 day notice", "notice", r"90 Day Notice Account \(annual\) ~", {"days": 90}), ("60 day notice", "notice", r"60 Day Notice Account ~", {"days": 60}), ("75 day notice", "notice", r"75 Day Notice Account – Issue \d+ ~", {"days": 75}), ("30 day notice", "notice", r"30 Day Notice Account ~", {"days": 30, "least": 1, "most": 5_000}),
     *[(f"{d} day notice", "notice", rf"{d} Day Notice Account [\d.]+/(\d\.\d\d?)%", {"days": d, "least": 5_000}) for d in (130, 145, 160)], least=1_000, most=500_000)

# Rates kept in a PDF
bank("hampden", "https://www.hampdenbank.com/deposits", *[(n, m, rf"\b{m} Months (\d\.\d\d) ") for n, m in (("3 month fixed", 3), ("6 month fixed", 6), ("9 month fixed", 9), ("1 year fixed", 12))], ("95 day notice", "notice", r"95-Day Notice [\d. ]+AER (\d\.\d\d) ", {"days": 95}),
     ("Call Account", "easy", r"Call Account [\d. ]+AER (\d\.\d\d) ", {"least": None, "note": "Indicative rate, so confirm it with the bank. Larger balances earn more."}), pdf=r"GBP[-_ ]Term[-_ ]Deposit[-_ ]Rates[^/]*\.pdf", least=50_000, most=249_999, note="Indicative rate, so confirm it with the bank.")

# NS&I. "pays" says how the return works: fixed and variable are interest that is always paid, prize is a lottery, profit is an Islamic bank's expected profit.
_N = "https://www.nsandi.com/products"
bank("nsandi", _N, ("Premium Bonds", "easy", r"Premium Bonds (\d\.\d\d?)% annual prize", {"pays": "prize", "least": 25, "most": 50_000}),
     ("Direct Saver", "easy", r"Direct Saver (\d\.\d\d?)% gross/AER", {"least": 1, "most": 2_000_000}), ("Income Bonds", "easy", r"Income Bonds \S+ gross/ ?(\d\.\d\d?)% AER, variable", {"least": 500, "most": 1_000_000, "note": "Pays interest every month."}))
bank("nsandi", _N, *years(r"Guaranteed Growth Bonds .{0,220}?(\d\.\d\d?)% gross/AER, #-year fixed", 1, 2, 3, 5, name="Guaranteed Growth Bond, {} year"), least=500, most=1_000_000)
bank("nsandi", _N, *years(r"Guaranteed Income Bonds .{0,260}?(\d\.\d\d?)% AER, #-year fixed", 1, 2, 3, 5, name="Guaranteed Income Bond, {} year"), least=500, most=1_000_000, note="Pays interest every month.")
bank("nsandi", _N, ("Green Savings Bond, 3 year", 36, r"Green Savings Bonds (\d\.\d\d?)% gross/AER 3-year", {"least": 100, "most": 100_000}))
# Treasury bills are sold at weekly auctions, and the official site does not allow automated reading, so this one is always entered by hand.
# Higher rates for new customers or for a limited time, and accounts that banks keep on separate pages.
bank("chase", "https://www.chase.co.uk/gb/en/saver-boosted", ("Chase Saver, 12 month boost", "easy", r"Boost your savings with ~", {"promo": True, "who": NEW, "most": 1_000_000, "note": "Includes a boost for the first 12 months. Needs their current account, and has to be opened in your first 31 days as a customer."}))
bank("zopa", "https://www.zopa.com/savings", ("Limited Access pot, 12 month bonus", "easy", r"Earn ~ AER with our new Limited Access pot", {"promo": True, "who": NEW, "most": 50_000, "note": "Includes a bonus for the first 12 months, on the first £50,000. Three withdrawals a year."}))
bank("oaknorth", "https://oaknorth.co.uk/personal-savings/", ("Easy Access Tracker, 3 month boost", "easy", r"Easy Access Tracker Next business day access Term [\d.]+%? / ~", {"promo": True, "who": "New to this account only", "least": 1, "note": "Includes a boost for the first 3 months only."}))
bank("monument", "https://www.monument.co/savings/welcome-saver", ("Welcome Saver", "easy", r"New clients can earn ~", {"promo": True, "who": NEW, "note": "Lasts 12 months, then becomes their Easy Access Tracker. Has to be opened within 14 days of joining."}), least=25_000)
bank("monument", "https://www.monument.co/savings/limited-access-saver", ("Limited Access Saver", "easy", r"Our rate ~", {"note": "Three withdrawals a year."}), least=25_000)
bank("marcus", "https://www.marcus.co.uk/uk/en/savings/reward-saver", ("Reward Saver", "easy", r"A higher rate when you don['’]t\. ~", {"note": MONTHLY}))
bank("nationwide", "https://www.nationwide.co.uk/savings/compare-savings-accounts-and-isas", ("30 month fixed, members only", 30, r"30 Month Member Exclusive Online Bond For a limited time, .{0,160}?save up to £10,000\. ~", {"who": OWN, "least": 1, "most": 10_000, "note": "For a limited time. Needs a qualifying account with them."}))
bank("santander", "https://www.santander.co.uk/personal/savings-and-investments/savings", ("Edge saver, up to £4,000", "easy", r"Explorer current account customers ~", {**BONUS, "who": "Needs their Edge current account", "least": 1, "most": 4_000, "note": "Includes a bonus for the first 12 months. Nothing is paid on money above £4,000."}))
bank("suffolk", "https://www.suffolkbuildingsociety.co.uk/savings/limited-access-savings-account", ("Single Access Saver", "easy", r"Single Access Saver A variable .{0,90}? Rate ~", {"note": "One withdrawal a year."}), least=100, most=500_000)
bank("dudley", "https://www.dudleybuildingsociety.co.uk/savings/personal-savings/instant-access/", ("1 Access Bonus Saver", "easy", r"1 Access Bonus Saver - \d+ .{0,160}?excluding bonus on £1,000\+ ~", {"tied": True, "note": "The bonus is lost if you close the account or withdraw more than once during the year."}), least=1_000, most=100_000)
bank("mansfield", "https://www.mansfieldbs.co.uk/view-all-savings/", ("180 day notice, Community Saver", "notice", r"180 Day Community Saver \(\w+ issue\) Account Levels £1" + _M, {"days": 180, "promo": True, "note": "Includes a bonus, after which the rate drops."}), least=1)
_B = "One withdrawal in each year to the end of February, or the bonus is lost."
bank("earl-shilton", "https://www.esbs.co.uk/reward-saver-online-issue-2/", ("Reward Saver, online", "easy", r"online\. Rate ~", {"tied": True, "promo": True, "note": "The bonus is only paid if you keep the account open for 12 months and withdraw no more than three times."}), least=20_000, most=250_000)
bank("earl-shilton", "https://www.esbs.co.uk/bonus-one-plus-online-issue-2/", ("Bonus One Plus, online", "easy", r"online\. Rate ~", {"note": _B}), least=90_000, most=250_000)
bank("earl-shilton", "https://www.esbs.co.uk/bonus-one-account-3/", ("Bonus One", "easy", r"by post\. Rate ~", {"note": _B}), least=5_000, most=85_000)

LIST.append({"key": "treasury:bill", "bank_id": "nsandi", "name": "UK Treasury bills", "maker": "UK government", "url": "https://www.dmo.gov.uk/responsibilities/money-markets/", "kind": "bill", "months": None, "pays": "bill",
             "note": None, "who": None, "promo": False, "least": None, "most": None, "find": None, "browser": False, "pdf": None})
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


def pdf_words(data):
    """The words in the first pages of a PDF."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("reading PDF files needs pypdf") from None
    if not data.startswith(b"%PDF"):
        raise ValueError("the rates file is not a PDF")
    try:
        text = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages[:10])
    except Exception:
        raise ValueError("the rates PDF could not be read") from None
    return re.sub(r"\s+", " ", text)


def linked_pdf(page, url, find, agreed=False):
    """The words of the PDF a page links to. The address is looked up every time, because it changes with each new set of rates.
    The file may sit under different robots.txt rules from the page, so those are checked too."""
    links = (html.unescape(x) for x in re.findall(r"""href=["']([^"']+)["']""", page))
    link = next((x for x in links if re.search(find, x, re.I)), None)
    if not link:
        raise ValueError("the link to the rates PDF was not found")
    link = urllib.parse.urljoin(url, link)
    if not agreed and not permitted(link):
        raise ValueError("the site does not allow automated reading")
    return pdf_words(sources.fetch(link, 30, 12_000_000))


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
    page = sources.fetch(url, 30, 12_000_000).decode("utf-8", "replace")      # a refusal stops here
    text = linked_pdf(page, url, items[0]["pdf"], agreed) if items[0]["pdf"] else words(page)
    if not items[0]["pdf"] and (items[0]["browser"] or agreed and not any(read(text, x) for x in items)):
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
