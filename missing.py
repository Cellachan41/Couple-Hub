"""Reads what you hand over yourself: a report saved from a bank's site, or words copied from one of its pages.

Nothing here goes online and nothing is saved. It only suggests figures, each with the line it came from, for you to check.
"""
import io
import re
from collections import Counter
from datetime import date

import pillar3
import savings

MOST_PAGES = 400
CET1 = r"(?:common equity tier 1|core (?:equity )?tier 1|CET ?1)(?: \(.?CET ?1.?\))?(?: capital)?(?: ratio)?"
# measure: (what it is called in reports, lowest believable, highest believable)
CALLED = {
    "cet1": (CET1 + r"|(?<!total )(?:tier 1|risk[- ]based) (?:capital )?ratio|(?<!total )(?<!gross )(?<!free )(?<!total regulatory )(?<!overall )\bcapital ratio", 6, 90),
    "leverage": (r"leverage ratio", 2, 60),
    "lcr": (r"(?:liquidity coverage (?:ratio|requirement|rate)(?: \(.?LCR.?\))?|\bLCR\b)", 100.01, 5000),
    "nsfr": (r"(?:net stable funding ratio(?: \(.?NSFR.?\))?|\bNSFR\b)", 80, 1000),
}
PERCENT = re.compile(r"(?<![\d.,])(\d{1,2},\d{3}|\d{1,4})(\.\d{1,2})?\s?%")
BARE = re.compile(r"^\W{0,4}(?:ratio\W{0,3})?(?:\(?%\)?\W{0,3})?(\d{1,3}\.\d{1,2})(?=\s+\d{1,3}\.\d{1,2}\b)")      # a table row with no % sign
OTHER = re.compile(r"(?i)total capital|tier 2|minimum|requirement|regulatory limit|buffer|average|threshold|target|appetite|at least|in excess of|above the|available after|surplus")
STOP = re.compile(r"(?i)leverage ratio|liquidity coverage|\bLCR\b|net stable|\bNSFR\b|total capital ratio|solvency ratio|common equity tier 1|CET ?1|cost[ -]to[ -]income")


