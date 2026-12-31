"""A 1 to 10 rating for each school, from its place among London schools on each published measure.

5.5 is the middle London school and 9 beats about nine in ten. This file gives each factor its own mark; the screen
combines them using the weights the couple choose. Only published figures count, and anything missing is left out.
"""
import re
from bisect import bisect_left, bisect_right

YEARS = 3            # results are averaged over the latest three years held, so one unusual year matters less
SMALL = 10           # results from fewer pupils than this are ignored
# Outstanding was the top grade until Ofsted changed its system. London schools regraded since average about 8.5 on the new grades,
# so it sits between Strong standard and Exceptional
GRADES = {"Outstanding": 9, "Good": 6.5, "Requires improvement": 3, "Inadequate": 1,
          "Exceptional": 10, "Strong standard": 8.5, "Expected standard": 6.5, "Needs attention": 3, "Urgent improvement": 1}


def _mean(years, key, times=1):
    """(average over the latest years, those years) for one figure, or None."""
    got = sorted((y, v[key] * times) for y, v in years.items() if v.get(key) is not None and v.get("n", SMALL) >= SMALL)[-YEARS:]
    return (sum(v for _, v in got) / len(got), [y for y, _ in got]) if got else None


def _alevel_years(s):
    """Average points per A level by year. ISC figures fill years the government has not published, and add the IB."""
    out = {y: {"aps": v["aps"], "n": v.get("n") or SMALL} for y, v in s.get("k5", {}).get("years", {}).items() if v.get("aps") is not None}
    own, ib = s.get("isc", {}).get("alevel", {}), s.get("isc", {}).get("ib", {})
    for y in {*own, *ib}:
        a, b = own.get(y, {}), ib.get(y, {})
        if b.get("aps") is not None:
            parts = [x for x in (a, b) if x.get("aps") is not None]
            total = sum(x["entries"] for x in parts)
            out[y] = {"aps": sum(x["aps"] * x["entries"] for x in parts) / total, "n": sum(x["n"] for x in parts)}
        elif y not in out and a.get("aps") is not None:
            out[y] = {"aps": a["aps"], "n": a["n"]}
    return out


def _figures(s):
    """{measure: (value, years)} for one school."""
    k2, k4, k5 = (s.get(k, {}).get("years", {}) for k in ("k2", "k4", "k5"))
    got = {}
    three = sorted(y for y, v in k2.items() if v.get("avg3") is not None)
    if three:
        got["primary"] = (k2[three[-1]]["avg3"], [three[-1]])
    else:
        got["primary"] = _mean(k2, "met")
    # Average GCSE grade: Attainment 8 counts ten slots, so a tenth of it is comparable with the ISC's points per entry
    got["gcse"] = _mean(s.get("isc", {}).get("gcse", {}), "pts") if s.get("private") else _mean(k4, "a8", 0.1)
    got["alevel"] = _mean(_alevel_years(s), "aps")
    got["va"] = _mean(k5, "va")
    got["p8"] = None if s.get("private") else _mean(k4, "p8")
    return {k: v for k, v in got.items() if v}


def inspection(s):
    """(mark, words) from the latest Ofsted grades, or None. ISI reports give no grades to use."""
    o = s.get("ofsted") or {}
    grades = o.get("card") or o.get("old") or {}
    if "Overall" in grades:
        grades = {"Overall": grades["Overall"]}
    marks, when = [GRADES[g] for g in grades.values() if g in GRADES], o.get("when") or ""
    visit = o.get("visit") or {}
    if not marks and (kept := re.search(r"remains (Good|Outstanding)", visit.get("outcome", ""))):    # an ungraded visit that confirmed the grade
        marks, when = [GRADES[kept[1]]], visit.get("when", "")
    if not marks and (last := o.get("last")):                   # an ungraded visit that said nothing about the grade
        mark, why = GRADES[last["grade"]], f"Graded {last['grade']} in {last['when'][:4]}, before a visit that gave no new grade"
    elif not marks:
        return None
    else:
        mark, why = sum(marks) / len(marks), "Ofsted grades from " + when[:4]
    if o.get("concern") or o.get("safe") is False or o.get("standards") is False:
        mark = min(mark, 2)
    return round(mark, 1), why


def _span(years):
    return years[0] if len(years) == 1 else f"{years[0]} to {years[-1]}"


def add(schools):
    """Gives every mainstream school a "parts" list of {k, mark, why}; mark is None where a factor applies but is not published."""
    main = [s for s in schools if not s.get("special")]
    figures = {s["urn"]: _figures(s) for s in main}
    spread = {}
    for f in figures.values():
        for k, (v, _) in f.items():
            spread.setdefault(k, []).append(v)
    for v in spread.values():
        v.sort()

    def mark(k, v):
        line = spread[k]
        return 1 + 9 * (bisect_left(line, v) + bisect_right(line, v)) / 2 / len(line)

    for s in main:
        f, parts, st = figures[s["urn"]], [], s.get("stages", "")
        def put(k, applies, got):
            if got:
                parts.append({"k": k, "mark": round(got[0], 1), "why": got[1]})
            elif applies:
                parts.append({"k": k, "mark": None, "why": "Not published"})
        one = lambda k, words: (mark(k, f[k][0]), words.format(f[k][0]) + ", " + _span(f[k][1])) if k in f else None
        put("primary", "p" in st and not s.get("private"), one("primary", "{:.0f}% met the expected standard at 11"))
        put("gcse", "s" in st, one("gcse", "Average grade {:.1f}"))
        put("alevel", "x" in st, one("alevel", "{:.1f} points an A level"))
        gains = [(one(k, w)) for k, w in (("p8", "Progress 8 of {:+.2f}"), ("va", "A levels {:+.2f} of a grade")) if k in f]
        put("progress", "s" in st or "x" in st, (sum(g[0] for g in gains) / len(gains), "; ".join(g[1] for g in gains)) if gains else None)
        put("inspection", s.get("inspector") != "ISI", inspection(s))
        s["parts"] = parts
