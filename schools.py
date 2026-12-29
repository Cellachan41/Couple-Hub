"""London schools from the official register, homes by postcode, and journey times from TfL."""
import csv
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import sources

SEED = Path(__file__).with_name("schools.json")
REGISTER = "https://ea-edubase-api-prod.azurewebsites.net/edubase/downloads/public/edubasealldata{:%Y%m%d}.csv"
TFL = "https://api.tfl.gov.uk/Journey/JourneyResults/{},{}/to/{},{}?"
TRANSIT = "bus,tube,dlr,overground,elizabeth-line,national-rail,tram,walking"
WALK_LIMIT_KM = 5          # beyond this a walking time is not worth asking for
NOT_SCHOOLS = {"Higher education institutions", "Miscellaneous", "Further education", "Special post 16 institution"}
BLANK = {"", "Not applicable", "Does not apply", "None", "Not recorded"}


# ---- where things are -------------------------------------------------------

# Websites the official register leaves out or has wrong
WEBSITES = {102942: "https://www.stpaulsschool.org.uk", 101367: "https://www.millhill.org.uk", 101369: "https://www.kingalfred.org.uk",
            101692: "https://www.bromleyhigh.gdst.net", 101842: "https://www.trinity-school.org"}


def to_latlon(e, n):
    """British National Grid to the latitude and longitude that web maps use (good to about 5 metres)."""
    a, b, f0 = 6377563.396, 6356256.909, 0.9996012717
    lat0, lon0, n0, e0 = math.radians(49), math.radians(-2), -100000, 400000
    e2, m_n = 1 - b * b / (a * a), (a - b) / (a + b)
    lat, m = lat0, 0
    while True:
        lat += (n - n0 - m) / (a * f0)
        d, s = lat - lat0, lat + lat0
        m = b * f0 * ((1 + m_n + 1.25 * m_n**2 + 1.25 * m_n**3) * d
                      - (3 * m_n + 3 * m_n**2 + 21 / 8 * m_n**3) * math.sin(d) * math.cos(s)
                      + (15 / 8 * m_n**2 + 15 / 8 * m_n**3) * math.sin(2 * d) * math.cos(2 * s)
                      - 35 / 24 * m_n**3 * math.sin(3 * d) * math.cos(3 * s))
        if abs(n - n0 - m) < 1e-5:
            break
    nu = a * f0 / math.sqrt(1 - e2 * math.sin(lat)**2)
    rho = a * f0 * (1 - e2) / (1 - e2 * math.sin(lat)**2)**1.5
    eta, t, sec, x = nu / rho - 1, math.tan(lat), 1 / math.cos(lat), e - e0
    phi = (lat - t / (2 * rho * nu) * x**2 + t / (24 * rho * nu**3) * (5 + 3 * t**2 + eta - 9 * t**2 * eta) * x**4
           - t / (720 * rho * nu**5) * (61 + 90 * t**2 + 45 * t**4) * x**6)
    lam = (lon0 + sec / nu * x - sec / (6 * nu**3) * (nu / rho + 2 * t**2) * x**3
           + sec / (120 * nu**5) * (5 + 28 * t**2 + 24 * t**4) * x**5)
    # shift from the 1936 datum to the GPS one
    v = a / math.sqrt(1 - e2 * math.sin(phi)**2)
    x1, y1, z1 = v * math.cos(phi) * math.cos(lam), v * math.cos(phi) * math.sin(lam), (1 - e2) * v * math.sin(phi)
    k, rx, ry, rz = 1 - 20.4894e-6, *(math.radians(r / 3600) for r in (0.1502, 0.2470, 0.8421))
    x2, y2, z2 = 446.448 + k * x1 - rz * y1 + ry * z1, -125.157 + rz * x1 + k * y1 - rx * z1, 542.060 - ry * x1 + rx * y1 + k * z1
    a2, b2 = 6378137.0, 6356752.3142
    q, p = 1 - b2 * b2 / (a2 * a2), math.hypot(x2, y2)
    out = math.atan2(z2, p * (1 - q))
    for _ in range(6):
        out = math.atan2(z2 + q * a2 / math.sqrt(1 - q * math.sin(out)**2) * math.sin(out), p)
    return round(math.degrees(out), 6), round(math.degrees(math.atan2(y2, x2)), 6)