def pdf_pages(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("The PDF reader is not installed. Close the app and run start.bat while online.") from None
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ValueError("That file is not a PDF")
    try:
        reader, out = PdfReader(io.BytesIO(data)), []
        for page in reader.pages[:MOST_PAGES]:
            try:
                out.append(page.extract_text() or "")
            except Exception:
                out.append("")
        return out
    except Exception:
        raise ValueError("That PDF is locked, so the app can't open it. Open it yourself, copy the page with the ratios and paste it below.") from None


def _snippet(page, start, end):
    a, b = max(0, start - 70), min(len(page), end + 50)
    return ("…" if a else "") + page[a:b].strip() + ("…" if b < len(page) else "")


def find_ratios(pages):
    """{measure: [{value, page, line}]}, the likeliest first, and the date they are for."""
    pages = [re.sub(r"(\d) %", r"\1%", re.sub(r"(\d) \. (\d)", r"\1.\2", re.sub(r"\b(\d) (\d)\. (\d) ?%", r"\1\2.\3%", re.sub(r"\s+", " ", p)))) for p in pages]
    table = pillar3.parse_text(pages) or {}
    out = {}
    for key, (name, low, high) in CALLED.items():
        votes, where = Counter(), {}
        for n, page in enumerate(pages, 1):
            for m in re.finditer(name, page, re.I):
                after = page[m.end():m.end() + 130]
                cut = STOP.search(after)
                after = after[:cut.start()] if cut else after
                full, hit, weight, at = "ratio" in m[0].lower() or key == "lcr", None, 2, 0
                for x in PERCENT.finditer(after):       # "above the minimum of 100%, at 310.7%": pass over the first
                    if low <= float((x[1] + (x[2] or "")).replace(",", "")) <= high:
                        aside = OTHER.search(after[at:x.start()])
                        if not hit or not aside:
                            hit, weight = x, .2 if aside else 2
                        if not aside:
                            break
                    at = x.end()
                if not hit and full:
                    hit, weight = BARE.search(after), 1
                if not hit or not full and "£" in after[:hit.start()]:
                    continue
                value = float((hit[1] + (hit[2] or "" if hit.re is PERCENT else "")).replace(",", ""))
                if not low <= value <= high:
                    continue
                if key == "cet1" and not re.match(CET1, m[0], re.I):
                    weight *= .2        # some reports never say which kind of capital they mean
                if re.search(r"(?i)(?:minimum|average|required?)\W+(?:\w+\W+)?$", page[max(0, m.start() - 30):m.start()]):
                    weight = .2
                votes[value] += weight
                if value not in where or weight > where[value][0]:
                    where[value] = (weight, n, _snippet(page, m.start(), m.end() + hit.end()))
        if key in table:
            v = table[key]
            votes[v] += 8 if re.search(r"(?i)KM ?1|key metrics", pages[table["page"] - 1]) else 1.5
            if v not in where:
                n = table["page"]
                m = next((x for x in re.finditer(name, pages[n - 1], re.I) if f"{v:g}" in pages[n - 1][x.end():x.end() + 200]), None)
                where[v] = (5, n, _snippet(pages[n - 1], m.start(), m.end() + 60) if m else "")
        # 21.8 and 21.84 are the same figure: count them together and keep the fuller one.
        for v in sorted(votes, key=lambda x: len(f"{x:g}")):
            fuller = next((w for w in votes if w != v and len(f"{w:g}") > len(f"{v:g}") and abs(w - v) < .051), None)
            if fuller is not None:
                votes[fuller] += votes.pop(v)
        best = sorted(votes, key=lambda v: (-votes[v], where[v][1]))[:4]
        if best:
            out[key] = [{"value": v, "page": where[v][1], "line": where[v][2]} for v in best]
    return out, _dated(pages, table)


def _dated(pages, table):
    """The end of the year or half-year a report covers."""
    votes = Counter()
    for p in pages[:30]:
        for m in re.finditer(r"(?i)(?:year|period|months|half[ -]year) (?:ended|ending|to)|as at|at", p):
            for d in pillar3.find_dates(p[m.end():m.end() + 24])[:1]:
                votes[d] += 1
    if votes:
        most = max(votes.values())
        return max(d for d in votes if votes[d] >= most * .5).isoformat()
    return table.get("as_of")


def _core(name):
    return re.sub(r"(?i)\s*\(.*?\)|\b(the|bank|building society|society|plc|limited|ltd|uk|company)\b|[&,.]", " ", name)


def whose(pages, banks, file=""):
    """Banks named in the words or the file's name, the likeliest first. Empty when nothing stands out."""
    flat = lambda t: " " + re.sub(r"[^a-z0-9]+", " ", t.lower().replace("&", " and ")) + " "
    front, rest, name = flat(" ".join(pages[:6])), flat(" ".join(pages[6:60])), flat(re.sub(r"%20|[-_+]", " ", file))
    marks = {}
    for b in banks:
        mark = 0
        for full in {flat(x) for x in (b["name"].split(" (")[0], b.get("legal") or "") if x}:
            mark = max(mark, 6 * front.count(full) + rest.count(full) + 8 * name.count(full))
        core = flat(_core(b["name"])).strip()
        if b.get("type") == "society" and " " in core and " and " not in core:      # Melton Mowbray now calls itself just Melton
            mark += 3 * front.count(f" {core.split()[0]} building society ")
        if len(core) > 4:       # "Shawbrook Group plc" for Shawbrook Bank, but never a bare "Leeds"
            firm = rf" {re.escape(core)} (?:bank|group|building society|plc|holdings|limited|banking)\b"
            mark += 3 * len(re.findall(firm, front)) + .5 * len(re.findall(firm, rest)) + (4 if f" {core} " in name else 0) + .3 * front.count(f" {core} ") + .1 * rest.count(f" {core} ")
        if mark:
            marks[b["id"]] = mark
    best = sorted(marks, key=marks.get, reverse=True)
    if not best or marks[best[0]] < 3:
        return []
    return [x for x in best if marks[x] >= marks[best[0]] * .6][:5]


# ---- savings rates in words copied from a page

RATE = re.compile(r"(?<![\d.£,])(\d(?:\.\d{1,2})?)\s?%")
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "nine": 9, "ten": 10}
_N = r"(\d{1,3}|" + "|".join(WORDS) + ")"
TERM = re.compile(rf"(?i)\b{_N}[ -]?(year|yr|month|mth)s?\b")
NOTICE = re.compile(r"(?i)\b(\d{1,3})[ -]?days?['’]?s?['’]?[ -]+(?:\w+ )?(?:notice|access)|notice(?: \w+)? (\d{1,3})\b")
EASY = re.compile(r"(?i)\b(easy|instant|immediate|flexible|limited|double|triple) (?:online |saver )?(?:access|saver)|no notice|call account|current account")
NOT_A_RATE = re.compile(r"(?i)base rate|bank rate|inflation|\bCPI\b|\btax\b|mortgage|\bloan|\bAPR\b|overdraft|penalt|charge")


