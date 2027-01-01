"""Scoring and FSCS cover. Pure functions: no network, no database.

All the judgement calls in the app live here, so they are easy to find and change.
"""
import re
import calendar
from datetime import date

FSCS_LIMIT = 120_000          # per person, per banking licence (since 1 Dec 2025)
THB_LIMIT = 1_400_000         # temporary high balance, per person, per life event
THB_MONTHS = 6

WEIGHTS = {"rating": 40, "cet1": 20, "leverage": 15, "lcr": 15, "nsfr": 10}
METRIC_NAMES = {
    "rating": "Credit ratings", "cet1": "Capital (CET1 ratio)", "leverage": "Leverage ratio",
    "lcr": "Short-term liquidity (LCR)", "nsfr": "Stable funding (NSFR)",
}
# Each metric is turned into 1-10 by drawing straight lines between these points.
SCALES = {
    "cet1": [(4.5, 1), (8, 3), (11, 5), (13, 6.5), (15, 7.5), (18, 9), (22, 10)],
    "leverage": [(3, 1), (3.25, 2), (4, 4.5), (5, 6.5), (6, 8), (8, 10)],
    "lcr": [(100, 2), (120, 5), (140, 7), (160, 8), (200, 10)],
    "nsfr": [(100, 2), (110, 5), (120, 6.5), (135, 8), (150, 10)],
}
GRADES = {
    "AAA": 10, "AA+": 9.7, "AA": 9.4, "AA-": 9, "A+": 8.5, "A": 8, "A-": 7.5,
    "BBB+": 6.8, "BBB": 6.2, "BBB-": 5.5, "BB+": 4.6, "BB": 4, "BB-": 3.5,
    "B+": 3, "B": 2.5, "B-": 2, "CCC+": 1.7, "CCC": 1.5, "CCC-": 1.3, "CC": 1.2, "C": 1, "D": 1,
}
MOODYS = dict(zip(
    ["AAA", "AA1", "AA2", "AA3", "A1", "A2", "A3", "BAA1", "BAA2", "BAA3", "BA1", "BA2", "BA3",
     "B1", "B2", "B3", "CAA1", "CAA2", "CAA3", "CA", "C"], GRADES))
UNRATED_POINTS = 4.0          # no agency covers it: a small mark down, not a fail
UNRATED_CEILING = 6.5         # and strong ratios alone cannot lift it above this
RATING_HEADROOM = 1.0         # ratios move a rated bank at most 1 point either way from its credit rating
WARNING_LEVEL = 3.0           # ...but if any ratio scores below this, there is no floor
RATING_ONLY_CUT = 0.5         # taken off a bank scored on its credit rating alone, with no ratios to back it up
UNKNOWN_SCORE = 4.0           # used in portfolio sums when a bank has too little data to score
FSCS_POINTS = 9.5             # money inside the FSCS limit, normally repaid within 7 working days
THB_POINTS = 8.5              # temporary cover needs evidence and can take about 3 months
CONCENTRATION = 3.0           # points lost if ALL your money sat uncovered at one bank


def clean_grade(grade):
    g = str(grade or "").strip().replace("−", "-").upper().split(" ")[0]
    g = re.sub(r"^([ABC]+)(MMF|-MF|M)$", r"\1", g)  # money market fund grades: AAAmmf, Aaa-mf, AAAm
    return MOODYS.get(g) or (g if g in GRADES else None)


def interpolate(points, x):
    if x <= points[0][0]:
        return float(points[0][1])
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(points[-1][1])


def band(score):
    if score is None:
        return "Not enough data"
    return ("Very strong" if score >= 8.5 else "Strong" if score >= 7 else "Sound" if score >= 5.5
            else "Weaker" if score >= 4 else "Weak")


