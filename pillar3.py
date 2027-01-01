"""Reads the standard "UK KM1 - Key metrics" table out of a bank's Pillar 3 PDF.

Every UK bank reports KM1 under the same PRA template, so row 5 (CET1), row 14
(leverage), row 17 (LCR) and row 20 (NSFR) mean the same thing for each bank.
"""
import io
import re
from calendar import monthrange
from collections import Counter
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9

# metric: (label pattern, lowest believable value, highest believable value)
LABELS = {
    "cet1": (r"(?:Common Equity Tier 1|CET ?1)(?: \(?.?CET ?1.?\)?)?(?: capital)? ratio|\b5 CET1(?= \d)", 4, 600),
    "leverage": (r"(?<!Average )(?<!model )(?<!Basel III )(?<!CET1 )(?<!AT1 )(?:UK )?Leverage ratio(?: \(%\))?(?: \(?excluding (?:claims on central banks|the impact of[^)]{0,90}\)))?", 2, 300),
    "lcr": (r"(?:Liquidity coverage ratio(?: \(.?LCR.?\))?|\b17 LCR)", 90, 5000),
    "nsfr": (r"(?:NSFR(?: ratio)?|Net stable funding ratio(?: \(.?NSFR.?\))?)", 80, 1000),
}
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# What may sit between a label and its first figure: "(%)", "(adjusted value)", a footnote mark.
GAP = re.compile(r"^(?:\s*(?:\(as a percentage[^)]*\)|\(adjusted value\)|\(%\)|%))*"
                 r"(?:\(\d\)|\d(?=\s))?(?:\s*(?:\(%\)|\(\d\)))*\s*", re.I)
RUN = re.compile(rf"(?:(?:{NUM})\s*%?\s*)+")
DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[ \-]+([A-Za-z]{3,9})\.?[ \-'’]+(20\d\d|\d\d)\b")
DATE_MY = re.compile(r"\b([A-Za-z]{3,9})[ \-](20\d\d|\d\d)\b")
DATE_NUM = re.compile(r"\b(\d{2})[./](\d{2})[./](20\d\d|\d\d)\b")


def find_dates(text):
    """Month-end dates only: reporting dates are month ends, publication dates rarely are."""
    out = []
    found = [(m.start(), m.group(1), MONTHS.get(m.group(2).lower()), m.group(3)) for m in DATE.finditer(text)]
    found += [(m.start(), m.group(1), int(m.group(2)), m.group(3)) for m in DATE_NUM.finditer(text)]
    for m in DATE_MY.finditer(text):  # "Dec-25" or "December 2025" column headings
        mon = MONTHS.get(m.group(1).lower())
        if mon and not re.search(r"\b\d{1,2}(?:st|nd|rd|th)?[ \-]$", text[max(0, m.start() - 6):m.start()]):
            year = int(m.group(2)) + (2000 if len(m.group(2)) == 2 else 0)
            found.append((m.start(), monthrange(year, mon)[1], mon, str(year)))
    for _, d, mon, y in sorted(found, key=lambda x: x[0]):
        try:
            dt = date(int(y) + (2000 if len(y) == 2 else 0), mon or 0, int(d))
            if dt.day == monthrange(dt.year, dt.month)[1] and dt <= date.today():
                out.append(dt)
        except ValueError:
            pass
    return out


def _rows(text, label, lo, hi, numbered=False):
    """Each run of believable numbers straight after a row label, e.g. '13.6% 13.4% 13.2%'."""
    for m in re.finditer(label, text, re.I):
        after = GAP.sub("", text[m.end():m.end() + 160], count=1)
        run = RUN.match(after)
        if numbered and not re.search(r"\b(?:5|14|17|20)\s*$", text[max(0, m.start() - 4):m.start()]) \
                and not re.match(r"\d", m.group(0)):
            continue
        if run:
            vals = [float(n.replace(",", "")) for n in re.findall(NUM, run.group(0))]
            # "(%) 2 6.7 6.6": a stray footnote mark before figures with decimals.
            if len(vals) > 1 and re.match(r"\d\s", run.group(0)) and "." in run.group(0).split()[1]:
                vals = vals[1:]
            # "Leverage ratio 13 Total exposure measure" is a heading plus the next row's number.
            if re.fullmatch(r"\d{1,2}\s*", run.group(0)) and re.match(r"[A-Za-z]", after[run.end():]):
                continue
            if vals and lo <= vals[0] <= hi:
                yield m.start(), [v for v in vals if lo <= v <= hi]


def parse_text(pages, only=None):
    """Return {cet1, leverage, lcr, nsfr, as_of, page} from a list of page texts.

    `only` is for reports covering several companies: tables are read from the first
    page matching it (and the page after), while dates still come from the front pages.
    """
    # Some PDFs split a figure into pieces: "14 . 7 %".
    pages = [re.sub(r"(\d) \. (\d)", r"\1.\2", re.sub(r"\s+", " ", p)) for p in pages]
    if only:
        start = next((i for i, p in enumerate(pages) if re.search(only, p)), None)
        if start is None:
            return {}
        pages = [p if i < 2 or start <= i <= start + 1 else "" for i, p in enumerate(pages)]
    # Rows carrying the template's own numbers (5, 14, 17, 20) count for more than prose or summaries.
    score = [sum((next(_rows(p, *lab), None) is not None) + (next(_rows(p, *lab, numbered=True), None) is not None)
                 for lab in LABELS.values()) for p in pages]
    if not score or max(score) < 1:
        return {}
    score = [s + (0.5 if s and re.search(r"KM ?1", pages[i]) else 0) for i, s in enumerate(score)]
    best = score.index(max(score))
    # KM1 often spills over a page break. Further away, only trust rows with template numbers.
    near = [(i, abs(i - best) > 1) for i in (best, best - 1, best + 1, best - 2, best + 2) if 0 <= i < len(pages)]
    first = min(next(_rows(pages[best], *lab), (10 ** 6,))[0] for lab in LABELS.values())
    uniq = list(dict.fromkeys(find_dates(pages[best][:first])))
    # Newest column comes first in nearly every report; a few run oldest to newest.
    newest_last = len(uniq) >= 2 and uniq == sorted(uniq)
    out = {}
    for key, lab in LABELS.items():
        for i, strict in near:
            row = next(_rows(pages[i], *lab, numbered=True), None) or \
                (None if strict else next(_rows(pages[i], *lab), None))
            if row:
                out[key] = row[1][-1] if newest_last else row[1][0]
                break
    if len(out) < 2:
        return {}
    front = [d for p in pages[:max(5, best + 1)] for d in find_dates(p) if d.month % 3 == 0]
    seen = Counter(find_dates(pages[best][:first]))  # the reporting date is the one mentioned most
    as_of = max(seen, key=lambda d: (seen[d], d)) if seen else max(front) if front else None
    out["as_of"] = as_of.isoformat() if as_of else None
    out["page"] = best + 1
    return out


def pdf_pages(data, max_pages=60):
    from pypdf import PdfReader  # optional dependency
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, p in enumerate(reader.pages):
        if i >= max_pages:
            break
        try:
            pages.append(p.extract_text() or "")
        except Exception:
            pages.append("")
    return pages


def parse_pdf(data, only=None):
    return parse_text(pdf_pages(data), only)
