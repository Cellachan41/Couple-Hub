"""Couple Hub: where your deposit sits, how safe it is, and what happens when.

Run with start.bat, or: python app.py [--port 8480] [--no-browser]
"""
import argparse
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import mimetypes
import os
import re
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import engine
import fees
import isc
import missing
import performance
import ratings
import savings
import schools
import shortcut
import sources
import updater
from store import CATALOGUE, Store

HERE = Path(__file__).resolve().parent
MAPS = "https://tiles.openfreemap.org"      # the only other site the screens may talk to
RESTART = 42            # run.py starts the app again when it exits with this code
STATUSES = ("considering", "booked", "visited", "applying", "out")
# School ratings: how much each published factor counts, then the couple's own marks. Fees and journeys are shown but never rated.
WEIGHTS = {"progress": 30, "alevel": 20, "gcse": 20, "primary": 40, "inspection": 40, "visit": 25, "press": 10}
PRESS = ("Sunday Times Parent Power", "Telegraph", "Good Schools Guide", "Tatler", "Talk Education", "Muddy Stilettos", "Other")
MAX_BODY = 60_000_000
METRICS = ("cet1", "leverage", "lcr", "nsfr")
TYPES = {"bank", "society", "treasury", "mmf", "bond", "other"}
DEFAULTS = {"name_a": "Partner 1", "name_b": "Partner 2", "pot": 0, "every_days": 7, "schools_days": 30,
            "sharing": False, "repo": "", "branch": "main"}

mimetypes.add_type("text/javascript", ".mjs")   # Windows does not know this one
mimetypes.add_type("text/javascript", ".js")

logging.getLogger("pypdf").setLevel(logging.CRITICAL)


class Bad(ValueError):
    """A problem to show to the user as it stands."""


# ---- cleaning input ---------------------------------------------------------

def text(v, limit=200):
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(v or "")).strip()[:limit]


def number(v, lo=0, hi=1e9, name="Amount", blank=None):
    if v in (None, ""):
        return blank
    try:
        n = float(str(v).replace(",", "").replace("£", "").strip())
    except ValueError:
        raise Bad(f"{name} must be a number")
    if not lo <= n <= hi:  # also rejects nan
        raise Bad(f"{name} must be between {lo:g} and {hi:,.0f}")
    return n


def day(v, name="Date", required=False):
    if not v:
        if required:
            raise Bad(f"{name} is needed")
        return None
    d = engine.to_date(v)
    if not d:
        raise Bad(f"{name} is not a valid date")
    if not 2000 <= d.year <= 2100:
        raise Bad(f"Check the year in {name[0].lower() + name[1:]}: {d.year} does not look right")
    return d.isoformat()


def web_link(v):
    v = text(v, 500)
    if v and not re.match(r"https?://[^\s]+$", v):
        raise Bad("Links must start with http:// or https://")
    return v


def choice(v, allowed, default):
    return v if v in allowed else default


def web(v):
    v = text(v, 600)
    if v and not v.lower().startswith(("https://", "http://")):
        raise Bad("Links must start with https://")
    return v


# ---- the app ----------------------------------------------------------------

