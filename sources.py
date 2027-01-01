"""Pulls bank data from public sources. Every function returns plain data; nothing is stored here."""
import gzip
import html
import io
import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

import pillar3

RATINGS_URL = "https://bankcreditratings.co.uk/data/uk-bank-credit-ratings.json"
NEWS_FEEDS = {
    "Bank of England / PRA": "https://www.bankofengland.co.uk/rss/news",
    "FCA": "https://www.fca.org.uk/news/rss.xml",
}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CoupleHubApp/1.0"
MAX_BYTES = 40_000_000


def _check_public(url):
    """Only fetch ordinary public web addresses, never something on the home network."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Use a full web address starting with https://")
    for info in socket.getaddrinfo(p.hostname, None):
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise ValueError("That address is not on the public internet")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirects)


def fetch(url, timeout=30, limit=MAX_BYTES):
    url = urllib.parse.quote(url.strip(), safe=":/?&=%#~+,;@!$'()*[]")
    _check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with _opener.open(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("File is too large")
    return data


def lines(url, timeout=60, limit=2_000_000_000):
    """The lines of a very large text file as they arrive, so it never has to fit in memory."""
    _check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"})
    with _opener.open(req, timeout=timeout) as r:
        body = gzip.GzipFile(fileobj=r) if r.headers.get("Content-Encoding") == "gzip" else r
        for line in io.TextIOWrapper(body, "utf-8-sig", newline=""):
            limit -= len(line)
            if limit < 0:
                raise ValueError("File is too large")
            yield line


# ---- credit ratings -------------------------------------------------------

def get_ratings():
    """{frn: {ratings, outlooks, unrated, brands, as_of, source}} from the open ratings file."""
    out = {}
    names = {"s_and_p": "S&P", "moodys": "Moody's", "fitch": "Fitch"}
    for b in json.loads(fetch(RATINGS_URL))["banks"]:
        frn = b.get("fca_frn")
        if not frn or b["name"] == "Tesco Bank":  # Tesco repeats Barclays' firm number
            continue
        got = {names[k]: v for k, v in (b.get("ratings") or {}).items() if v and k in names and v.get("rating")}
        out[frn] = {
            "ratings": {k: v["rating"] for k, v in got.items()},
            "outlooks": {k: v.get("outlook") for k, v in got.items()},
            "links": {k: v.get("source_url") for k, v in got.items()},
            "unrated": b.get("status") == "not-rated",
            "brands": b.get("trading_names") or [],
            "as_of": max((v.get("as_of") or "" for v in got.values()), default="") or date.today().isoformat(),
            "source": b.get("url") or RATINGS_URL,
        }
    if len(out) < 20:
        raise ValueError("The ratings file looked incomplete, so it was ignored")
    return out


# ---- Pillar 3 reports -----------------------------------------------------

_MON = r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"


def period_of(text):
    """Best guess at the period a report covers, from its link text and file name: (year, month)."""
    t = urllib.parse.unquote(text).lower().replace("_", "-")
    guesses = []
    for m in re.finditer(rf"({_MON})[a-z]*[ \-]*(20\d\d|\d\d)(?!\d)", t):
        guesses.append((_year(m.group(2)), _MON.split("|").index(m.group(1)) + 1))
    for m in re.finditer(rf"(20\d\d)[ \-]*({_MON})", t):
        guesses.append((int(m.group(1)), _MON.split("|").index(m.group(2)) + 1))
    for m in re.finditer(r"q([1-4])[ \-/]*(20\d\d|\d\d)(?!\d)", t):
        guesses.append((_year(m.group(2)), int(m.group(1)) * 3))
    for m in re.finditer(r"(20\d\d)[ \-/]*q([1-4])", t):
        guesses.append((int(m.group(1)), int(m.group(2)) * 3))
    half = re.search(r"\bh1|half|hy|interim|mid-year", t)
    years = [int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", t)] or \
            [2000 + int(y) for y in re.findall(r"(?:h1|hy)[ \-]?(\d\d)(?!\d)", t)]
    if not guesses and years:
        guesses.append((max(years), 6 if half else 12))
    now = (date.today().year + 1, 12)
    return max((g for g in guesses if (2015, 1) <= g <= now), default=(0, 0))


def _year(s):
    return int(s) if len(s) == 4 else 2000 + int(s)


def find_reports(cfg):
    """Candidate report links, newest first."""
    match = re.compile(cfg.get("match", r"pillar"), re.I)
    exclude = re.compile(cfg["exclude"], re.I) if cfg.get("exclude") else None
    found, errors = {}, []
    for page in cfg.get("index", []):
        try:
            doc = fetch(page).decode("utf-8", "replace")
        except Exception as e:
            errors.append(f"{urllib.parse.urlsplit(page).hostname}: {e}")
            continue
        for m in re.finditer(r"""(?is)<a\b[^>]*?href=["']([^"'#][^"']*)["'][^>]*>(.*?)</a>""", doc):
            link = urllib.parse.urljoin(page, html.unescape(m.group(1)))
            text = re.sub(r"<[^>]+>|\s+", " ", html.unescape(m.group(2))).strip()
            both = text + " " + urllib.parse.unquote(link)
            if match.search(both) and not (exclude and exclude.search(both)) \
                    and not re.search(r"remuneration|\.xlsx?\b|\.html?$", both, re.I) and link not in found:
                found[link] = (period_of(text + " " + link), -len(found))
    if cfg.get("url") and cfg["url"] not in found:
        found[cfg["url"]] = (period_of(cfg["url"]), -len(found))
    return sorted(found, key=lambda u: found[u], reverse=True), errors