def score_bank(facts):
    """facts: {ratings: {agency: grade}, unrated: bool, cet1, leverage, lcr, nsfr, type}"""
    parts = {}
    grades = [GRADES[g] for g in (clean_grade(v) for v in (facts.get("ratings") or {}).values()) if g]
    rated = bool(grades)
    if rated:
        parts["rating"] = sum(grades) / len(grades)
    elif facts.get("unrated"):
        parts["rating"] = UNRATED_POINTS
    for key, scale in SCALES.items():
        if facts.get(key) is not None:
            parts[key] = interpolate(scale, float(facts[key]))

    # Funds, bonds and the Treasury have no KM1 table: the credit rating is the whole score.
    rating_only = facts.get("type") in ("treasury", "mmf", "bond", "other")
    if rating_only:
        parts = {"rating": parts["rating"]} if rated else {}
    weights = {"rating": 100} if rating_only else WEIGHTS
    have = sum(weights[k] for k in parts)
    result = {"parts": {k: round(v, 1) for k, v in parts.items()}, "weights": weights,
              "confidence": have, "cut": None, "ceiling": None, "floor": None, "score": None}
    ratios = [k for k in parts if k != "rating"]
    # A score needs a real rating, or an "unrated" finding backed by at least two ratios.
    if not have or (not rated and len(ratios) < 2):
        result["band"] = band(None)
        return result
    raw = sum(parts[k] * weights[k] for k in parts) / have
    ceiling = 10 if rating_only else parts["rating"] + RATING_HEADROOM if rated else UNRATED_CEILING
    if raw > ceiling:
        result["ceiling"] = round(ceiling, 1)
    # Agencies already weigh size and support, which ratios miss, so a big bank's thinner ratios
    # should not sink it. A ratio near its legal minimum is different: that may be news.
    floor = 1.0
    if rated and not rating_only and min((parts[k] for k in ratios), default=10) >= WARNING_LEVEL:
        floor = parts["rating"] - RATING_HEADROOM
    if raw < floor:
        result["floor"] = round(floor, 1)
    if not rating_only and not ratios:
        result["cut"] = RATING_ONLY_CUT
        raw, floor = raw - RATING_ONLY_CUT, 1.0
    result["score"] = round(max(1, floor, min(10, raw, ceiling)), 1)
    result["band"] = band(result["score"])
    return result


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def to_date(v):
    try:
        return date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def thb_end(h):
    start = to_date(h.get("thb_start"))
    return add_months(start, THB_MONTHS) if h.get("thb") and start else None


def licence_of(bank_id, mergers, on):
    """The licence a bank's deposits count under on a given day, after any transfers."""
    seen = set()
    while bank_id not in seen:
        seen.add(bank_id)
        for m in mergers:
            if m["from"] == bank_id and to_date(m["date"]) and to_date(m["date"]) <= on:
                bank_id = m["into"]
                break
    return bank_id


def assess(holdings, banks, scores, mergers, on=None):
    """Work out cover for each person at each licence, then rate the whole pot.

    Joint accounts are split 50/50, as the FSCS does. Each person's share is added
    to anything else they hold under the same licence before the limit is applied.
    """
    on = on or date.today()
    shares = []  # one row per person per holding
    for h in holdings:
        amount = max(0.0, float(h.get("amount") or 0))
        bank = banks.get(h["bank_id"], {})
        owners = ["a", "b"] if h.get("owner") == "joint" else [h.get("owner") or "a"]
        end = thb_end(h)
        start = to_date(h.get("thb_start"))
        thb_total = 0.0
        if end and start <= on < end:
            thb_total = min(amount, float(h["thb_amount"]) if h.get("thb_amount") else amount)
        for o in owners:
            shares.append({"h": h["id"], "owner": o, "amount": amount / len(owners),
                           "thb": thb_total / len(owners), "bank_id": h["bank_id"],
                           "licence": licence_of(h["bank_id"], mergers, on),
                           "kind": bank.get("type", "bank")})

    pots = {}
    for s in shares:
        pots.setdefault((s["owner"], s["licence"], s["kind"] if s["kind"] in
                         ("treasury", "mmf", "bond", "other") else "deposit"), []).append(s)

    per_holding = {h["id"]: {"fscs": 0.0, "thb": 0.0, "treasury": 0.0, "exposed": 0.0,
                            "licence": licence_of(h["bank_id"], mergers, on)} for h in holdings}
    people = {}
    for (owner, licence, kind), rows in pots.items():
        total = sum(r["amount"] for r in rows)
        cover = {"fscs": 0.0, "thb": 0.0, "treasury": 0.0}
        if kind == "treasury":
            cover["treasury"] = total
        elif kind == "deposit":
            cover["fscs"] = min(total, FSCS_LIMIT)
            cover["thb"] = min(total - cover["fscs"], THB_LIMIT, sum(r["thb"] for r in rows))
        exposed = total - sum(cover.values())
        people.setdefault(owner, []).append({
            "licence": licence, "kind": kind, "total": total, **cover, "exposed": exposed,
            "room": max(0.0, FSCS_LIMIT - total) if kind == "deposit" else None})
        if total:
            for r in rows:
                out = per_holding[r["h"]]
                f = r["amount"] / total
                for k in cover:
                    out[k] += cover[k] * f
                out["exposed"] += exposed * f

    grand = sum(max(0.0, float(h.get("amount") or 0)) for h in holdings)
    exposed_by_licence, total_by_licence = {}, {}
    for h in holdings:
        lic = licence_of(h["bank_id"], mergers, on)
        exposed_by_licence[lic] = exposed_by_licence.get(lic, 0) + per_holding[h["id"]]["exposed"]
        total_by_licence[lic] = total_by_licence.get(lic, 0) + max(0.0, float(h.get("amount") or 0))

    points = strength = 0.0
    unscored = set()
    for h in holdings:
        amount = max(0.0, float(h.get("amount") or 0))
        c = per_holding[h["id"]]
        s = scores.get(h["bank_id"])
        if s is None:
            unscored.add(h["bank_id"])
            s = UNKNOWN_SCORE
        lic = licence_of(h["bank_id"], mergers, on)
        exposed_score = max(1.0, s - CONCENTRATION * (exposed_by_licence[lic] / grand if grand else 0))
        c["risk"] = round((c["fscs"] * FSCS_POINTS + c["thb"] * THB_POINTS + c["treasury"] * s
                           + c["exposed"] * exposed_score) / amount, 1) if amount else None
        points += (c["risk"] or 0) * amount
        strength += s * amount
    cover = {k: sum(c[k] for c in per_holding.values()) for k in ("fscs", "thb", "treasury", "exposed")}
    biggest = max(exposed_by_licence.items(), key=lambda x: x[1], default=(None, 0))
    total_score = round(points / grand, 1) if grand else None
    return {
        "date": on.isoformat(), "total": grand, "cover": cover, "score": total_score,
        "band": band(total_score) if grand else "Nothing allocated yet",
        "bank_strength": round(strength / grand, 1) if grand else None,
        "holdings": per_holding, "people": people, "unscored": sorted(unscored),
        "biggest_loss": {"licence": biggest[0], "amount": biggest[1]} if biggest[1] > 0.5 else None,
        "licences": total_by_licence,
    }