class App:
    def __init__(self, folder):
        self.store = Store(folder)
        cat = json.loads(CATALOGUE.read_text(encoding="utf-8"))
        self.catalogue, self.mergers = cat["banks"], cat["mergers"]
        self.refreshing, self.journeying, self.listing, self.school_lock, self.rate_lock = (threading.Lock() for _ in range(5))
        self.seed_rates = savings.seed()
        self._schools, self._by_urn, self.homes_busy, self.homes_error = None, {}, None, None
        self.progress = None
        self.restart = threading.Event()

    def settings(self):
        return {**DEFAULTS, **self.store.get("settings", {})}

    # ---- banks: shipped catalogue + fetched figures + your own entries

    def banks(self, hidden=False):
        facts, out = self.store.facts(), {}
        own = [{"id": f"own-{c['id']}", "own": c["id"], "brands": [], **{k: c[k] for k in ("name", "type")},
                "legal": c["name"], "seed": {}} for c in self.store.items("bank")]
        for b in [*self.catalogue, *own]:
            seed, live = b.get("seed", {}), facts.get(b["id"], {})
            pick = {}
            for kind in ("ratings", "metrics", "market"):
                s, l = seed.get(kind), live.get(kind)
                newer = l and (l["manual"] or not s or (l.get("as_of") or "") >= (s.get("as_of") or ""))
                pick[kind] = l if newer else s
            out[b["id"]] = {**{k: v for k, v in b.items() if k not in ("seed", "pillar3")}, **pick,
                            "auto_report": bool(b.get("pillar3"))}
            s, l = seed.get("metrics"), live.get("metrics")
            if s and l and l["manual"] and (s.get("as_of") or "") > (l.get("as_of") or ""):
                out[b["id"]]["newer"] = s["as_of"]      # yours stay until you say otherwise
        for b in out.values():
            if b.get("metrics_note") and b["metrics"]:
                b["metrics"] = {**b["metrics"], "note": b["metrics_note"]}
            source = out.get(b.get("metrics_from") or "")
            if source and not b["metrics"] and source["metrics"]:
                b["metrics"] = {**source["metrics"], "note": f"Group figures from {source['name']}, its owner."}
            source = out.get(b.get("liquidity_from") or "")
            if source and source["metrics"] and b["metrics"]:
                missing = {k: source["metrics"][k] for k in ("lcr", "nsfr") if k not in b["metrics"] and k in source["metrics"]}
                if missing:
                    b["metrics"] = {**b["metrics"], **missing,
                                    "note": f"Liquidity is managed and reported for the group, so LCR and NSFR come from "
                                            f"{source['name'].split(' (')[0]}'s report."}
            r, m = b["ratings"] or {}, b["metrics"] or {}
            b["result"] = engine.score_bank({"type": b["type"], "ratings": r.get("ratings"),
                                             "unrated": r.get("unrated"), **{k: m.get(k) for k in METRICS}})
        return out if hidden else {k: v for k, v in out.items() if not v.get("hidden")}

    def state(self, local):
        banks = self.banks()
        scores = {k: b["result"]["score"] for k, b in banks.items()}
        names = {k: b["name"] for k, b in banks.items()}
        holdings = self.store.items("holding")
        s = self.settings()
        ahead = engine.outlook(holdings, banks, scores, self.mergers, names)
        history = self.store.score_history()
        for k, b in banks.items():
            b["history"] = history.get(k, [])[-24:]
        used = {h["bank_id"] for h in holdings}
        return {
            "rev": self.store.rev, "today": date.today().isoformat(), "version": updater.version(), "local": local,
            "settings": s, "has_pin": bool(self.store.get("pin")), "addresses": self.addresses() if s["sharing"] else [],
            "banks": banks, "holdings": holdings, "todos": self.store.items("todo"), "events": self.store.items("event"),
            "auto_events": self.auto_events(holdings, names, ahead),
            "assessment": engine.assess(holdings, banks, scores, self.mergers), "outlook": ahead,
            "mergers": [m for m in self.mergers if m["date"] >= date.today().isoformat()],
            "news": [n for n in self.store.get("news", []) if set(n["banks"]) & used][:8],
            "changes": self.store.get("changes", []), "refresh": self.store.get("refresh"), "progress": self.progress,
            "homes": self.homes(), "savings": self.savings(holdings, banks),
            "windows": sys.platform == "win32",
            "rules": {"limit": engine.FSCS_LIMIT, "thb": engine.THB_LIMIT, "weights": engine.WEIGHTS,
                      "names": engine.METRIC_NAMES, "scales": engine.SCALES, "unrated": engine.UNRATED_POINTS,
                      "ceiling": engine.UNRATED_CEILING, "cut": engine.RATING_ONLY_CUT, "fscs_points": engine.FSCS_POINTS,
                      "thb_points": engine.THB_POINTS, "concentration": engine.CONCENTRATION},
        }

    def auto_events(self, holdings, names, ahead):
        out = []
        for h in holdings:
            label = names.get(h["bank_id"], "account")
            if h.get("maturity"):
                out.append({"date": h["maturity"], "title": f"{label}: fixed term ends", "type": "money"})
            end = engine.thb_end(h)
            if end:
                out.append({"date": (end - timedelta(days=30)).isoformat(), "type": "warning",
                            "title": f"{label}: 30 days left of temporary FSCS cover"})
                out.append({"date": end.isoformat(), "title": f"{label}: temporary FSCS cover ends", "type": "warning"})
        for m in self.mergers:
            if {m["from"], m["into"]} & {h["bank_id"] for h in holdings}:
                verb = "joins" if m["status"] == "confirmed" else "expected to join"
                out.append({"date": m["date"], "type": "warning", "notes": m["note"],
                            "title": f"{names[m['from']]} {verb} {names[m['into']]}: one FSCS limit"})
        return out

    # ---- pulling fresh data

    def refresh(self):
        """Pull every source. One bank failing never stops the rest."""
        if not self.refreshing.acquire(blocking=False):
            return
        try:
            self.progress = {"done": 0, "total": 1, "step": "Credit ratings"}
            before = {k: b["result"]["score"] for k, b in self.banks().items()}
            results, facts = [], self.store.facts()

            def manual(bank_id, kind):
                return facts.get(bank_id, {}).get(kind, {}).get("manual")

            def note(name, ok, detail):
                results.append({"name": name, "ok": ok, "detail": detail})

            try:
                feed = sources.get_ratings()
                n = 0
                for b in self.catalogue:
                    r = feed.get(b.get("frn") or "-")
                    if r and (r["ratings"] or r["unrated"]) and not manual(b["id"], "ratings"):
                        self.store.set_fact(b["id"], "ratings", r)
                        n += 1
                note("Credit ratings", True, f"{n} banks updated")
            except Exception as e:
                note("Credit ratings", False, str(e))

            todo = [b for b in self.catalogue if b.get("pillar3")]
            tickers = sorted({b["ticker"] for b in self.catalogue if b.get("ticker")})
            self.progress = {"done": 0, "total": len(todo) + len(tickers), "step": "Bank reports"}
            groups = {}
            for b in todo:  # OSB's two banks share one report: fetch it once
                groups.setdefault(json.dumps(b["pillar3"], sort_keys=True), []).append(b)

            def report(banks_):
                b = banks_[0]
                try:
                    if manual(b["id"], "metrics"):
                        return banks_, True, "Kept the figures you entered"
                    have = facts.get(b["id"], {}).get("metrics") or b.get("seed", {}).get("metrics") or {}
                    got = sources.get_pillar3(b["pillar3"], have.get("source"))
                    if not got:
                        return banks_, True, "Already on the latest report"
                    if (got.get("as_of") or "") < (have.get("as_of") or ""):
                        return banks_, True, "Already on the latest report"
                    for x in banks_:
                        self.store.set_fact(x["id"], "metrics", got)
                    return banks_, True, f"New figures, dated {got.get('as_of') or 'unknown'}"
                except ImportError:
                    return banks_, False, "PDF reader not installed: close the app and run start.bat while online"
                except Exception as e:
                    return banks_, False, str(e)[:200]

            def price(t):
                try:
                    return t, sources.get_market(t), None
                except Exception as e:
                    return t, None, str(e)[:120]

            with ThreadPoolExecutor(6) as pool:
                jobs = pool.map(report, groups.values())
                prices = pool.map(price, tickers)
                for banks_, ok, detail in jobs:
                    self.progress["done"] += len(banks_)
                    for x in banks_:
                        note(x["name"], ok, detail)
                self.progress["step"] = "Share prices"
                failed = []
                for t, got, err in prices:
                    self.progress["done"] += 1
                    if err:
                        failed.append(t)
                        continue
                    for b in self.catalogue:
                        if b.get("ticker") == t:
                            self.store.set_fact(b["id"], "market", {**got, "as_of": date.today().isoformat()})
            note("Share prices (Yahoo Finance)", not failed, f"No price for {', '.join(failed)}" if failed else f"{len(tickers)} prices updated")
            self.progress["step"] = "Regulator news"
            try:
                fresh = sources.match_news(sources.get_news(), self.catalogue)
                old = {n["link"]: n for n in self.store.get("news", [])}
                old.update({n["link"]: n for n in fresh if n["banks"]})
                self.store.set("news", sorted(old.values(), key=lambda n: n["date"], reverse=True)[:200])
                note("Regulator news", True, f"{len(fresh)} items checked")
            except Exception as e:
                note("Regulator news", False, str(e)[:200])

            self.progress["step"] = "Savings rates"
            try:
                n, bad = self.read_rates()
                if n:
                    note("Savings rates", not bad, f"{n} banks read" + (f", {bad} with something missing. See Savings rates on the Banks page" if bad else ""))
            except Exception as e:
                note("Savings rates", False, str(e)[:200])

            now, stamp = self.banks(), date.today().isoformat()
            changes = [{"date": stamp, "bank": k, "from": before.get(k), "to": b["result"]["score"]}
                       for k, b in now.items() if before.get(k) != b["result"]["score"]]
            self.store.set("changes", (changes + self.store.get("changes", []))[:60])
            self.store.record_scores(stamp, {k: b["result"]["score"] for k, b in now.items()})
            self.store.set("refresh", {"at": datetime.now().isoformat(timespec="minutes"), "results": results})
        finally:
            self.progress = None
            self.store.rev += 1
            self.refreshing.release()

    # ---- savings rates

    def savings(self, holdings, banks):
        """Every account with its newest rate, which banks are read automatically, and the cover each of you has left."""
        live, own, rows = self.store.get("rates", {}), self.store.items("rate"), []
        typed = {x["key"]: x for x in own if x.get("key")}
        for x in savings.LIST:
            auto = max((r for r in (live.get(x["key"]), self.seed_rates.get(x["key"])) if r), key=lambda r: r["at"], default=None)
            mine = typed.get(x["key"])
            rows.append({**{k: v for k, v in x.items() if k not in ("find", "browser")}, "rate": None, "at": None, **(auto or {}),
                         **({"rate": mine["rate"], "at": mine["at"], "item": mine["id"]} if mine else {})})
        rows += [{**x, "key": f"own:{x['id']}", "item": x["id"], "own": True} for x in own if not x.get("key")]
        rows = [r for r in rows if r["bank_id"] in banks]
        on, room = self.store.get("rate_sites", {}), {}
        used = {(o, r["licence"]): r["room"] for o, rs in engine.assess(holdings, banks, {}, self.mergers)["people"].items() for r in rs}
        for b in {r["bank_id"] for r in rows}:
            if banks[b]["type"] in ("bank", "society"):
                licence = engine.licence_of(b, self.mergers, date.today())
                room[b] = {o: engine.FSCS_LIMIT if used.get((o, licence)) is None else used[o, licence] for o in ("a", "b")}
        sites = {}
        for url, xs in savings.pages().items():
            sites.setdefault(xs[0]["bank_id"], url)
        return {"rows": rows, "room": room, "sites": [{"bank_id": b, "url": u, **on.get(b, {"on": None})} for b, u in sites.items() if b in banks]}

    def read_rates(self, only=None):
        """Reads the sites that have been switched on, one page at a time for each bank. Gives (banks read, problems)."""
        with self.rate_lock:
            on, groups = self.store.get("rate_sites", {}), {}
            for url, xs in savings.pages().items():
                if xs[0]["bank_id"] in on and only in (None, xs[0]["bank_id"]):
                    groups.setdefault(xs[0]["bank_id"], []).append((url, xs))

            def one(group):
                have, got, missed, error = {**self.seed_rates, **self.store.get("rates", {})}, {}, [], None
                for url, xs in group[1]:
                    try:
                        g, m = savings.check(url, xs, have, bool(on[group[0]].get("agreed")))
                        got.update(g)
                        missed += m
                    except urllib.error.HTTPError as e:
                        error = "The site turned the app away" if e.code in (401, 403, 429) else f"The page gave error {e.code}"
                    except ValueError as e:
                        error = str(e)
                    except Exception:
                        error = "The site could not be reached"
                return group[0], got, missed, error

            problems = 0
            with ThreadPoolExecutor(6) as pool:
                for b, got, missed, error in pool.map(one, groups.items()):
                    problems += bool(error or missed)
                    with self.store.lock:
                        sites = self.store.get("rate_sites", {})
                        if b not in sites:      # switched off meanwhile
                            continue
                        sites[b] = {"on": sites[b]["on"], "agreed": bool(sites[b].get("agreed")), "error": error, "missed": missed, "at": date.today().isoformat() if got else sites[b].get("at")}
                        self.store.set("rate_sites", sites)
                        self.store.set("rates", {**self.store.get("rates", {}), **got})
            return len(groups), problems

    def switch_site(self, bank_id, on, agreed=False):
        if bank_id not in {xs[0]["bank_id"] for xs in savings.pages().values()}:
            raise Bad("The app can't read that bank's rates")
        with self.store.lock:
            sites = self.store.get("rate_sites", {})
            if on:
                sites[bank_id] = {"on": date.today().isoformat(), **sites.get(bank_id, {}), "agreed": agreed}
            else:
                sites.pop(bank_id, None)
            self.store.set("rate_sites", sites)
        if on:
            threading.Thread(target=self.read_rates, args=(bank_id,), daemon=True).start()

    # ---- homes and schools

    def newest(self, seed):
        found = [json.loads(seed.read_text(encoding="utf-8"))]
        try:
            found.append(json.loads((self.store.folder / seed.name).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        return max(found, key=lambda x: x["as_of"])

    def keep(self, name, data):
        tmp = self.store.folder / (name + ".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.store.folder / name)

    def homes_say(self, words):
        self.homes_busy = words
        self.store.rev += 1

    def schools(self):
        """The newer of the list that came with the app and the one last downloaded."""
        with self.school_lock:
            if self._schools is None:
                got, more = self.newest(schools.SEED), self.newest(performance.SEED)
                for s in got["schools"]:
                    s.update(more["schools"].get(str(s["urn"]), {}))
                    s["web"] = schools.WEBSITES.get(s["urn"]) or s.get("web")
                for kind, years in self.store.get("isc", {}).items():
                    for y, figures in years.items():
                        for s in got["schools"]:
                            if v := figures.get(str(s["urn"])):
                                s.setdefault("isc", {}).setdefault(kind, {})[y] = v
                performance.add_last_grades(got["schools"])
                ratings.add(got["schools"])
                self._performance = more
                self._schools = {**got, "averages": more["averages"], "ofsted": more["ofsted"], "version": f"{updater.version()} {got['as_of']} {more['as_of']} {self.store.get('isc_rev', 0)}"}
                self._by_urn = {s["urn"]: s for s in got["schools"]}
            return self._schools

    def school(self, urn):
        self.schools()
        return self._by_urn.get(urn)

    def homes(self):
        return {"places": self.store.items("place"), "shortlist": self.store.items("school"), "travel": self.store.get("travel", {}),
                "busy": self.homes_busy, "error": self.homes_error, "checked": self.store.get("schools_refresh"), "as_of": self.schools()["as_of"], "version": self.schools()["version"], "ofsted_as_of": self.schools()["ofsted"].get("state"),
                "isc": {k: sorted(v) for k, v in self.store.get("isc", {}).items()}, "weights": self.weights(), "weights_start": WEIGHTS, "press": PRESS,
                "fees": {k: f for k, f in self.store.get("fees", {}).items() if f.get("v") == fees.READER}, "reports": self.store.items("report")}

    def _pairs(self):
        """Every home and shortlisted school that has no journey time yet."""
        have = self.store.get("travel", {})
        near = [self.school(x["urn"]) for x in self.store.items("school") if x["status"] != "out"]
        return [(f"{p['postcode']}|{s['urn']}", p, s) for p in self.store.items("place") for s in near
                if s and f"{p['postcode']}|{s['urn']}" not in have]

    def find_journeys(self):
        if not self.journeying.acquire(blocking=False):
            return          # the running one picks up anything new before it finishes
        try:
            self.homes_error = None
            while todo := self._pairs():
                self.homes_busy = f"Finding journey times: {len(todo)} to go"
                self.store.rev += 1
                key, home, school = todo[0]
                got = schools.journey(home, school)
                with self.store.lock:
                    self.store.set("travel", {**self.store.get("travel", {}), key: got})
        except Exception as e:
            self.homes_error = f"Journey times stopped: {str(e)[:120]}"
        finally:
            self.homes_busy = None
            self.store.rev += 1
            self.journeying.release()

    def start_journeys(self):
        if self._pairs():
            threading.Thread(target=self.find_journeys, daemon=True).start()

    def find_fees(self, urn, again=False):
        """Reads a private school's fees page, at most once a month unless asked."""
        s, key = self.school(urn), str(urn)
        if not s or not s.get("private") or not s.get("web"):
            return None
        old = self.store.get("fees", {}).get(key)
        if old and old.get("v") != fees.READER:
            old = None
        if old and not again and (date.today() - date.fromisoformat(old["at"])).days < (30 if "lo" in old else 7):
            return old
        got = fees.find(s["web"])
        with self.store.lock:
            have = self.store.get("fees", {})
            if "lo" in got or "lo" not in (old or {}):       # a page that fails today does not wipe out good figures
                have[key] = got
                self.store.set("fees", have, quiet=True)      # the page that asked fills it in; no need to redraw every screen
        return have[key]

    def add_places(self, words):
        """One or more postcodes or area names, separated by commas."""
        names = [text(x, 60) for x in str(words or "").split(",") if x.strip()][:10]
        if not names:
            raise Bad("Enter a postcode or an area, such as Chiswick")
        ids, missed = [], []
        for n in names:
            try:
                ids.append(self.save("place", {"postcode": n}))
            except ValueError as e:
                missed.append(str(e))
        if not ids:
            raise Bad(" ".join(missed))
        return {"ids": ids, "missed": missed}

    def load_isc(self, raw, filename):
        kind, year, figures, missed = isc.parse(raw, filename, self.schools()["schools"])
        with self.store.lock:
            have = self.store.get("isc", {})
            have.setdefault(kind, {})[year] = figures
            self.store.set("isc", have)
            self.store.set("isc_rev", self.store.get("isc_rev", 0) + 1)
        with self.school_lock:
            self._schools = None
        return {"kind": kind, "year": year, "schools": len(figures), "missed": missed}

    def collect_isc(self, names):
        """Loads the ISC files that are in the Downloads folder. Without names, looks for all of them."""
        folder, loaded, missing, problems = isc.downloads(), [], [], []
        for path in isc.FILES:
            name = path.split("/")[1]
            if names and name not in names:
                continue
            file = isc.saved(folder, name)
            if not file:
                missing.append({"name": name, "url": isc.SITE + path})
                continue
            try:
                self.load_isc(file.read_bytes(), name)
                loaded.append(name)
            except (OSError, ValueError) as e:
                problems.append(f"{name}: {e}")
        return {"loaded": loaded, "missing": missing, "problems": problems}

    def refresh_schools(self, quiet=False):
        """quiet: a scheduled run. Problems are listed in Settings and do not put a notice on the Homes page."""
        if not self.listing.acquire(blocking=False):
            return
        wrong = None
        try:
            self.homes_error = None
            self.homes_say("Downloading the school register. This can take a few minutes")
            self.schools()
            got = schools.download()
            self.keep("schools.json", got)
            more, problems = performance.build(got["schools"], self._performance, self.homes_say)
            self.keep("performance.json", more)
            if problems:
                wrong = "Some school information was not updated, so the earlier version was kept. " + "; ".join(problems)
            with self.school_lock:
                self._schools = None
            for x in self.store.items("school"):
                if x["status"] != "out":
                    self.homes_say("Checking fees at your schools")
                    try:
                        self.find_fees(x["urn"])        # asks each school at most once a month
                    except Exception:
                        pass            # the last fees stay
        except Exception as e:
            wrong = f"The school list was not updated: {str(e)[:160]}"
        finally:
            self.store.set("schools_refresh", {"at": date.today().isoformat(), "problem": wrong})
            if not quiet:
                self.homes_error = wrong
            self.homes_busy = None
            self.store.rev += 1
            self.listing.release()

    def start_refresh(self):
        threading.Thread(target=self.refresh, daemon=True).start()

    def schools_due(self):
        """True when the school data is older than you asked for. After a problem it tries again in three days."""
        every, last = self.settings()["schools_days"], self.store.get("schools_refresh")
        if not every:
            return False
        age = (date.today() - date.fromisoformat(last["at"] if last else self.schools()["as_of"])).days
        return age >= (min(3, every) if last and last["problem"] else every)

    def schedule(self):
        """Checks every ten minutes whether a refresh is due."""
        while True:
            try:
                every = self.settings()["every_days"]
                last = (self.store.get("refresh") or {}).get("at")
                if every and (not last or datetime.now() - datetime.fromisoformat(last) >= timedelta(days=every)):
                    self.refresh()
            except Exception:
                traceback.print_exc()
            try:
                if self.schools_due():
                    self.refresh_schools(quiet=True)
            except Exception:
                traceback.print_exc()
            time.sleep(600)

    # ---- saving things

    def save(self, kind, d, item_id=None):
        if kind == "holding":
            if d.get("bank_id") not in self.banks():
                raise Bad("Choose a bank or building society")
            thb = bool(d.get("thb"))
            amount = number(d.get("amount"), blank=0.0)
            v = {"bank_id": d["bank_id"], "owner": choice(d.get("owner"), ("a", "b", "joint"), "a"), "amount": amount,
                 "label": text(d.get("label"), 80), "rate": number(d.get("rate"), 0, 100, "Interest rate"),
                 "access": choice(d.get("access"), ("easy", "notice", "fixed"), "easy"),
                 "maturity": day(d.get("maturity"), "Maturity date") if d.get("access") == "fixed" else None,
                 "thb": thb, "thb_start": day(d.get("thb_start"), "The date the money first arrived", True) if thb else None,
                 "thb_amount": number(d.get("thb_amount"), name="Temporary amount") if thb else None}
        elif kind == "rate":
            listed = next((x for x in savings.LIST if x["key"] == d.get("key")), None)
            rate = number(d.get("rate"), 0, 20, "The rate")
            if rate is None:
                raise Bad("Enter the rate")
            v = {"rate": rate, "at": date.today().isoformat()}
            if listed:
                v.update(title=listed["name"], key=listed["key"])
                item_id = next((x["id"] for x in self.store.items("rate") if x.get("key") == listed["key"]), None)
            else:
                if d.get("bank_id") not in self.banks():
                    raise Bad("Choose a bank or building society")
                v["kind"] = choice(d.get("kind"), ("easy", "notice", "fixed"), "easy")
                fixed = v["kind"] == "fixed"
                v.update(title=text(d.get("name"), 80), name=text(d.get("name"), 80), bank_id=d["bank_id"], pays="fixed" if fixed else "variable",
                         months=int(number(d.get("months"), 1, 120, "The number of months") or 0) or None if fixed else None,
                         least=number(d.get("least"), name="The minimum"), most=number(d.get("most"), name="The maximum"), note=text(d.get("note"), 200), url=web_link(d.get("url")))
                if fixed and not v["months"]:
                    raise Bad("Enter how many months it is fixed for")
        elif kind == "todo":
            v = {"title": text(d.get("title")), "who": choice(d.get("who"), ("a", "b", "both"), "both"),
                 "due": day(d.get("due"), "Due date"), "done": bool(d.get("done")),
                 "deadline": bool(d.get("deadline")), "notes": text(d.get("notes"), 1000)}
            if v["deadline"] and not v["due"]:
                raise Bad("Choose a date for the deadline")
        elif kind == "place":
            old = next((x for x in self.store.items("place") if x["id"] == item_id), {})
            code = text(d.get("postcode"), 60)
            same = old and re.sub(r"\s", "", code).upper() == old["postcode"].replace(" ", "")
            where = {k: old[k] for k in ("postcode", "lat", "lon", "area", "codes") if k in old} if same else schools.find_place(code)
            v = {**{k: x for k, x in where.items() if k != "name"}, "title": text(d.get("title"), 60) or where.get("name") or where["postcode"], "notes": text(d.get("notes"), 1000)}
        elif kind == "school":
            urn = int(d.get("urn") or 0)
            if not self.school(urn):
                raise Bad("That school is not in the list")
            if not item_id and any(x["urn"] == urn for x in self.store.items("school")):
                raise Bad("That school is already on your shortlist")
            v = {"title": self.school(urn)["name"], "urn": urn, "status": choice(d.get("status"), STATUSES, "considering"), "notes": text(d.get("notes"), 2000),
                 "fee": number(d.get("fee"), 0, 100_000, "The fee"), "fee_vat": choice(d.get("fee_vat"), ("inc", "ex", "none"), "inc"), "fee_for": text(d.get("fee_for"), 60),
                 "fee_url": web_link(d.get("fee_url")), "visit": number(d.get("visit"), 0, 10, "Your mark"), "leavers": number(d.get("leavers"), 0, 10, "The mark for leavers' destinations"),
                 "standards": choice(d.get("standards"), ("", "met", "not"), ""), "press": []}
            for m in (d.get("press") or [])[:3]:
                if m.get("name"):
                    v["press"].append({"name": choice(m["name"], PRESS, "Other"), "year": int(number(m.get("year"), 2015, 2100, "The year") or 0) or None, "url": web_link(m.get("url"))})
        elif kind == "report":
            v = {"title": text(d.get("title"), 120), "at": datetime.now().isoformat(timespec="minutes"), "urns": [int(u) for u in (d.get("urns") or [])[:30]], "sections": []}
            for s in (d.get("sections") or [])[:20]:
                v["sections"].append({"title": text(s.get("title"), 80), "head": [text(x, 120) for x in (s.get("head") or [])[:31]],
                                      "rows": [[text(x, 2000) for x in r[:31]] for r in (s.get("rows") or [])[:60]]})
            if not v["sections"]:
                raise Bad("There is nothing to save")
        elif kind == "event":
            v = {"title": text(d.get("title")), "date": day(d.get("date"), required=True), "time": text(d.get("time"), 5),
                 "who": choice(d.get("who"), ("a", "b", "both"), "both"), "notes": text(d.get("notes"), 1000),
                 "repeat": choice(d.get("repeat"), ("none", "weekly", "monthly", "yearly"), "none")}
            if v["time"] and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v["time"]):
                raise Bad("Time should look like 14:30")
        else:
            raise Bad("Unknown entry")
        if kind != "holding" and not v["title"]:
            raise Bad("Give it a title")
        item_id = self.store.save_item(kind, v, item_id)
        if kind in ("place", "school"):
            self.start_journeys()
        if kind == "school":
            threading.Thread(target=self.find_fees, args=(v["urn"],), daemon=True).start()
        return item_id

    def add_bank(self, d):
        name = text(d.get("name"), 80)
        if not name:
            raise Bad("Give it a name")
        if any(b["name"].lower() == name.lower() for b in self.banks().values()):
            raise Bad(f"{name} is already in the list")
        facts = self.read_facts(d)  # reject bad figures before anything is saved
        bank_id = f"own-{self.store.save_item('bank', {'name': name, 'type': choice(d.get('type'), TYPES, 'bank')})}"
        self.store_facts(bank_id, facts)
        return bank_id

    def save_facts(self, bank_id, d):
        """Figures typed in by hand. They win over fetched ones until cleared."""
        if bank_id not in self.banks():
            raise Bad("Unknown bank")
        self.store_facts(bank_id, self.read_facts(d))

    def store_facts(self, bank_id, facts):
        for kind, value in facts.items():
            self.store.set_fact(bank_id, kind, value, True)

    def read_facts(self, d):
        today, grades, facts = date.today().isoformat(), {}, {}
        for a in ("S&P", "Moody's", "Fitch"):
            g = text((d.get("ratings") or {}).get(a), 6)
            if g:
                if not engine.clean_grade(g):
                    raise Bad(f"{g} is not a rating {a} uses. Examples: AA-, Baa1, BBB+, AAAmmf")
                grades[a] = g
        if grades or d.get("unrated"):
            facts["ratings"] = {"ratings": grades, "unrated": not grades, "as_of": today, "source": web(d.get("source"))}
        m = {k: number((d.get("metrics") or {}).get(k), 0, 100000, engine.METRIC_NAMES[k]) for k in METRICS}
        m = {k: v for k, v in m.items() if v is not None}
        if m:
            facts["metrics"] = {**m, "as_of": day(d.get("as_of")) or today, "source": web(d.get("source")), **({"file": text(d.get("file"), 200)} if d.get("file") else {})}
        return facts

    def handed(self, pages, file="", bank_id=None):
        """Suggests figures from a report or words you handed over. Nothing is saved here."""
        banks = [b for b in self.banks().values() if b["type"] in ("bank", "society")]
        return missing.look(pages, banks, file, bank_id if any(b["id"] == bank_id for b in banks) else None)

    def read_report(self, bank_id, url):
        if bank_id not in self.banks():
            raise Bad("Unknown bank")
        try:
            got = sources.read_report(web(url))
        except ImportError:
            raise Bad("The PDF reader is not installed. Close the app and run start.bat while online.")
        except Exception as e:
            raise Bad(f"Could not read that report: {e}")
        if not got:
            raise Bad("No key metrics table was found in that PDF. You can type the figures in instead.")
        got["source"] = url
        self.store.set_fact(bank_id, "metrics", got, True)
        return got

    def weights(self):
        """The couple's weights. Ofsted started at 20 before version 1.10, so a saved 20 from then moves to the new start."""
        mine = self.settings().get("weights", {})
        if "since" not in mine and mine.get("inspection") == 20:
            mine = {**mine, "inspection": WEIGHTS["inspection"]}
        return {k: mine.get(k, w) for k, w in WEIGHTS.items()}

    def save_settings(self, d, local):
        s = self.settings()
        for k in ("name_a", "name_b"):
            if k in d:
                s[k] = text(d[k], 30) or DEFAULTS[k]
        if "pot" in d:
            s["pot"] = number(d["pot"], name="Total", blank=0)
        if isinstance(d.get("weights"), dict):
            s["weights"] = {k: int(number(d["weights"].get(k, w), 0, 100, "The weight", w)) for k, w in WEIGHTS.items()} | {"since": "1.10"}
        if "every_days" in d:
            s["every_days"] = choice(d["every_days"], (0, 1, 7, 30), 7)
        if "schools_days" in d:
            s["schools_days"] = choice(d["schools_days"], (0, 7, 30, 90), 30)
        if set(d) & {"sharing", "pin", "repo", "branch"}:
            if not local:
                raise Bad("Change this on the computer that runs the app")
            if d.get("pin"):
                pin = str(d["pin"])
                if len(pin) < 6:
                    raise Bad("Use at least 6 characters for the PIN")
                salt = secrets.token_hex(16)
                self.store.set("pin", {"salt": salt, "hash": hash_pin(pin, salt)})
                self.store.set("sessions", {})
            if "sharing" in d:
                if d["sharing"] and not self.store.get("pin"):
                    raise Bad("Set a PIN first, so only the two of you can open the app")
                s["sharing"] = bool(d["sharing"])
            if "repo" in d:
                s["repo"] = updater.parse_repo(d["repo"]) if text(d["repo"]) else ""
            if "branch" in d:
                b = text(d["branch"], 80) or "main"
                if not re.fullmatch(r"[\w./-]+", b) or ".." in b:
                    raise Bad("That is not a valid branch name")
                s["branch"] = b
        self.store.set("settings", s)

    def addresses(self):
        port = self.port
        found = set()
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                found.add(info[4][0])
        except OSError:
            pass
        return [f"http://{a}:{port}" for a in sorted(found) if ipaddress.ip_address(a).is_private and not a.startswith("127.")]

    def ics(self):
        """The calendar as a file that Outlook, Google and Apple calendars can import."""
        st = self.state(True)

        def esc(v):
            return re.sub(r"([,;\\])", r"\\\1", v or "").replace("\r", "").replace("\n", "\\n")

        rows = [(f"event-{e['id']}", e) for e in st["events"]]
        rows += [(f"todo-{t['id']}", {"date": t["due"], "title": ("Deadline: " if t.get("deadline") else "To do: ") + t["title"], "notes": t["notes"]})
                 for t in st["todos"] if t["due"] and not t["done"]]
        rows += [("auto-" + hashlib.sha1((e["date"] + e["title"]).encode()).hexdigest()[:12], e) for e in st["auto_events"]]
        out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Couple Hub//EN"]
        for uid, e in rows:
            d = e["date"].replace("-", "")
            out += ["BEGIN:VEVENT", f"UID:{uid}@housefund", f"DTSTAMP:{datetime.now():%Y%m%dT%H%M%S}",
                    f"DTSTART:{d}T{e['time'].replace(':', '')}00" if e.get("time") else f"DTSTART;VALUE=DATE:{d}",
                    f"SUMMARY:{esc(e['title'])}"]
            if e.get("notes"):
                out.append(f"DESCRIPTION:{esc(e['notes'])}")
            if e.get("repeat", "none") != "none":
                out.append(f"RRULE:FREQ={e['repeat'].upper()}")
            out.append("END:VEVENT")
        return "\r\n".join([*out, "END:VCALENDAR", ""])


def hash_pin(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()


# ---- web server ---------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    app = None
    failures = {}
    server_version, sys_version = "CoupleHub", ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    # this computer needs no PIN; everyone else on the network does
    def is_local(self):
        return ipaddress.ip_address(self.client_address[0]).is_loopback

    def signed_in(self):
        if self.is_local():
            return True
        c = SimpleCookie(self.headers.get("Cookie") or "").get("hf")
        ends = self.app.store.get("sessions", {}).get(hashlib.sha256(c.value.encode()).hexdigest()) if c else None
        return bool(ends and ends > time.time())

    def safe_origin(self):
        """Refuse requests that another website makes through your browser."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if host not in ("localhost", socket.gethostname().lower(), socket.gethostname().lower() + ".local"):
                return False
        origin = self.headers.get("Origin")
        return not origin or urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def send(self, code, body, kind="application/json", extra=()):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        for k, v in [("Content-Type", kind + ("; charset=utf-8" if "image" not in kind else "")),
                     ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                 f"img-src 'self' data: blob: {MAPS}; connect-src 'self' {MAPS}; worker-src 'self'; "
                                                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"), *extra]:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY or (n > 1_000_000 and urlsplit(self.path).path not in ("/api/update/upload", "/api/private-results", "/api/transfer", "/api/missing-file")):
            self.close_connection = True
            raise Bad("That is too large")
        return self.rfile.read(n)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method):
        path = urlsplit(self.path).path
        try:
            raw = self.body() if method == "POST" else b""
            if not self.safe_origin():
                return self.send(403, {"error": "Open the app using the address shown in Settings"})
            if method == "GET" and not path.startswith("/api/") and path != "/calendar.ics":
                return self.static(path)
            if path == "/api/login" and method == "POST":
                return self.login(json.loads(raw or b"{}"))
            if not self.signed_in():
                return self.send(401, {"error": "Enter the PIN"})
            if path == "/calendar.ics":
                return self.send(200, self.app.ics(), "text/calendar",
                                 [("Content-Disposition", 'attachment; filename="couple-hub.ics"')])
            if path == "/api/update/upload":
                return self.send(200, self.update(lambda: raw))
            if path == "/api/private-results" and method == "POST":
                return self.send(200, self.app.load_isc(raw, text(self.headers.get("X-File-Name"), 200)))
            if path == "/api/missing-file" and method == "POST":
                return self.send(200, self.app.handed(missing.pdf_pages(raw), text(unquote(self.headers.get("X-File-Name") or ""), 200)))
            if path == "/api/transfer":
                if not self.is_local():
                    raise Bad("Do this on the computer that runs the app")
                if method == "GET":
                    return self.send(200, self.app.store.pack(), "application/octet-stream",
                                     [("Content-Disposition", f'attachment; filename="Couple Hub {date.today().isoformat()}.couplehub"')])
                if method == "POST":
                    self.app.store.unpack(raw)
                    threading.Timer(1, self.app.restart.set).start()
                    return self.send(200, {"ok": True})
            data = json.loads(raw) if raw else {}
            if not isinstance(data, dict):
                raise Bad("Unexpected request")
            return self.send(200, self.api(method, path.split("/")[2:], data))
        except (Bad, KeyError, ValueError) as e:
            self.send(400, {"error": str(e.args[0]) if e.args else "Something was missing"})
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            traceback.print_exc()
            self.send(500, {"error": "Something went wrong. Details are in the app's window."})

    def static(self, path):
        root = HERE / "static"
        f = (root / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not f.is_relative_to(root) or not f.is_file():
            return self.send(404, {"error": "Not found"})
        self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def login(self, d):
        ip, now = self.client_address[0], time.time()
        recent = [t for t in self.failures.get(ip, []) if now - t < 300]
        if len(recent) >= 5:
            return self.send(429, {"error": "Too many tries. Wait five minutes."})
        pin = self.app.store.get("pin")
        if not pin or not hmac.compare_digest(hash_pin(str(d.get("pin") or ""), pin["salt"]), pin["hash"]):
            self.failures[ip] = recent + [now]
            return self.send(403, {"error": "That PIN is not right"})
        self.failures.pop(ip, None)
        token, days = secrets.token_urlsafe(32), 30
        live = {k: v for k, v in self.app.store.get("sessions", {}).items() if v > now}
        live[hashlib.sha256(token.encode()).hexdigest()] = now + days * 86400
        self.app.store.set("sessions", live)
        self.send(200, {"ok": True}, extra=[("Set-Cookie", f"hf={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={days * 86400}")])

    def update(self, get_zip):
        if not self.is_local():
            raise Bad("Update from the computer that runs the app")
        v = updater.apply(get_zip(), self.app.store)
        threading.Timer(1, self.app.restart.set).start()
        return {"ok": True, "version": v}

    def api(self, method, parts, d):
        app, s = self.app, self.app.settings()
        head, rest = parts[0], parts[1:]
        if method == "GET" and head == "state":
            return app.state(self.is_local())
        if method == "GET" and head == "rev":
            return {"rev": app.store.rev, "progress": app.progress, "homes_busy": app.homes_busy}
        if method == "GET" and head == "schools":
            return app.schools()
        if method == "POST" and head == "schools":
            threading.Thread(target=app.refresh_schools, daemon=True).start()
            return {"ok": True}
        if method == "POST" and head == "journeys":
            app.start_journeys()
            return {"ok": True}
        if method == "POST" and head == "places":
            return app.add_places(d.get("places"))
        if method == "POST" and head == "collect-isc":
            if not self.is_local():
                raise Bad("Do this on the computer that runs the app")
            return app.collect_isc([text(n, 100) for n in d.get("names") or []])
        if method == "POST" and head == "rate-site":
            app.switch_site(d.get("bank_id"), bool(d.get("on")), bool(d.get("agreed")))
            return {"ok": True}
        if method == "POST" and head == "rates":
            n, bad = app.read_rates()
            return {"read": n, "problems": bad}
        if method == "POST" and head == "fees":
            return {"fees": app.find_fees(int(d.get("urn") or 0), bool(d.get("again")))}
        if head in ("holding", "todo", "event", "place", "school", "report", "rate"):
            item = int(rest[0]) if rest else None
            if method == "DELETE" and item:
                app.store.delete_item(head, item)
                return {"ok": True}
            if method == "POST":
                return {"id": app.save(head, d, item)}
        if method == "POST":
            if head == "settings":
                old = s["sharing"]
                app.save_settings(d, self.is_local())
                changed = app.settings()["sharing"] != old
                if changed:  # start listening on the new address
                    threading.Timer(1, app.restart.set).start()
                return {"ok": True, "restarting": changed}
            if head == "shortcut":
                if not self.is_local():
                    raise Bad("Do this on the computer that runs the app")
                shortcut.create()
                return {"ok": True}
            if head == "refresh":
                app.start_refresh()
                return {"ok": True}
            if head == "missing-words":
                return app.handed([text(d.get("words"), 400_000)], "", d.get("bank_id"))
            if head == "bank" and not rest:
                return {"id": app.add_bank(d)}
            if head == "bank" and rest[1:] == ["facts"]:
                app.save_facts(rest[0], d)
                return {"ok": True}
            if head == "bank" and rest[1:] == ["report"]:
                return app.read_report(rest[0], d.get("url"))
            if head == "bank" and rest[1:] == ["clear"]:
                for k in ("metrics",) if d.get("only") == "metrics" else ("ratings", "metrics"):
                    if app.store.facts().get(rest[0], {}).get(k, {}).get("manual"):
                        app.store.clear_fact(rest[0], k)
                return {"ok": True}
            if head == "spread":
                banks = app.banks()
                targets = [{"bank_id": t["bank_id"], "owner": choice(t.get("owner"), ("a", "b", "joint"), "a")}
                           for t in d.get("targets", [])[:60] if t.get("bank_id") in banks]
                if not targets:
                    raise Bad("Tick at least one account")
                keep = [h for h in app.store.items("holding") if h["id"] not in set(d.get("replacing", []))]
                amounts, left = engine.spread(number(d.get("total"), name="Total", blank=0), targets, banks, keep, app.mergers,
                                              engine.to_date(d.get("on")))
                return {"amounts": amounts, "left": left}
            if head == "update" and rest == ["check"]:
                if not s["repo"]:
                    raise Bad("Add your GitHub repository first")
                return updater.check(s["repo"], s["branch"])
            if head == "update" and rest == ["apply"]:
                if not s["repo"]:
                    raise Bad("Add your GitHub repository first")
                return self.update(lambda: updater.download(s["repo"], s["branch"]))
        if method == "DELETE" and head == "bank" and rest and rest[0].startswith("own-"):
            if any(h["bank_id"] == rest[0] for h in app.store.items("holding")):
                raise Bad("Remove the accounts that use it first")
            app.store.delete_item("bank", int(rest[0][4:]))
            for k in ("ratings", "metrics"):
                app.store.clear_fact(rest[0], k)
            return {"ok": True}
        raise Bad("Unknown request")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two copies share a port


def selftest():
    """Quick check that this version is whole. The updater runs it before swapping files."""
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = App(tmp)
        app.port = 0
        app.save("holding", {"bank_id": "lloyds", "owner": "joint", "amount": 300000})
        a = app.state(True)["assessment"]
        assert a["cover"]["fscs"] == 240000 and a["cover"]["exposed"] == 60000, "FSCS sums are wrong"
        assert app.banks()["lloyds"]["result"]["score"], "Scoring is broken"
        assert len(app.schools()["schools"]) > 1500, "The school list is missing"
        assert len(app._performance["schools"]) > 1500, "The results are missing"
        assert (HERE / "static" / "index.html").exists() and (HERE / "static" / "app.js").exists(), "Screens are missing"
        app.store.db.close()
    print("ok", updater.version())


def already_running(port):
    """True if the program on this port is Couple Hub, not some other local app."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            return b"<title>Couple Hub</title>" in r.read(5000)
    except (OSError, http.client.HTTPException):
        return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8480)
    p.add_argument("--data", default=str(HERE / "data"))
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--no-refresh", action="store_true", help="do not pull data on a schedule")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    app = App(a.data)
    Handler.app = app
    host = "0.0.0.0" if app.settings()["sharing"] and app.store.get("pin") else "127.0.0.1"
    for port in range(a.port, a.port + 10):
        try:
            server = Server((host, port), Handler)
            break
        except OSError:
            if already_running(port):
                print(f"Couple Hub is already running at http://localhost:{port}")
                if not a.no_browser:
                    webbrowser.open(f"http://localhost:{port}")
                return 0
    else:
        print(f"Ports {a.port} to {port} are all in use. Try: start.bat --port 9000")
        return 1
    app.port = port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if not a.no_refresh:
        threading.Thread(target=app.schedule, daemon=True).start()
    print(f"Couple Hub {updater.version()} is running at http://localhost:{port}")
    if host == "0.0.0.0":
        print("On your other devices:", *app.addresses())
    print("Keep this window open. Close it to stop the app.")
    if not a.no_browser:
        webbrowser.open(f"http://localhost:{port}")
    try:
        while not app.restart.wait(1):
            pass
        server.shutdown()
        server.server_close()
        return RESTART
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