def km(a, b):
    la, lb = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin((lb - la) / 2)**2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b["lon"] - a["lon"]) / 2)**2
    return 12742 * math.asin(math.sqrt(h))


def find_postcode(v):
    """{postcode, lat, lon, area} for a full UK postcode."""
    code = re.sub(r"\s+", "", str(v or "")).upper()
    if not re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}", code):
        raise ValueError("Enter a full postcode, such as N1 9GU")
    try:
        r = json.loads(sources.fetch("https://api.postcodes.io/postcodes/" + code))["result"]
    except urllib.error.HTTPError as e:
        raise ValueError(f"{v} was not found. Check the postcode" if e.code == 404 else "The postcode service is not answering. Try again soon")
    except OSError:
        raise ValueError("Could not look up the postcode. Check the internet connection")
    if r.get("latitude") is None:
        raise ValueError("That postcode has no location")
    return {"postcode": r["postcode"], "lat": r["latitude"], "lon": r["longitude"], "area": r.get("admin_district") or ""}


def find_place(v):
    """find_postcode(), or the centre of an area given by name or by the first half of a postcode."""
    words = re.sub(r"\s+", " ", str(v or "")).strip()
    if re.fullmatch(r"[A-Za-z]{1,2}\d[A-Za-z\d]?\s?\d[A-Za-z]{2}", words):
        return find_postcode(words)
    ask = lambda path, **q: json.loads(sources.fetch(f"https://api.postcodes.io/{path}?{urllib.parse.urlencode(q)}"))["result"] or []
    try:
        if re.fullmatch(r"[A-Za-z]{1,2}\d[A-Za-z\d]?", words):
            r = ask("outcodes/" + words.upper())
            name, lat, lon, codes = words.upper(), r["latitude"], r["longitude"], [words.upper()]
        else:
            want = words.lower()
            near = [p for p in ask("places", q=words, limit=100) if p.get("latitude") and 51.2 < p["latitude"] < 51.8 and -0.65 < p["longitude"] < 0.45]
            order = lambda p: (p["name_1"].lower() != want, not p["name_1"].lower().startswith(want), p["region"] != "London", p["local_type"] == "Suburban Area", len(p["name_1"]))
            if not near:
                raise ValueError(f"No area called {words} was found in or near London. Try a postcode instead")
            best = min(near, key=order)
            name, lat, lon, codes = best["name_1"], best["latitude"], best["longitude"], None
        around = ask("postcodes", lat=lat, lon=lon, radius=1000, limit=100)
    except urllib.error.HTTPError as e:
        raise ValueError(f"{words} was not found" if e.code == 404 else "The postcode service is not answering. Try again soon")
    except OSError:
        raise ValueError("Could not look up that area. Check the internet connection")
    if not around:
        raise ValueError(f"No postcodes were found around {words}. Try a postcode instead")
    if not codes:
        count = Counter(p["outcode"] for p in around)
        codes = [c for c, n in count.most_common(4) if n >= len(around) / 10]
    return {"name": name, "postcode": around[0]["postcode"], "lat": lat, "lon": lon, "area": around[0].get("admin_district") or "", "codes": codes}


# ---- the school register ----------------------------------------------------