def outlook(holdings, banks, scores, mergers, names, today=None):
    """Dates ahead when cover changes: temporary cover ending, or licences merging."""
    today = today or date.today()
    events = {}
    used = {h["bank_id"] for h in holdings if float(h.get("amount") or 0) > 0}
    for h in holdings:
        end = thb_end(h)
        if end and end > today:
            events.setdefault(end, []).append(f"Temporary cover ends on {names.get(h['bank_id'], h['bank_id'])}")
    for m in mergers:
        d = to_date(m["date"])
        if d and d > today and used & {m["from"], m["into"]}:
            word = "joins" if m["status"] == "confirmed" else "is expected to join"
            events.setdefault(d, []).append(
                f"{names.get(m['from'])} {word} {names.get(m['into'])}: one FSCS limit across both")
    out, before = [], assess(holdings, banks, scores, mergers, today)["cover"]["exposed"]
    for d in sorted(events):
        after = assess(holdings, banks, scores, mergers, d)["cover"]["exposed"]
        out.append({"date": d.isoformat(), "reasons": events[d], "exposed": after, "change": after - before})
        before = after
    return out


def spread(total, targets, banks, holdings, mergers, on=None):
    """Share `total` across chosen accounts, filling FSCS room evenly and never exceeding it.

    targets: [{bank_id, owner}]. Existing holdings use up room first.
    Returns the amounts and whatever could not be placed inside the limits.
    """
    on = on or date.today()
    used = {}
    for h in holdings:
        owners = ["a", "b"] if h["owner"] == "joint" else [h["owner"]]
        for o in owners:
            k = (o, licence_of(h["bank_id"], mergers, on))
            used[k] = used.get(k, 0) + float(h.get("amount") or 0) / len(owners)
    amounts = [0.0] * len(targets)
    left = float(total)
    live = set(range(len(targets)))

    def room(i):
        t = targets[i]
        if banks[t["bank_id"]]["type"] == "treasury":
            return float("inf")
        if banks[t["bank_id"]]["type"] in ("mmf", "bond", "other"):
            return 0.0
        lic = licence_of(t["bank_id"], mergers, on)
        r = [max(0.0, FSCS_LIMIT - used.get((o, lic), 0)) for o in (["a", "b"] if t["owner"] == "joint" else [t["owner"]])]
        return min(r) * len(r)

    while left > 0.5 and live:
        portion = left / len(live)
        for i in sorted(live):
            t = targets[i]
            add = min(portion, room(i), left)
            if add < 0.01:
                live.discard(i)
                continue
            amounts[i] += add
            left -= add
            owners = ["a", "b"] if t["owner"] == "joint" else [t["owner"]]
            for o in owners:
                k = (o, licence_of(t["bank_id"], mergers, on))
                used[k] = used.get(k, 0) + add / len(owners)
    return [round(a, 2) for a in amounts], round(max(0.0, left), 2)
