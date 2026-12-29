"""Private school results from the Independent Schools Council's yearly spreadsheets.

Its terms allow personal use only, so the files are loaded by the person using the app and kept in their data folder.
They are never shipped with the app. Schools are listed by name, with no official number, so matching is strict.
"""
import io
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
A_LEVEL = "Alevel_inc_Applied_and_International_Alevel_Total_"
GCSE = "Combined_Full_and_Short_Courses_Total_"
POINTS = {"Astar": 60, "A": 50, "B": 40, "C": 30, "D": 20, "E": 10}      # the scale the government's tables use
IB = {7: 60, 6: 50, 5: 30, 4: 20, 3: 10}     # higher level grades as A-level points, matched through the UCAS tariff

# The files the ratings use, as linked from www.isc.co.uk/research/exam-results. Add each new year's when it comes out in October.
# The ISC turns away programs, so the person's own browser downloads these and the app picks them up afterwards.
SITE = "https://www.isc.co.uk/media/"
FILES = ["sztkkqln/gcse_202610231206-boys-and-girls.xlsx", "oqapc5j2/alevelcombined_202610231206-boys-and-girls.xlsx", "e0ridxiu/ib_202610231206-boys-and-girls.xlsx",
         "efilwye4/gcse_202510201134-boys-and-girls.xlsx", "fazj55l2/alevelcombined_202510201136-boys-and-girls.xlsx", "apcl0anr/ib_202510201136-boys-and-girls.xlsx",
         "o3eftrg0/gcse_202410240931.xlsx", "mbajdils/alevelcombined_202410240930-boys-and-girls.xlsx", "jbsl5f5o/ib_202410240930-boys-and-girls.xlsx"]


def downloads():
    """This computer's Downloads folder, wherever it has been moved to."""
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
        except OSError:
            pass
    return Path.home() / "Downloads"


def saved(folder, name):
    """The newest finished copy of one of FILES in a folder, allowing for names such as "gcse_2026 (1).xlsx"."""
    stem = name.removesuffix(".xlsx")
    try:
        found = [p for p in folder.glob(stem + "*.xlsx") if re.fullmatch(re.escape(stem) + r"( ?\(\d+\))?\.xlsx", p.name) and 0 < p.stat().st_size < 20_000_000]
        return max(found, key=lambda p: p.stat().st_mtime, default=None)
    except OSError:
        return None


def _part(z, name):
    info = z.getinfo(name)
    if info.file_size > 60_000_000:
        raise ValueError("That spreadsheet is too large")
    raw = z.read(info)
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:
        raise ValueError("That spreadsheet could not be read")
    return ET.fromstring(raw)


def sheet(raw):
    """The first sheet as a list of {heading: value}."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in _part(z, "xl/sharedStrings.xml").iter(NS + "si")]
            rows = []
            for row in _part(z, "xl/worksheets/sheet1.xml").iter(NS + "row"):
                out = {}
                for c in row.iter(NS + "c"):
                    v = c.find(NS + "v")
                    if v is not None and v.text is not None:
                        out[re.sub(r"\d", "", c.get("r", ""))] = shared[int(v.text)] if c.get("t") == "s" else v.text
                rows.append(out)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError):
        raise ValueError("That is not an Excel spreadsheet this app can read")
    if not rows:
        raise ValueError("That spreadsheet is empty")
    return [{rows[0].get(k, k): v for k, v in r.items()} for r in rows[1:]]


def _name(v, drop=()):
    v = re.sub(r"[^a-z0-9 ]", " ", re.sub(r"['’`]", "", v.lower()).replace("&", " "))
    return " ".join(w for w in v.split() if w not in {"the", "gdst", "school", "schools", "and", *drop})


def match(row, schools):
    """The one private school with this name in the right place, or None."""
    row = {**row, "Name": re.sub(r"\s*\(.*?\)", "", row["Name"])}
    county, town = row.get("County", ""), row.get("Town", "").strip().lower()
    def placed(s):
        return county == "Greater London" or (len(town) > 3 and (town in s.get("address", "").lower() or town in s["borough"].lower()))
    # Try the whole name, then without a trailing place ("King's College School, Wimbledon"), then without London
    for drop, cut in (((), False), ((), True), (("london",), False)):
        want = _name(row["Name"].split(",")[0] if cut else row["Name"], drop)
        got = [s for s in schools if want and _name(s["name"], drop) == want and placed(s)]
        if len(got) == 1:
            return got[0]
    return None


def _n(r, key):
    try:
        return float(r.get(key) or 0)
    except ValueError:
        return 0


def parse(raw, filename, schools):
    """(kind, year, {urn: figures}, [London names not matched])"""
    year = re.search(r"(20\d\d)\d{4}", filename or "")
    if not year:
        raise ValueError("Keep the file's original name, because the year is taken from it")
    rows = sheet(raw)
    heads = {k for r in rows[:5] for k in r}
    kind = "ib" if "IB_Higher_Total_Entries" in heads else "alevel" if A_LEVEL + "Entries" in heads else "gcse" if "Percentage_of_Entries_AStar_to_A_or_9_To_7" in heads else None
    if not kind or "Name" not in heads:
        raise ValueError("This is not one of the ISC's GCSE, A-level or IB spreadsheets")
    if ("boys" in filename.lower()) != ("girls" in filename.lower()):
        raise ValueError("Use the file that covers boys and girls together")
    private = [s for s in schools if s.get("private")]
    out, missed = {}, []
    for r in rows:
        if kind == "gcse":
            pupils = _n(r, GCSE + "Candidates")
            entries = _n(r, GCSE + "AStarToG_Entries") + _n(r, GCSE + "9To1_Entries")
            v = {"top": round(_n(r, "Percentage_of_Entries_AStar_to_A_or_9_To_7"), 1), "pts": round(_n(r, "Points_per_Entry_Total"), 2) or None, "each": round(entries / pupils, 1) if pupils else None, "n": int(pupils)}
        elif kind == "ib":
            entries, pupils = _n(r, "IB_Higher_Total_Entries"), _n(r, "Candidates_who_took_IB_exams_Total")
            points = sum(_n(r, f"IB_Higher_Total_{g}") * p for g, p in IB.items())
            v = {"avg": round(_n(r, "International_Baccalaureate_Diploma_Average_Points"), 1) or None, "aps": round(points / entries, 1), "entries": int(entries), "n": int(pupils)} if entries else {}
        else:
            entries, pupils = _n(r, A_LEVEL + "Entries"), _n(r, "Candidates_who_took_Alevel_inc_Applied_and_International_Alevel_exams_Total")
            top = _n(r, A_LEVEL + "Astar") + _n(r, A_LEVEL + "A")
            points = sum(_n(r, A_LEVEL + g) * p for g, p in POINTS.items())
            v = {"aps": round(points / entries, 1), "entries": int(entries), "top": round(100 * top / entries, 1), "ab": round(100 * (top + _n(r, A_LEVEL + "B")) / entries, 1), "n": int(pupils)} if entries else {}
        if not entries or not r.get("Name"):
            continue
        s = match(r, private)
        if s:
            out[str(s["urn"])] = v
        elif r.get("County") == "Greater London":
            missed.append(r["Name"])
    if not out:
        raise ValueError("No London private schools were found in that file")
    return kind, year[1], out, missed