def _product(line):
    """What an account is, when a line of words says so."""
    m = NOTICE.search(line)
    if m:
        n = int(m[1] or m[2])
        return {"kind": "notice", "days": n, "months": None, "name": f"{n} day notice"}
    m = TERM.search(line)
    if m and not re.search(r"(?i)withdrawal|bonus|first 12|interest paid", line):
        n = WORDS.get(m[1].lower()) or int(m[1])
        n *= 12 if m[2].lower().startswith("y") else 1
        if 1 <= n <= 120:
            return {"kind": "fixed", "days": None, "months": n, "name": f"{n // 12} year fixed" if n % 12 == 0 else f"{n} month fixed"}
    m = EASY.search(line)
    if m:
        return {"kind": "easy", "days": None, "months": None, "name": m[0].strip().capitalize() if "access" in m[0].lower() else "Easy access"}
    return None


def find_rates(words, bank_id=None):
    """[{name, kind, months, days, rate, line, key}] from copied words. key: an account the app already lists."""
    flat, out = re.sub(r"(\d) %", r"\1%", re.sub(r"\s+", " ", words)), []
    for x in savings.LIST:
        if x["bank_id"] == bank_id and x["find"]:
            m = re.search(x["find"], flat, re.I)
            if m and savings.LOW <= float(m[1]) <= savings.HIGH:
                out.append({**{k: x[k] for k in ("key", "name", "kind", "months")}, "days": x.get("days"), "rate": float(m[1]), "line": _snippet(flat, m.start(1), m.end(1))})
    seen = {(r["kind"], r["months"], r["days"]) for r in out if r["kind"] != "easy"} | ({("easy", None, None)} if any(r["kind"] == "easy" for r in out) else set())
    lines = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"[\r\n]+", words)]
    lines = [x for x in lines if x]
    now, age = None, 0
    for line in lines:
        # A line may hold several accounts: read it piece by piece, each piece ending at a rate.
        at = 0
        for m in [*RATE.finditer(line), None]:
            piece = line[at:m.start()] if m else line[at:]
            found = _product(piece)
            if found:
                now, age = found, 0
            if not m:
                break
            at = m.end()
            rate = float(m[1])
            if not now or age > 8 or not savings.LOW <= rate <= savings.HIGH or NOT_A_RATE.search(piece[-60:] + line[m.end():m.end() + 20]):
                continue
            mark = (now["kind"], now["months"], now["days"])
            aer = bool(re.search(r"(?i)\bAER\b", piece[-25:] + line[m.end():m.end() + 12]))
            old = next((r for r in out if r.get("mark") == mark), None)
            if old:
                if aer and not old["aer"]:
                    old.update(rate=rate, aer=True, line=line[:200])
                elif rate != old["rate"] and rate not in old["others"]:
                    old["others"].append(rate)
            elif mark not in seen:
                out.append({**now, "rate": rate, "line": line[:200], "key": None, "mark": mark, "aer": aer, "others": []})
        age += 1
    for r in out:       # The AER is never below the gross rate printed beside it, so a slightly higher second figure is the AER.
        if r.get("others") and not r["aer"] and 0 < r["others"][0] - r["rate"] <= .2:
            r["rate"], r["others"][0] = r["others"][0], r["rate"]
    return [{k: v for k, v in r.items() if k not in ("mark", "aer")} for r in out[:40]]


def look(pages, banks, file="", bank_id=None):
    """Everything worth suggesting from one file or one paste."""
    joined = "\n".join(pages)
    if len(joined.strip()) < 20:
        raise ValueError("There are not enough words there to read. If it is a scanned report, type the figures in instead.")
    ratios, as_of = find_ratios(pages)
    guess = [bank_id] if bank_id else whose(pages, banks, file)
    # A report full of ratios is not a rate sheet.
    return {"bank_id": guess[0] if len(guess) == 1 else None, "maybe": guess, "ratios": ratios, "as_of": as_of, "pages": len(pages),
            "rates": find_rates(joined, guess[0] if len(guess) == 1 else None) if len(pages) <= 12 and len(ratios) < 2 else []}
