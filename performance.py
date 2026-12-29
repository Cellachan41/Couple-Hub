"""Official results and Ofsted inspections for each London school.

Results: Department for Education, Explore Education Statistics. Inspections: Ofsted management information.
In the source files z means not applicable, c hidden because so few pupils, u unreliable. All become None here.
"""
import csv
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

import sources

SEED = Path(__file__).with_name("performance.json")
GRADES = Path(__file__).with_name("grades.json")      # overall grades held in August 2024, just before Ofsted stopped giving them
EES = "https://explore-education-statistics.service.gov.uk/"
GOV = "https://www.gov.uk/api/content/government/statistical-data-sets/"
RESULTS = {     # stage: publication, school-level file, averages file
    "k2": ("key-stage-2-attainment", "Key stage 2 institution level - Schools (performance)", "Attainment by region and local authority"),
    "k4": ("key-stage-4-performance", "Key stage 4 institution level - Performance", "Key stage 4 accountability metrics by school type to local authority level"),
    "k5": ("16-to-19-performance", "Schools and colleges - performance", "Schools and colleges - national performance"),
}
OFSTED = {
    "state": ("monthly-management-information-ofsteds-school-inspections-outcomes", "latest inspections as at"),
    "private": ("non-association-independent-schools-inspections-and-outcomes-management-information", "most recent inspections data as at"),
}
AREAS = {"Inclusion": "Inclusion", "Curriculum and teaching": "Curriculum and teaching", "Achievement": "Achievement",
         "Attendance and behaviour": "Attendance and behaviour", "Personal development and wellbeing": "Personal development and wellbeing",
         "Early years (where applicable)": "Early years", "Post-16 provision (where applicable)": "Sixth form", "Leadership and governance": "Leadership and governance"}
OLD_AREAS = {"overall effectiveness": "Overall", "quality of education": "Quality of education", "behaviour and attitudes": "Behaviour and attitudes",
             "personal development": "Personal development", "effectiveness of leadership and management": "Leadership and management",
             "early years provision (where applicable)": "Early years", "sixth form provision (where applicable)": "Sixth form"}
OLD_GRADES = {"1": "Outstanding", "2": "Good", "3": "Requires improvement", "4": "Inadequate"}
CONCERN = {"SM": "In special measures", "SWK": "Has serious weaknesses", "RSI": "Requires significant improvement"}


def num(v):
    try:
        x = float(v)
        return int(x) if x == int(x) else x
    except (TypeError, ValueError):
        return None