def stages(lo, hi, sixth):
    """Which stages a school really covers. A prep to 13 is primary; a senior from 10 or 13 is secondary."""
    def years(a, b):
        return min(hi, b) - max(lo, a)
    return "".join(k for k, ok in (("n", lo < 4), ("p", years(4, 11) >= 3), ("s", years(11, 16) >= 3),
                                   ("x", hi >= 18 and (sixth or lo >= 16))) if ok)


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse(raw):
    out = []
    for r in csv.DictReader(io.StringIO(raw.decode("cp1252", "replace"))):
        kind = r["TypeOfEstablishment (name)"]
        if r["GOR (name)"] != "London" or not r["EstablishmentStatus (name)"].startswith("Open") or kind in NOT_SCHOOLS:
            continue
        if not _int(r["Easting"]) or not _int(r["Northing"]):
            continue
        lat, lon = to_latlon(int(r["Easting"]), int(r["Northing"]))
        lo, hi = _int(r["StatutoryLowAge"]), _int(r["StatutoryHighAge"])
        private = r["EstablishmentTypeGroup (name)"] == "Independent schools" or kind == "Other independent special school"
        special = bool(re.search(r"special|alternative provision|pupil referral", kind, re.I))
        sixth = r["OfficialSixthForm (name)"] == "Has a sixth form"
        faith, web = r["ReligiousCharacter (name)"], r["SchoolWebsite"].strip()
        if web and not re.match(r"https?://", web, re.I):
            web = "https://" + web
        s = {"urn": _int(r["URN"]), "lae": r["LA (code)"] + r["EstablishmentNumber"], "name": r["EstablishmentName"], "kind": kind, "private": private, "special": special,
             "lo": lo, "hi": hi, "stages": stages(lo or 0, hi or 0, sixth or private) if hi else "",
             "sex": {"Girls": "girls", "Boys": "boys"}.get(r["Gender (name)"], "mixed"),
             "faith": "" if faith in BLANK else faith, "selective": r["AdmissionsPolicy (name)"] == "Selective",
             "boarding": r["Boarders (name)"] == "Boarding school", "pupils": _int(r["NumberOfPupils"]), "places": _int(r["SchoolCapacity"]),
             "fsm": None if private or not r["PercentageFSM"] else float(r["PercentageFSM"]), "borough": r["LA (name)"],
             "address": ", ".join(x for x in (r["Street"], r["Town"]) if x), "postcode": r["Postcode"], "web": web,
             "inspector": "ISI" if r["InspectorateName (name)"] == "ISI" else "Ofsted", "closing": "close" in r["EstablishmentStatus (name)"],
             "lat": lat, "lon": lon}
        out.append({k: v for k, v in s.items() if v not in (None, "", False)})
    if len(out) < 1500:
        raise ValueError("The school register did not look right, so the old list was kept")
    return sorted(out, key=lambda s: s["name"])


def download(today=None):
    """The register is published daily. If today's file is not ready, use a recent one."""
    today, err = today or date.today(), None
    for back in range(5):
        day = today - timedelta(days=back)
        try:
            return {"as_of": day.isoformat(), "schools": parse(sources.fetch(REGISTER.format(day), 180, 150_000_000))}
        except (urllib.error.HTTPError, KeyError) as e:
            err = e
    raise ValueError(f"The school register could not be downloaded ({err})")


# ---- journeys ----------------------------------------------------------------

def school_day(today=None):
    """A Tuesday at least a week away, so times are for a normal working day."""
    d = (today or date.today()) + timedelta(days=7)
    return d + timedelta(days=(1 - d.weekday()) % 7)


def _quickest(a, b, mode):
    url = (TFL.format(a["lat"], a["lon"], b["lat"], b["lon"])
           + f"date={school_day():%Y%m%d}&time=0830&timeIs=Arriving&mode={mode}")
    for wait in (5, 20, 40, None):
        try:
            found = json.loads(sources.fetch(url)).get("journeys") or []
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:       # TfL's way of saying there is no such journey
                return None
            if e.code != 429 or wait is None:
                raise
            time.sleep(wait)        # without a key TfL allows about 50 questions a minute
    if not found:
        return None
    j = min(found, key=lambda j: j["duration"])
    legs = []
    for leg in j["legs"]:
        name = next((o["name"] for o in leg.get("routeOptions") or [] if o.get("name")), "") or leg["mode"]["name"].replace("-", " ")
        legs.append(f"walk {leg['duration']} min" if leg["mode"]["name"] == "walking" else
                    f"bus {name}" if leg["mode"]["name"] == "bus" and name != "bus" else name)
    return {"min": j["duration"], "how": ", ".join(legs), "changes": max(0, sum(not x.startswith("walk ") for x in legs) - 1)}


def journey(home, school):
    transit = _quickest(home, school, TRANSIT)
    walk = _quickest(home, school, "walking") if km(home, school) <= WALK_LIMIT_KM else None
    return {"transit": transit, "walk": walk and walk["min"], "at": date.today().isoformat()}