def read_report(url, only=None):
    data = fetch(url, timeout=60)
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ValueError("That link is not a PDF")
    return pillar3.parse_pdf(data, only)


def get_pillar3(cfg, known_url=None):
    """Read the newest report that contains key metrics. Returns None if nothing newer than known_url."""
    links, errors = find_reports(cfg)
    if not links:
        raise ValueError("; ".join(errors) or "No report found on the bank's page")
    last, best = "No key metrics table found", None
    for url in links[:4]:
        if url == known_url:
            break
        try:
            got = read_report(url, cfg.get("only"))
        except ImportError:
            raise
        except Exception as e:
            last = str(e)
            continue
        got["source"] = url
        # Small societies no longer report NSFR, so for them a newer report without it beats an older one with it.
        if all(k in got for k in ("cet1", "leverage", "lcr", *(() if cfg.get("no_nsfr") else ("nsfr",)))):
            return got
        if len(got) > 3 and (best is None or len(got) > len(best)):
            best = got
        if best and links.index(url) >= 2:
            break
    if best:
        return best
    if known_url in links:
        return None
    raise ValueError(last)


# ---- market price (information only, not scored) ---------------------------

def get_market(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=1y&interval=1wk"
    res = json.loads(fetch(url))["chart"]["result"][0]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c]
    price = res["meta"].get("regularMarketPrice") or closes[-1]
    return {"ticker": ticker, "price": price, "currency": res["meta"].get("currency"),
            "change_1y": round((price / closes[0] - 1) * 100, 1), "low_1y": min(closes), "high_1y": max(closes),
            "source": f"https://uk.finance.yahoo.com/quote/{ticker}"}


# ---- regulator news --------------------------------------------------------

def get_news():
    items, errors = [], []
    for name, url in NEWS_FEEDS.items():
        try:
            root = ET.fromstring(fetch(url))
        except Exception as e:
            errors.append(f"{name}: {e}")
            continue
        for it in root.iter("item"):
            title = html.unescape(it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            body = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
            raw = it.findtext("pubDate") or ""
            try:
                when = parsedate_to_datetime(raw).date().isoformat()
            except (TypeError, ValueError):
                when = datetime.now(timezone.utc).date().isoformat()
            if title and link.startswith("http"):
                items.append({"source": name, "title": title, "link": link, "date": when,
                              "body": re.sub(r"\s+", " ", body).strip()[:600]})
    if errors and not items:
        raise ValueError("; ".join(errors))
    return items


def match_news(items, banks):
    """Tag each item with the banks it names. Case-sensitive whole names, to avoid false hits."""
    generic = {"Direct Saver", "Income Bonds", "Premium Bonds"}
    for it in items:
        text = it["title"] + " " + it["body"]
        it["banks"] = [b["id"] for b in banks if not b.get("hidden") and any(
            re.search(rf"\b{re.escape(n)}\b", text)
            for n in {b["name"].split(" (")[0], b.get("legal") or b["name"], *b["brands"]} - generic if len(n) > 3)]
    return items