def rows(raw):
    if not isinstance(raw, bytes):      # lines still arriving from sources.lines
        return csv.DictReader(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    return csv.DictReader(io.StringIO(text, newline=""))


def year(r):
    """202526 is the school year ending in 2026."""
    return 2000 + int(r["time_period"][-2:])


class Match:
    """Finds our school for a row. A school that became an academy has a new URN but usually keeps its local number."""
    def __init__(self, schools):
        self.urn = {str(s["urn"]): s for s in schools}
        self.lae = {s["lae"]: s for s in schools if s.get("lae")}

    def __call__(self, r):
        s = self.urn.get(r["school_urn"])
        return (s, False) if s else (self.lae.get(r["school_laestab"]), True)


def _put(out, s, stage, y, values, earlier):
    got = out.setdefault(str(s["urn"]), {}).setdefault(stage, {"years": {}})
    if earlier and str(y) in got["years"]:
        return None
    got["years"][str(y)] = {**got["years"].get(str(y), {}), **{k: v for k, v in values.items() if v is not None}}
    if earlier:
        got["earlier"] = True
    return got


def key_stage_2(raw, match, out):
    for r in rows(raw):
        if r["breakdown"] not in ("Total", "3 year average"):
            continue
        s, earlier = match(r)
        if not s or s.get("private"):
            continue
        subject = r["subject"]
        if r["breakdown"] == "3 year average":
            if subject == "Reading, writing and maths" and num(r["expected_standard_pupil_percent"]) is not None:
                _put(out, s, "k2", year(r), {"avg3": num(r["expected_standard_pupil_percent"]), "high3": num(r["higher_standard_pupil_percent"])}, False)
        elif subject == "Reading, writing and maths":
            _put(out, s, "k2", year(r), {"met": num(r["expected_standard_pupil_percent"]), "high": num(r["higher_standard_pupil_percent"])}, earlier)
        elif subject in ("Reading", "Maths", "Writing"):
            k = subject.lower()
            _put(out, s, "k2", year(r), {k: num(r["average_scaled_score"]), k + "_p": num(r["progress_measure_score"])}, False)


def key_stage_4(raw, match, out):
    for r in rows(raw):
        if r["breakdown_topic"] != "Total":
            continue
        s, earlier = match(r)
        # Private schools often take International GCSEs, which these tables count as nothing, so their figures mislead
        if not s or s.get("private"):
            continue
        _put(out, s, "k4", year(r), {"a8": num(r["attainment8_average"]), "em5": num(r["engmath_95_percent"]), "em4": num(r["engmath_94_percent"]),
                                     "p8": num(r["progress8_average"]), "p8lo": num(r["progress8_lower_95_ci"]), "p8hi": num(r["progress8_upper_95_ci"]),
                                     "n": num(r["pupil_count"])}, earlier)


def _k5(r):
    text = lambda k: r[k] if r[k] not in ("z", "c", "u", "") else None
    return {"aps": num(r["aps_per_entry"]), "grade": text("aps_per_entry_grade"), "aab": num(r["aab_percent"]), "va": num(r["value_added"]),
            "band": text("progress_banding"), "n": num(r["aps_per_entry_student_count"])}


def key_stage_5(raw, match, out):
    for r in rows(raw):
        if r["disadvantage_status"] == "Total" and r["exam_cohort"] == "A level":
            s, earlier = match(r)
            if s:
                _put(out, s, "k5", year(r), _k5(r), earlier)


def averages(stage, raw):
    """{place: {year: figures}} for England and, where published, London. State-funded schools only."""
    out = {}
    for r in rows(raw):
        place = "England" if r["geographic_level"] == "National" else "London" if r["geographic_level"] == "Regional" and r["region_name"] == "London" else None
        if not place:
            continue
        if stage == "k2":
            if r["sex"] != "Total" or r["young_carer"] != "Total" or r["establishment_type_group"] != "All state funded":
                continue
            v = {"Reading, writing and maths": {"met": num(r["expected_standard_pupil_percent"]), "high": num(r["higher_standard_pupil_percent"])},
                 "Reading": {"reading": num(r["average_scaled_score"])}, "Maths": {"maths": num(r["average_scaled_score"])}}.get(r["subject"], {})
        elif stage == "k4":
            if r["establishment_type_group"] != "All state-funded":
                continue
            v = {"a8": num(r["attainment8_average"]), "em5": num(r["engmath_95_percent"]), "em4": num(r["engmath_94_percent"])}
        else:
            if r["establishment_type"] != "All state-funded schools and colleges" or r["disadvantage_status"] != "Total" or r["exam_cohort"] != "A level":
                continue
            v = _k5(r)
        out.setdefault(place, {}).setdefault(str(year(r)), {}).update({k: x for k, x in v.items() if x is not None})
    return {p: {y: v for y, v in ys.items() if v and int(y) >= 2022} for p, ys in out.items()}


# ---- Ofsted ------------------------------------------------------------------

def _day(v):
    try:
        return datetime.strptime(v, "%d/%m/%Y").date().isoformat()
    except (TypeError, ValueError):
        return None


def inspection(r):
    """The newest graded inspection, in whichever of Ofsted's two systems it was made, and any later ungraded visit."""
    out = {}
    if when := _day(r.get("Inspection start date")):
        out = {"when": when, "card": {name: r[col] for col, name in AREAS.items() if r.get(col) not in (None, "", "NULL", "Not applicable")}}
        safe, own = r.get("Safeguarding standards"), r.get("Does the latest full inspection relate to the URN of the current school?")
        out["safe"] = safe == "Met"
    else:
        kind = "OEIF graded" if "Inspection start date of latest OEIF graded inspection" in r else "OEIF standard"
        if when := _day(r.get(f"Inspection start date of latest {kind} inspection")):
            out = {"when": when, "old": {name: OLD_GRADES[r["Latest OEIF " + col]] for col, name in OLD_AREAS.items() if r.get("Latest OEIF " + col) in OLD_GRADES}}
            safe, own = r.get("Latest OEIF safeguarding is effective?"), r.get("Does the latest OEIF graded inspection relate to the URN of the current school?")
            if safe in ("Yes", "No"):
                out["safe"] = safe == "Yes"
    if out and own == "No":
        out["earlier"] = True
    visit = _day(r.get("Date of latest ungraded inspection"))
    if visit and visit > out.get("when", "") and r.get("Ungraded inspection overall outcome") not in (None, "", "NULL"):
        out["visit"] = {"when": visit, "outcome": r["Ungraded inspection overall outcome"].replace(" - S5 Next", "")}
        if r.get("Does the ungraded inspection relate to the URN of the current school?") == "No":
            out["visit"]["earlier"] = True
    if r.get("Most recent category of concern") in CONCERN:
        out["concern"] = CONCERN[r["Most recent category of concern"]]
    if r.get("Most recent standard inspection: Overall compliance with ISS") == "Did not meet all standards":
        out["standards"] = False
    return out


def inspections(raw, match, out):
    for r in rows(raw):
        if (s := match.urn.get(r["URN"])) and (got := inspection(r)):
            out.setdefault(str(s["urn"]), {})["ofsted"] = got


def add_last_grades(schools):
    """Where the current file has only an ungraded visit, which often says no more than "Standards maintained", adds the grade held before it."""
    last = json.loads(GRADES.read_text(encoding="utf-8"))["schools"]
    for s in schools:
        o, got = s.get("ofsted"), last.get(str(s["urn"]))
        if o and got and not o.get("card") and not o.get("old"):
            o["last"] = {"grade": got[0], "when": got[1]}


# ---- finding and fetching the files -------------------------------------------

def find_results(stage):
    """The ids of the newest files. Each release gives its files new ids, so these also show whether anything changed."""
    slug, main, avg = RESULTS[stage]
    page = sources.fetch(EES + "find-statistics/" + slug).decode("utf-8", "replace")
    release = re.search(rf"find-statistics/{slug}/([\w-]+)/explore", page)
    if not release:
        raise ValueError("the latest release was not found")
    page = sources.fetch(f"{EES}find-statistics/{slug}/{release[1]}/explore").decode("utf-8", "replace")
    data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)[1])
    ids = {}

    def walk(o):
        if isinstance(o, dict):
            if o.get("dataSetFileId"):
                ids[o.get("title") or o.get("name")] = o["dataSetFileId"]
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    return ids[main], ids[avg]


