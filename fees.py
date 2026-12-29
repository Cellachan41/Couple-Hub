"""Finds a private school's day fees on its own website. Pages differ, so the result is a range to check, with its link."""
import html
import re
import urllib.parse
from datetime import date

import sources

LINK = re.compile(r'<a\b[^>]*?href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.S | re.I)
MONEY = re.compile(r"£\s?(\d{1,3}(?:,\d{3})+|\d{4,6})(?:\.\d\d)?")
SKIP = re.compile(r"deposit|registration|acceptance|enrolment|lunch|meal|nurser|kindergarten|pre-?reception|pre-?school|board(?:ing|er)|month|bursar|scholar|discount|"
                  r"sibling|visa|half.day|session|\bhours\b|\d ?[ap]m\b|toddler|morning|afternoon|trip|music|coach|bus\b|overseas|international", re.I)
EX = re.compile(r"(\+|plus|excl\w*\.?( of)?|before|without|net of) ?(20% )?V\.?A\.?T", re.I)
PER = re.compile(r"\(?(?:per|a|each|/) ?(?:term|annum|year)\b,?|\(?termly\b,?|\(?annually\b,?", re.I)
WHOLE = re.compile(r"fees? (?:\w+ ){0,5}(?:are|is) (?:\w+ )?(?P<ex>without|exclusive of|excluding|before|net of) (?:20% )?V\.?A\.?T", re.I)      # one sentence about every fee on the page
INC = re.compile(r"(inc\w*\.?( of)?|with) ?(20% )?V\.?A\.?T|V\.?A\.?T\.? (is )?(inc|at 20% inc)|after V\.?A\.?T", re.I)


def _text(raw):
    raw = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>|<!--.*?-->", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def _page(url):
    return sources.fetch(url, 12, 4_000_000).decode("utf-8", "replace")


READER = 2      # raise this when read() improves, so figures found by the old version are looked up again


def link(raw, base):
    """The most likely fees page among a home page's links."""
    found = []
    for href, label in LINK.findall(raw):
        label, href = _text(label).strip().lower(), html.unescape(href)
        if re.search(r"\bfees?\b", label + " " + re.sub(r"[-_/.]", " ", href.lower())) and not re.search(r"nursery|pay", label) and not href.lower().split("?")[0].endswith((".pdf", ".doc", ".docx")):
            found.append((not re.search(r"\bfees\b", label), len(label), urllib.parse.urljoin(base, href)))
    return min(found)[2] if found else None


def admissions(raw, base):
    """The home page's admissions link on the same site, where some schools keep their fees link."""
    host = lambda u: urllib.parse.urlsplit(u).netloc.lower().removeprefix("www.")
    for href, label in LINK.findall(raw):
        url = urllib.parse.urljoin(base, html.unescape(href))
        if url.startswith("http") and host(url) == host(base) and re.fullmatch(r"admissions?|joining us|how to apply", _text(label).strip().lower()):
            return url
    return None


def read(words):
    """{lo, hi, vat} for one term's day fees, or None. Annual, monthly and before-VAT versions of the same fee are dropped."""
    sums, last = [], 0
    for m in MONEY.finditer(words):
        before, after = words[max(last, m.start() - 70):m.start()], words[m.end():m.end() + 45].strip()
        termly, after = re.match(r"\(?(per|a|each|/) ?term\b|\(?termly", after, re.I) or re.search(r"(per term|termly)( fees?)?( are| is|:)? *$", before, re.I), PER.sub("", after, count=1).strip() if PER.match(after) else after
        said = [(k.start(), v) for v, rule in (("ex", EX), ("inc", INC)) for k in rule.finditer(words, max(0, m.start() - 600), m.start())]
        tax = "ex" if EX.match(after.lstrip("( ")) else "inc" if INC.match(after.lstrip("( ")) else max(said)[1] if said else None     # else the nearest heading above it
        last = m.end()
        sums.append((float(m[1].replace(",", "")), before, tax, bool(termly)))
    near = lambda x, y: abs(x - y) <= max(3, y * 0.0005)
    every = [s[0] for s in sums]
    is_tax = lambda x: any(near(5 * x, y) for y in every) and any(near(6 * x, y) for y in every)       # a column of VAT amounts
    good = [(x, a) for x, b, a, _ in sums if not SKIP.search(b) and not is_tax(x)]
    yearly = [(x / 3, a) for x, b, a, t in sums if 6000 <= x <= 48000 and not t and not SKIP.search(b) and not is_tax(x)]
    term = [(x, a) for x, a in good if 2000 <= x <= 16000 and not any(near(x, 3 * y) or near(4 * x, y) for y in every)]
    says_year = re.search(r"per annum|annual|per year|a year|yearly", words, re.I) or not re.search(r"(per|a|each|/) ?term\b|termly", words, re.I)
    if yearly and says_year and (not term or max(x for x, _ in term) < 0.6 * max(x for x, _ in yearly) and len(yearly) > 1):
        term, every = yearly, [x / 3 for x in every]
    if any(x % 500 for x, _ in term):       # round sums among exact ones are usually deposits
        term = [(x, a) for x, a in term if x % 500]
    term = [(x, a) for x, a in term if x > 0.45 * max(y for y, _ in term)]
    if not term:
        return None
    term = [(x * 1.2, "inc") if any(near(3.6 * x, y) for y in every) else (x, a) for x, a in term]       # its yearly total with VAT is on the page
    pairs = [(x, a) for x, a in term if any(near(x, 1.2 * y) for y in every)]
    if pairs:
        vat, term = "inc", pairs
    else:
        inc, ex, said = INC.search(words), EX.search(words), {a for _, a in term} - {None}
        vat = "ex" if WHOLE.search(words) and "inc" not in said else said.pop() if len(said) == 1 else "inc" if inc and not ex else "ex" if ex and not inc else "unknown"
    figures = sorted(x * (1.2 if vat == "ex" else 1) for x, _ in term)
    return {"lo": round(figures[0]), "hi": round(figures[-1]), "vat": vat}


def find(site):
    """{url, lo, hi, vat, at}. Only url and at if the page was found but its fees could not be read."""
    out = {"at": date.today().isoformat(), "url": None, "v": READER}
    try:
        home = _page(site)
        out["url"] = link(home, site)
        if not out["url"] and (more := admissions(home, site)):
            out["url"] = link(_page(more), more)
        if out["url"]:
            out.update(read(_text(_page(out["url"]))) or {})
    except (OSError, ValueError, LookupError):
        pass
    return out