def find_ofsted(kind):
    slug, words = OFSTED[kind]
    best = None
    for a in json.loads(sources.fetch(GOV + slug))["details"]["attachments"]:
        title = a["title"]
        m = re.search(r"as at (\d+ \w+ \d{4})", title.split(words[:-6])[-1]) if words in title and a["url"].endswith(".csv") else None
        if m:
            for form in ("%d %B %Y", "%d %b %Y"):
                try:
                    day = datetime.strptime(m[1], form).date()
                except ValueError:
                    continue
                if not best or day > best[0]:
                    best = (day, a["url"])
    if not best:
        raise ValueError("the latest Ofsted file was not found")
    return best


def build(schools, old=None, say=lambda text: None, get=None):
    """Everything for these schools. Parts that have not changed, or cannot be fetched, are carried over from `old`."""
    get = get or (lambda url: sources.lines(url) if url.startswith(EES) else sources.fetch(url, 60, 100_000_000))
    old = old or {"files": {}, "averages": {}, "schools": {}, "ofsted": {}}
    match, new = Match(schools), {"as_of": date.today().isoformat(), "files": {}, "averages": {}, "ofsted": {}, "schools": {}}
    problems = []

    def carry(key):
        for urn, v in old["schools"].items():
            if key in v and urn in match.urn:
                new["schools"].setdefault(urn, {})[key] = v[key]

    for stage, read, name in (("k2", key_stage_2, "primary results"), ("k4", key_stage_4, "GCSE results"), ("k5", key_stage_5, "A-level results")):
        part = {}
        try:
            say(f"Checking {name}")
            main, avg = find_results(stage)
            if old["files"].get(stage) == main:
                raise LookupError
            say(f"Downloading {name}")
            read(get(f"{EES}data-catalogue/data-set/{main}/csv"), match, part)
            means = averages(stage, get(f"{EES}data-catalogue/data-set/{avg}/csv"))
            if len(part) < 100 or not means.get("England"):
                raise ValueError("the file did not look right")
            for urn, v in part.items():
                new["schools"].setdefault(urn, {}).update(v)
            new["files"][stage], new["averages"][stage] = main, means
        except Exception as e:
            if not isinstance(e, LookupError) or isinstance(e, (KeyError, IndexError)):
                problems.append(f"{name}: {str(e)[:80]}")
            carry(stage)
            new["files"][stage], new["averages"][stage] = old["files"].get(stage), old["averages"].get(stage, {})
    part, days = {}, {}
    try:
        say("Downloading Ofsted inspections")
        for kind in OFSTED:
            day, url = find_ofsted(kind)
            inspections(get(url), match, part)
            days[kind] = day.isoformat()
        if len(part) < 100:
            raise ValueError("the file did not look right")
        for urn, v in part.items():
            new["schools"].setdefault(urn, {}).update(v)
        new["ofsted"] = days
    except Exception as e:
        problems.append(f"Ofsted: {str(e)[:80]}")
        carry("ofsted")
        new["ofsted"] = old["ofsted"]
    return new, problems
