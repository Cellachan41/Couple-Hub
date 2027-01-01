"""Run with: python -m unittest discover tests"""
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as web  # noqa: E402
import engine  # noqa: E402
import fees  # noqa: E402
import isc  # noqa: E402
import missing
import shortcut  # noqa: E402
import performance  # noqa: E402
import pillar3  # noqa: E402
import ratings  # noqa: E402
import savings  # noqa: E402
import schools  # noqa: E402
import sources  # noqa: E402
import updater  # noqa: E402

ON = date(2026, 12, 29)
BANKS = {"x": {"type": "bank"}, "y": {"type": "bank"}, "z": {"type": "society"}, "gov": {"type": "treasury"}, "fund": {"type": "mmf"}}
MERGE = [{"from": "x", "into": "y", "date": "2027-01-01", "status": "confirmed"}]


def hold(i, bank, owner, amount, **k):
    return {"id": i, "bank_id": bank, "owner": owner, "amount": amount, **k}


def run(holdings, on=ON, scores=None, mergers=MERGE):
    return engine.assess(holdings, BANKS, scores or {"x": 8, "y": 7, "z": 6, "gov": 9.2, "fund": 9}, mergers, on)


class HandedOver(unittest.TestCase):
    BANKS = [{"id": "shawbrook", "name": "Shawbrook Bank", "legal": "Shawbrook Bank Limited", "type": "bank"}, {"id": "leeds", "name": "Leeds Building Society", "legal": "Leeds Building Society", "type": "society"}]

    def test_ratios_come_with_the_line_they_were_read_from(self):
        pages = ["Shawbrook Group plc Annual Report for the year ended 31 December 2025. Our office in Leeds.",
                 "The CET1 ratio was 13.1% (2024: 12.9%). The leverage ratio is above the minimum of 3.25%, at 8.4%.",
                 "The Liquidity Coverage Ratio was above the regulatory minimum of 100% at 310.7% (2024: 274.0%)."]
        got = missing.look(pages, self.BANKS)
        self.assertEqual((got["bank_id"], got["as_of"]), ("shawbrook", "2025-12-31"))
        self.assertEqual({k: v[0]["value"] for k, v in got["ratios"].items()}, {"cet1": 13.1, "leverage": 8.4, "lcr": 310.7})
        self.assertEqual(got["ratios"]["leverage"][0]["page"], 2)
        self.assertIn("at 8.4%", got["ratios"]["leverage"][0]["line"])

    def test_an_unknown_bank_is_left_for_you_to_choose(self):
        self.assertIsNone(missing.look(["Some other company. CET1 ratio 15.2%, leverage ratio 6.1%"], self.BANKS)["bank_id"])

    def test_rates_in_pasted_words(self):
        words = "Savings\n1 Year Fixed Bond\n4.55% AER\n2 Year Fixed Bond\nGross 4.40%\n4.48%\n95 Day Notice Account\n4.10% AER\nEasy Access\n3.60%\nBase rate 3.75%\nPersonal loan 6.9% APR"
        got = {(r["kind"], r["months"], r["days"]): r["rate"] for r in missing.find_rates(words)}
        self.assertEqual(got, {("fixed", 12, None): 4.55, ("fixed", 24, None): 4.48, ("notice", None, 95): 4.1, ("easy", None, None): 3.6})


class TiedAccounts(unittest.TestCase):
    def test_easy_access_that_needs_the_year_is_marked_and_reaches_the_page(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            app = web.App(d)
            rows = app.savings([], app.banks())["rows"]
        self.assertEqual({x["key"] for x in rows if x.get("tied")}, {"harpenden:Online Single Access", "buckinghamshire:Online Single Access Saver", "dudley:1 Access Bonus Saver", "earl-shilton:Reward Saver, online"})

    def test_new_customer_boosts_are_listed_beside_the_standard_rate(self):
        page = "Boost your savings with 5% AER variable. With our standard Chase Saver variable rate currently at 2.5% AER"
        boost = next(x for x in savings.LIST if x["key"] == "chase:Chase Saver, 12 month boost")
        self.assertEqual((savings.read(page, boost), boost["promo"], boost["who"]), (5.0, True, savings.NEW))
        item = next(x for x in savings.LIST if x["key"] == "oaknorth:Easy Access Tracker, 3 month boost")
        self.assertEqual(savings.read("Easy Access Tracker Next business day access Term 3.25% / 4.35%*% AER", item), 4.35)
        self.assertLessEqual({x["key"] for x in savings.LIST if x["promo"]}, set(json.loads((Path(web.__file__).parent / "savings.json").read_text(encoding="utf-8"))))


class SchoolSchedule(unittest.TestCase):
    def test_school_data_is_due_when_you_say_and_sooner_after_a_problem(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            app = web.App(d)
            ago = lambda n: (date.today() - timedelta(days=n)).isoformat()
            for days, last, due in ((30, (29, None), False), (30, (30, None), True), (30, (2, "x"), False), (30, (3, "x"), True), (0, (400, None), False), (90, (40, None), False)):
                app.save_settings({"schools_days": days}, True)
                app.store.set("schools_refresh", {"at": ago(last[0]), "problem": last[1]})
                self.assertEqual(app.schools_due(), due, (days, last))
            with mock.patch.object(web.schools, "download", side_effect=ValueError("offline")):
                app.refresh_schools(quiet=True)
            self.assertIn("offline", app.store.get("schools_refresh")["problem"])
            self.assertIsNone(app.homes_error)
            self.assertFalse(app.homes_busy)


class NewestReport(unittest.TestCase):
    def test_a_figure_split_into_pieces_is_read_whole(self):
        page = "UK KM1 31 March 2026 14 Leverage ratio excluding claims on central banks (%) 14 . 7 % 20.3% 17 Liquidity coverage ratio (%) 299.9% 548.4%"
        self.assertEqual(pillar3.parse_text([page])["leverage"], 14.7)

    def test_newest_report_wins_where_nsfr_is_no_longer_given(self):
        new, old = {"cet1": 17, "leverage": 6, "lcr": 150, "as_of": "2026-09-30"}, {"cet1": 18, "leverage": 7, "lcr": 200, "nsfr": 140, "as_of": "2024-03-31"}
        for cfg, date_ in (({"no_nsfr": True}, "2026-09-30"), ({}, "2024-03-31")):
            with mock.patch.object(sources, "find_reports", return_value=(["new", "old"], [])), mock.patch.object(sources, "read_report", side_effect=lambda u, only: dict(new if u == "new" else old)):
                self.assertEqual(sources.get_pillar3(cfg)["as_of"], date_)


class Savings(unittest.TestCase):
    def test_reads_by_name_only(self):
        item = next(x for x in savings.LIST if x["key"] == "leeds:1 year fixed")
        page = savings.words("<b>1 Year Fixed Rate Cash ISA (Issue 2)</b> Interest rate 4.10 % <!-- 9% --><b>1 Year Fixed Rate Bond (Issue 719)</b><i>Interest rate</i> 4.70 <b>%</b>")
        self.assertEqual(savings.read(page, item), 4.7)
        self.assertIsNone(savings.read("Our best rate is 4.70%", item))
        self.assertIsNone(savings.read("1 Year Fixed Rate Bond (Issue 719) Interest rate 47%", item))

    def test_reads_rates_from_a_linked_pdf(self):
        items = [x for x in savings.LIST if x["bank_id"] == "hampden"]
        page = b'<a href="/files/terms.pdf">Terms</a><a href="/files/Indicative-GBP-Term-Deposit-Rates_01012027.pdf">Latest rates</a>'
        text = b"BT /F1 12 Tf 20 100 Td (Call Account 0.75 1.35 AER 0.77 1.36 3 Months 3.52 3.54 12 Months 4.00 4.06 95-Day Notice 3.25 3.25 AER 3.30 3.30 end) Tj ET"
        objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 900 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                   b"<</Length %d>>stream\n%s\nendstream" % (len(text), text), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        pdf, at = b"%PDF-1.4\n", []
        for n, o in enumerate(objects, 1):
            at.append(len(pdf))
            pdf += b"%d 0 obj%s endobj\n" % (n, o)
        pdf += b"xref\n0 6\n0000000000 65535 f \n%strailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (b"".join(b"%010d 00000 n \n" % x for x in at), len(pdf))
        with mock.patch.object(sources, "fetch", side_effect=[b"", page, b"", pdf]) as fetch:
            got, _ = savings.check(items[0]["url"], items, {})
        self.assertTrue(fetch.call_args[0][0].endswith("/files/Indicative-GBP-Term-Deposit-Rates_01012027.pdf"))
        self.assertEqual({k.split(":")[1]: v["rate"] for k, v in got.items()}, {"3 month fixed": 3.52, "1 year fixed": 4.0, "95 day notice": 3.3, "Call Account": 0.77})
        with mock.patch.object(sources, "fetch", side_effect=[b"User-agent: *\nDisallow: /*.pdf$", page, b"User-agent: *\nDisallow: /*.pdf$"]) as fetch:      # the page is open but its PDFs are not
            self.assertRaisesRegex(ValueError, "does not allow", savings.check, items[0]["url"], items, {})
        self.assertEqual(fetch.call_count, 3)

    def test_odd_jumps_are_not_believed(self):
        item = next(x for x in savings.LIST if x["key"] == "marcus:1 year fixed")
        with mock.patch.object(sources, "fetch", side_effect=[b"", b"1 Year Fixed Rate Saver 8.15%"]):
            self.assertEqual(savings.check(item["url"], [item], {item["key"]: {"rate": 5.15}}), ({}, [item["name"]]))

    def test_list_is_sound(self):
        keys = [x["key"] for x in savings.LIST]
        ids = {b["id"] for b in json.loads(web.CATALOGUE.read_text(encoding="utf-8"))["banks"]}
        self.assertEqual(len(keys), len(set(keys)))
        self.assertLessEqual({x["bank_id"] for x in savings.LIST}, ids)
        self.assertEqual(set(savings.seed()) ^ set(keys), {"treasury:bill"})
        nsandi = [x for x in savings.LIST if x["bank_id"] == "nsandi" and x["find"]]
        self.assertEqual([x["name"] for x in nsandi if x["pays"] == "prize"], ["Premium Bonds"])
        self.assertTrue(all((x["pays"] == "fixed") == bool(x["months"]) for x in nsandi))


class Fscs(unittest.TestCase):
    def cover(self, *h, **k):
        c = run(list(h), **k)["cover"]
        return tuple(round(c[x]) for x in ("fscs", "thb", "treasury", "exposed"))

    def test_fund_grades(self):
        for g in ("AAAmmf", "AAAm", "Aaa-mf", "AAA"):
            self.assertTrue(engine.clean_grade(g), g)
        self.assertFalse(engine.clean_grade("AAAxyz"))

    def test_single_and_joint_limits(self):
        self.assertEqual(self.cover(hold(1, "x", "a", 150000)), (120000, 0, 0, 30000))
        self.assertEqual(self.cover(hold(1, "x", "joint", 240000)), (240000, 0, 0, 0))
        self.assertEqual(self.cover(hold(1, "x", "joint", 300000)), (240000, 0, 0, 60000))

    def test_joint_share_adds_to_own_account(self):
        # A has 100k alone + 50k of the joint = 150k; B has 50k
        self.assertEqual(self.cover(hold(1, "x", "a", 100000), hold(2, "x", "joint", 100000)), (170000, 0, 0, 30000))

    def test_partners_have_separate_limits(self):
        self.assertEqual(self.cover(hold(1, "x", "a", 120000), hold(2, "x", "b", 120000)), (240000, 0, 0, 0))

    def test_merger_combines_limits_on_the_day(self):
        h = [hold(1, "x", "a", 120000), hold(2, "y", "a", 120000)]
        self.assertEqual(self.cover(*h)[3], 0)
        self.assertEqual(self.cover(*h, on=date(2027, 1, 1))[3], 120000)
        o = engine.outlook(h, BANKS, {}, MERGE, {}, ON)
        self.assertEqual([(e["date"], round(e["change"])) for e in o], [("2027-01-01", 120000)])

    def test_temporary_high_balance(self):
        h = hold(1, "x", "a", 500000, thb=True, thb_start="2026-10-01")
        self.assertEqual(self.cover(h), (120000, 380000, 0, 0))
        self.assertEqual(self.cover(h, on=date(2027, 3, 31), mergers=[])[3], 0)
        self.assertEqual(self.cover(h, on=date(2027, 4, 1), mergers=[])[3], 380000)
        self.assertEqual(self.cover(hold(1, "x", "a", 2000000, thb=True, thb_start="2026-12-01")), (120000, 1400000, 0, 480000))
        self.assertEqual(self.cover({**h, "thb_amount": 100000}), (120000, 100000, 0, 280000))
        self.assertEqual(self.cover({**h, "owner": "joint", "amount": 3040000}), (240000, 2800000, 0, 0))

    def test_not_yet_started_or_month_end(self):
        self.assertEqual(self.cover(hold(1, "x", "a", 200000, thb=True, thb_start="2027-02-01"))[1], 0)
        self.assertEqual(engine.add_months(date(2026, 8, 31), 6), date(2027, 2, 28))

    def test_treasury_and_funds(self):
        self.assertEqual(self.cover(hold(1, "gov", "a", 900000)), (0, 0, 900000, 0))
        self.assertEqual(self.cover(hold(1, "fund", "a", 50000)), (0, 0, 0, 50000))

    def test_totals_always_reconcile(self):
        r = run([hold(1, "x", "a", 333333.33), hold(2, "x", "joint", 77777.77), hold(3, "gov", "b", 5), hold(4, "z", "b", 0)])
        self.assertAlmostEqual(sum(r["cover"].values()), r["total"], 4)

    def test_portfolio_score(self):
        self.assertEqual(run([hold(1, "x", "a", 100000)])["score"], 9.5)
        spread = run([hold(1, "x", "a", 300000), hold(2, "z", "b", 300000)])["score"]
        lump = run([hold(1, "x", "a", 600000)])["score"]
        self.assertLess(lump, spread)  # concentration costs points, even at the stronger bank
        self.assertIsNone(run([])["score"])

    def test_spread(self):
        t = [{"bank_id": "x", "owner": "a"}, {"bank_id": "x", "owner": "joint"}, {"bank_id": "z", "owner": "b"}]
        amounts, left = engine.spread(500000, t, BANKS, [], [], ON)
        self.assertAlmostEqual(sum(amounts) + left, 500000, 1)
        c = run([hold(i, x["bank_id"], x["owner"], a) for i, (x, a) in enumerate(zip(t, amounts))], mergers=[])
        self.assertLess(c["cover"]["exposed"], 1)
        t = [{"bank_id": "x", "owner": "a"}, {"bank_id": "y", "owner": "a"}]
        self.assertEqual(engine.spread(240000, t, BANKS, [], MERGE, date(2027, 1, 1))[1], 120000)
        self.assertEqual(engine.spread(100000, t[:1], BANKS, [hold(9, "x", "a", 90000)], [], ON), ([30000], 70000))


class Scores(unittest.TestCase):
    full = {"ratings": {"S&P": "A+", "Moody's": "A1", "Fitch": "AA-"}, "cet1": 14, "leverage": 5, "lcr": 140, "nsfr": 120}

    def test_agencies_line_up(self):
        self.assertEqual(engine.clean_grade("Aa3"), "AA-")
        self.assertEqual(engine.clean_grade("Baa3"), "BBB-")
        self.assertEqual(engine.clean_grade("Caa3"), "CCC-")
        self.assertEqual(engine.clean_grade("bbb+"), "BBB+")
        self.assertIsNone(engine.clean_grade("nonsense"))

    def test_better_numbers_never_lower_the_score(self):
        for k in engine.SCALES:
            last = 0
            for x in range(1, 400):
                s = engine.score_bank({**self.full, k: x})["score"]
                self.assertGreaterEqual(s, last)
                last = s

    def test_ceilings(self):
        strong = {"cet1": 40, "leverage": 20, "lcr": 900, "nsfr": 300}
        self.assertEqual(engine.score_bank({**strong, "unrated": True})["score"], 6.5)
        self.assertEqual(engine.score_bank({**strong, "ratings": {"Fitch": "BB"}})["score"], 5.0)

    def test_floor_goes_when_a_ratio_is_near_its_minimum(self):
        big = {"ratings": {"S&P": "AA-"}, "cet1": 11, "leverage": 4.2, "lcr": 124, "nsfr": 129}
        self.assertEqual(engine.score_bank(big)["score"], 8.0)
        self.assertLess(engine.score_bank({**big, "lcr": 101})["score"], 7)

    def test_rating_alone_scores_a_little_lower(self):
        alone = {"ratings": {"S&P": "A"}}
        self.assertEqual((engine.score_bank(alone)["score"], engine.score_bank(alone)["cut"]), (7.5, 0.5))
        self.assertEqual(engine.score_bank({**alone, "lcr": 160})["score"], 8.0)                       # any ratio at all and there is no cut
        self.assertEqual(engine.score_bank({**alone, "type": "treasury"})["score"], 8.0)               # these never publish ratios

    def test_too_little_data(self):
        self.assertIsNone(engine.score_bank({"unrated": True})["score"])
        self.assertIsNone(engine.score_bank({"cet1": 15})["score"])
        self.assertIsNone(engine.score_bank({"type": "mmf"})["score"])


class Reports(unittest.TestCase):
    KM1 = ("UK KM1 - Key metrics 30 June 2026 31 March 2026 1 Common Equity Tier 1 (CET1) capital 2,989 2,911 "
           "5 Common Equity Tier 1 ratio (%) 13.6% 13.4% Leverage ratio 13 Leverage ratio total exposure measure 75,352 75,880 "
           "14 Leverage ratio excluding claims on central banks (%) 5.1% 5.2% Liquidity coverage ratio 15 Total HQLA 12,423 "
           "17 Liquidity coverage ratio (%) 134% 135% 20 NSFR ratio (%) 118% 118%")

    def read(self, t):
        r = pillar3.parse_text([t])
        return tuple(r.get(k) for k in ("cet1", "leverage", "lcr", "nsfr", "as_of"))

    def test_standard_table(self):
        self.assertEqual(self.read(self.KM1), (13.6, 5.1, 134, 118, "2026-06-30"))

    def test_row_number_is_not_a_ratio(self):
        self.assertEqual(self.read(self.KM1.replace("ratio excluding claims on central banks (%)", "ratio (%)"))[1], 5.1)

    def test_footnotes(self):
        t = self.KM1.replace("central banks (%) 5.1%", "central banks (%) 2 5.1%").replace("coverage ratio (%) 134%", "coverage ratio (%)4 134%")
        self.assertEqual(self.read(t)[1:3], (5.1, 134))

    def test_oldest_first(self):
        t = self.KM1.replace("30 June 2026 31 March 2026", "31 March 2026 30 June 2026")
        self.assertEqual(self.read(t)[0], 13.4)

    def test_nothing_found(self):
        self.assertEqual(pillar3.parse_text(["Chairman's statement", "CET1 ratio 14%"]), {})
        self.assertEqual(pillar3.parse_text([]), {})

    def test_periods(self):
        for t, want in [("pillar-3-2026-september.pdf", (2026, 9)), ("Q326-BBUKPLC-Pillar3.pdf", (2026, 9)), ("2026/q2/2026-lb-hy-pillar-3.pdf", (2026, 6)),
                        ("Pillar 3 Disclosures at 30 September 2026", (2026, 9)), ("OakNorth-Bank-Plc-2025-1.pdf", (2025, 12))]:
            self.assertEqual(sources.period_of(t), want, t)


class Results(unittest.TestCase):
    schools = [{"urn": 1, "lae": "2011111"}, {"urn": 2, "lae": "2012222", "private": True}]

    def file(self, rows):
        keys = list(dict.fromkeys(k for r in rows for k in r))
        return "\n".join([",".join(keys)] + [",".join(str(r.get(k, "z")) for k in keys) for r in rows]).encode()

    def gcse(self, urn, lae, y, em5):
        return {"breakdown_topic": "Total", "school_urn": urn, "school_laestab": lae, "time_period": y, "engmath_95_percent": em5,
                **{k: "z" for k in ("attainment8_average", "engmath_94_percent", "progress8_average", "progress8_lower_95_ci", "progress8_upper_95_ci", "pupil_count")}}

    def test_gcse(self):
        out = {}
        raw = self.file([self.gcse(1, "2011111", 202526, 61.5), self.gcse(99, "2011111", 202425, 50), self.gcse(99, "2011111", 202526, 1),
                         self.gcse(1, "2011111", 202324, "c"), self.gcse(2, "2012222", 202526, 0)])
        performance.key_stage_4(raw, performance.Match(self.schools), out)
        self.assertEqual(out["1"]["k4"]["years"], {"2026": {"em5": 61.5}, "2025": {"em5": 50}, "2024": {}})    # its own row beats the old school's
        self.assertTrue(out["1"]["k4"]["earlier"])
        self.assertNotIn("2", out)              # private GCSE figures mislead, so they are never kept

    def test_ofsted_systems(self):
        new = performance.inspection({"Inspection start date": "23/06/2026", "Achievement": "Needs attention", "Inclusion": "Strong standard", "Safeguarding standards": "Met",
                                      "Early years (where applicable)": "Not applicable", "Most recent category of concern": "SM"})
        self.assertEqual((new["when"], new["card"], new["safe"], new["concern"]), ("2026-06-23", {"Inclusion": "Strong standard", "Achievement": "Needs attention"}, True, "In special measures"))
        old = {"Inspection start date": "NULL", "Inspection start date of latest OEIF graded inspection": "08/06/2022", "Latest OEIF overall effectiveness": "Not judged",
               "Latest OEIF quality of education": "2", "Latest OEIF sixth form provision (where applicable)": "9", "Date of latest ungraded inspection": "01/02/2024",
               "Ungraded inspection overall outcome": "School remains Good (Concerns) - S5 Next"}
        got = performance.inspection(old)
        self.assertEqual(got["old"], {"Quality of education": "Good"})
        self.assertEqual(got["visit"]["outcome"], "School remains Good (Concerns)")
        self.assertNotIn("visit", performance.inspection({**old, "Date of latest ungraded inspection": "01/02/2020"}))
        self.assertEqual(performance.inspection({"Inspection start date": "NULL"}), {})

    def test_failed_download_keeps_the_old_figures(self):
        old = {"files": {"k4": "x"}, "averages": {"k4": {"England": {}}}, "ofsted": {"state": "2026-11-30"}, "schools": {"1": {"k4": {"years": {}}, "ofsted": {"when": "2022-01-01"}}, "77": {"k4": {}}}}
        with mock.patch.object(performance.sources, "fetch", side_effect=OSError("offline")):
            new, problems = performance.build(self.schools, old)
        self.assertEqual((new["schools"], new["files"]["k4"], new["ofsted"], len(problems)), ({"1": old["schools"]["1"]}, "x", old["ofsted"], 4))


def workbook(rows):
    cells = lambda i, r: "".join(f'<c r="{chr(65 + n)}{i}" t="str"><v>{v}</v></c>' for n, v in enumerate(r))
    body = "".join(f'<row r="{i}">{cells(i, r)}</row>' for i, r in enumerate(rows, 1))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{isc.NS[1:-1]}"><sheetData>{body}</sheetData></worksheet>')
    return out.getvalue()


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Shortcut(unittest.TestCase):
    def test_awkward_folder_names(self):
        with tempfile.TemporaryDirectory() as d:
            home, desk = Path(d) / "It's $(a) & b", Path(d) / "désk top"
            home.mkdir(), desk.mkdir()
            shortcut.create(desk, home)
            raw = (desk / "Couple Hub.lnk").read_bytes()
            self.assertIn("It's $(a) & b\\start.bat".encode("utf-16-le"), raw)
            self.assertIn("icon.ico".encode("utf-16-le"), raw)


class PrivateResults(unittest.TestCase):
    schools = [{"urn": 1, "name": "King's College School", "private": True, "borough": "Merton"}, {"urn": 2, "name": "City of London School", "private": True, "borough": "City of London"},
               {"urn": 3, "name": "City of London School for Girls", "private": True, "borough": "City of London"}, {"urn": 4, "name": "St Mary's School", "private": True, "borough": "Camden", "address": "Fitzjohns Avenue, London"},
               {"urn": 5, "name": "Highgate School", "borough": "Haringey"}]
    head = ["Name", "Town", "County"] + [isc.A_LEVEL + k for k in ("Entries", "Astar", "A", "B")]
    name = "alevelcombined_202610231206-boys-and-girls.xlsx"

    def test_names_and_places(self):
        raw = workbook([self.head, ["King&#8217;s College School, Wimbledon", "Wimbledon", "Greater London", 10, 5, 2, 1], ["City of London School", "London", "Greater London", 4, 1, 1, 1],
                        ["St Mary's School", "Ascot", "Berkshire", 9, 9, 0, 0], ["Highgate School", "Highgate", "Greater London", 3, 3, 0, 0], ["Nobody", "London", "Greater London", 0, 0, 0, 0]])
        kind, year, got, missed = isc.parse(raw, self.name, self.schools)
        self.assertEqual((kind, year, missed), ("alevel", "2026", ["Highgate School"]))      # the state school is never matched, nor the Ascot namesake
        self.assertEqual({u: (v["top"], v["ab"]) for u, v in got.items()}, {"1": (70.0, 80.0), "2": (50.0, 75.0)})

    def test_found_in_downloads(self):
        with tempfile.TemporaryDirectory() as d:
            for n, size in (("ib_1.xlsx", 1), ("ib_1 (2).xlsx", 2), ("ib_1-girls.xlsx", 1), ("gcse_1.xlsx", 0), ("alevel_1.xlsx.crdownload", 5)):
                (Path(d) / n).write_bytes(b"x" * size)
            os.utime(Path(d) / "ib_1.xlsx", (1, 1))
            self.assertEqual(isc.saved(Path(d), "ib_1.xlsx").name, "ib_1 (2).xlsx")
            self.assertEqual((isc.saved(Path(d), "gcse_1.xlsx"), isc.saved(Path(d), "alevel_1.xlsx"), isc.saved(Path(d) / "none", "ib_1.xlsx")), (None, None, None))

    def test_wrong_files(self):
        for raw, name in ((b"nonsense", self.name), (workbook([["Name"], ["x"]]), self.name), (workbook([self.head, ["x", "y", "z", 1, 1, 0, 0]]), "results.xlsx")):
            self.assertRaises(ValueError, isc.parse, raw, name, self.schools)


class Ratings(unittest.TestCase):
    def test_marks(self):
        made = [{"urn": i, "name": str(i), "stages": "p", "k2": {"years": {"2026": {"met": i, "avg3": i, "n": 30}}}} for i in range(1, 101)]
        made += [{"urn": 200, "stages": "sx", "private": True, "inspector": "ISI", "k5": {"years": {"2025": {"aps": 40, "n": 50}}},
                  "isc": {"gcse": {"2026": {"pts": 8, "n": 90}, "2025": {"pts": 2, "n": 4}}, "alevel": {"2026": {"aps": 50, "entries": 100, "n": 40}}, "ib": {"2026": {"aps": 60, "entries": 100, "n": 30}}}},
                 {"urn": 201, "stages": "p", "ofsted": {"visit": {"when": "2023-01-01", "outcome": "School remains Good (Concerns)"}}}, {"urn": 202, "stages": "p", "special": True}]
        ratings.add(made)
        mark = lambda s: {p["k"]: p["mark"] for p in s["parts"]}
        self.assertEqual([mark(made[i])["primary"] for i in (0, 49, 99)], [1.0, 5.5, 10.0])
        self.assertEqual(mark(made[100]), {"gcse": 5.5, "alevel": 5.5, "progress": None})              # no Ofsted factor for a school the ISI inspects
        self.assertIn("Average grade 8.0, 2026", made[100]["parts"][0]["why"])                         # four pupils in 2025 are too few to count
        self.assertIn("47.5 points", made[100]["parts"][1]["why"])                                     # (40 + (50 and 60 by entries)) / 2
        self.assertEqual((mark(made[101]), "parts" in made[102]), ({"primary": None, "inspection": 6.5}, False))

    def test_grade_before_an_ungraded_visit(self):
        ark = {"urn": 139830, "ofsted": {"visit": {"when": "2025-03-12", "outcome": "Improved significantly"}}}
        newer = {"urn": 139830, "ofsted": {"when": "2026-01-01", "card": {"Achievement": "Strong standard"}}}
        performance.add_last_grades([ark, newer, {"urn": 139830}])
        self.assertEqual((ratings.inspection(ark)[0], ratings.inspection(newer)[0], "last" in newer["ofsted"]), (6.5, 8.5, False))


class Fees(unittest.TestCase):
    def test_pages(self):
        for words, want in (("Termly fees for 2026/27 Junior School £8,186 inc VAT Senior School £10,020 inc VAT Registration fee £240 Acceptance deposit of £4,000", (8186, 10020, "inc")),
                            ("Termly Fee - excluding VAT £9,025 £8,055 Yearly Fee - excluding VAT £27,075 £24,165", (9666, 10830, "ex")),
                            ("Prep £6,500 + VAT = £7,800 a term, £19,500 + VAT = £23,400 per annum", (7800, 7800, "inc")),
                            ("Fees are £30,000 per annum including VAT", (10000, 10000, "inc")), ("Tuition £7,200 per term", (7200, 7200, "unknown")),
                            ("September fees are £8,717 per term excluding VAT. The table below is including VAT.", (10460, 10460, "ex")),
                            ("Junior School: £8,220 per term Senior School: £9,190 per term The fees listed above are without VAT.", (9864, 11028, "ex")),
                            ("Termly Annual VAT (20%) Annual (inc. VAT) £11,400 £34,200 £6,840 £41,040", (13680, 13680, "inc")),
                            ("Per annum (exc. VAT) Per annum (inc. VAT) £25,750 £30,900 £30,485 £36,582 Lunch £2,040", (10300, 12194, "inc"))):
            self.assertEqual(tuple(fees.read(words).values()), want, words)
        self.assertIsNone(fees.read("Lunch £310 a term. Deposit £5,000"))
        self.assertIsNone(fees.read("Termly fees are £21,990 (inclusive of VAT) including board"))

    def test_link(self):
        page = '<a href="/pay">Pay fees</a><a href="/f.pdf">Fees</a><a href="/admissions/fees/"><b>School Fees</b></a><a href="/news">News</a>'
        self.assertEqual(fees.link(page, "https://x.test/home"), "https://x.test/admissions/fees/")


class Areas(unittest.TestCase):
    def test_area_names(self):
        spots = [{"name_1": "Richmond", "region": "Yorkshire", "local_type": "Town", "latitude": 54.4, "longitude": -1.7},
                 {"name_1": "Richmond Hill", "region": "London", "local_type": "Suburban Area", "latitude": 51.45, "longitude": -0.3}, {"name_1": "Richmond upon Thames", "region": "London", "local_type": "Other Settlement", "latitude": 51.46, "longitude": -0.31}]
        around = [{"postcode": "TW9 1RJ", "outcode": "TW9", "admin_district": "Richmond upon Thames"}] * 15 + [{"postcode": "TW1 1AA", "outcode": "TW1"}]
        with mock.patch("sources.fetch", side_effect=lambda u, *a: json.dumps({"result": spots if "places" in u else around})):
            got = schools.find_place("richmond")
            self.assertEqual((got["name"], got["postcode"], got["codes"], got["lat"]), ("Richmond upon Thames", "TW9 1RJ", ["TW9"], 51.46))
        with mock.patch("sources.fetch", return_value='{"result": []}'):
            self.assertRaisesRegex(ValueError, "No area called Narnia", schools.find_place, "Narnia")


class Korean(unittest.TestCase):
    def test_list_is_sound(self):
        rows = [x.split(" => ") for x in (Path(web.HERE) / "static" / "ko.js").read_text(encoding="utf-8").split("String.raw`")[1].split("`")[0].split("\n") if x]
        self.assertGreater(len(rows), 700)
        self.assertEqual([r for r in rows if len(r) != 2 or not all(r) or r[0] != r[0].strip()], [])
        self.assertEqual([k for k, n in Counter(r[0] for r in rows).items() if n > 1], [])                  # nothing listed twice
        for en, ko in rows:                                                                                  # every gap that is used exists
            self.assertLessEqual({int(n) for n in re.findall(r"\{(\d)\}", ko)}, set(range(1, len(re.findall(r"\{n?\}", en)) + 1)), en)


class Transfer(unittest.TestCase):
    def test_moves_everything_but_the_pin(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            a, b = web.Store(Path(d) / "a"), web.Store(Path(d) / "b")
            a.save_item("holding", {"amount": 5}), a.set("pin", {"hash": "secretpin"}), a.set("isc", {"gcse": {}}), a.set("settings", {"sharing": True, "name_a": "Al"})
            b.save_item("todo", {"title": "old"}), b.set("pin", {"hash": "mine"})
            raw = a.pack()
            self.assertNotIn(b"secretpin", raw)
            b.unpack(raw)
            self.assertEqual((b.items("holding")[0]["amount"], b.items("todo"), b.get("pin"), b.get("isc"), b.get("settings")), (5, [], {"hash": "mine"}, {"gcse": {}}, {"sharing": False, "name_a": "Al"}))
            self.assertEqual(len(list((Path(d) / "b" / "backups").iterdir())), 1)
            for bad in (b"junk", raw[:3000], b"SQLite format 3\0" + b"x" * 5000):
                self.assertRaises(ValueError, b.unpack, bad)
            self.assertEqual(b.items("holding")[0]["amount"], 5)
            a.db.close(), b.db.close()


class Schools(unittest.TestCase):
    def test_map_position(self):
        lat, lon = schools.to_latlon(527397, 184510)        # postcodes.io gives 51.545116, -0.164182 for NW3 3EL
        self.assertAlmostEqual(lat, 51.545116, 4)
        self.assertAlmostEqual(lon, -0.164182, 4)

    def test_stages(self):
        for ages, want in {(3, 11): "np", (4, 7): "p", (7, 13): "p", (11, 16): "s", (13, 18): "sx", (10, 18): "sx", (4, 18): "psx", (16, 19): "x", (3, 5): "n"}.items():
            self.assertEqual(schools.stages(*ages, sixth=True), want, ages)

    def test_school_day_is_a_tuesday_a_week_or_more_away(self):
        for d in range(1, 9):
            day = schools.school_day(date(2027, 1, d))
            self.assertEqual(day.weekday(), 1)
            self.assertGreaterEqual((day - date(2027, 1, d)).days, 7)

    def test_bad_postcodes_never_leave_the_computer(self):
        with mock.patch.object(schools.sources, "fetch", side_effect=AssertionError("should not be called")):
            for bad in ("", "N1", "hello", "N1 9GU/../x"):
                self.assertRaises(ValueError, schools.find_postcode, bad)


class Safety(unittest.TestCase):
    def test_private_addresses_refused(self):
        for u in ("http://127.0.0.1/x", "http://192.168.1.1/", "file:///c:/x", "http://localhost:8765/", "ftp://example.com"):
            with self.assertRaises(ValueError):
                sources._check_public(u)

    def test_zip_checks(self):
        def z(**files):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as f:
                for n, t in files.items():
                    f.writestr(n, t)
            return b.getvalue()
        for bad in (b"not a zip", z(**{"../evil.txt": "x"}), z(**{"readme.txt": "x"})):
            with tempfile.TemporaryDirectory() as t, self.assertRaises(ValueError):
                updater.unpack(bad, t)

    def test_repo_names(self):
        self.assertEqual(updater.parse_repo("https://github.com/me/house-fund.git"), "me/house-fund")
        for bad in ("me", "https://evil.com/a/b", "a/b/c"):
            with self.assertRaises(ValueError):
                updater.parse_repo(bad)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.app = web.App(cls.tmp.name)
        web.Handler.app = cls.app
        cls.srv = web.Server(("127.0.0.1", 0), web.Handler)
        cls.app.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.app.store.db.close()
        cls.tmp.cleanup()

    def call(self, method, path, body=None, **headers):
        r = urllib.request.Request(f"http://127.0.0.1:{self.app.port}{path}", method=method, headers=headers,
                                   data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(r) as x:
                return x.status, x.read(), x.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), e.headers

    def test_accounts_round_trip(self):
        code, body, _ = self.call("POST", "/api/holding", {"bank_id": "nationwide", "owner": "joint", "amount": "£250,000"})
        self.assertEqual(code, 200)
        i = json.loads(body)["id"]
        st = json.loads(self.call("GET", "/api/state")[1])
        self.assertEqual(round(st["assessment"]["cover"]["exposed"]), 10000)
        self.assertEqual(self.call("DELETE", f"/api/holding/{i}")[0], 200)
        self.assertEqual(self.call("POST", f"/api/holding/{i}", {"bank_id": "nationwide", "amount": 1})[0], 400)

    def test_bad_input_is_refused(self):
        for b in ({"bank_id": "nope", "amount": 1}, {"bank_id": "lloyds", "amount": -5}, {"bank_id": "lloyds", "amount": "nan"},
                  {"bank_id": "lloyds", "amount": 1, "thb": True}):
            self.assertEqual(self.call("POST", "/api/holding", b)[0], 400, b)
        self.assertEqual(self.call("POST", "/api/event", {"title": "x", "date": "2026-02-31"})[0], 400)
        self.assertEqual(self.call("GET", "/../store.py")[0], 404)

    def test_other_websites_are_refused(self):
        self.assertEqual(self.call("GET", "/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/todo", {"title": "x"}, Origin="https://evil.example")[0], 403)

    def test_network_devices_need_the_pin(self):
        with mock.patch.object(web.Handler, "is_local", lambda s: False):
            self.assertEqual(self.call("GET", "/api/state")[0], 401)
            self.assertEqual(self.call("GET", "/calendar.ics")[0], 401)
            self.assertEqual(self.call("POST", "/api/login", {"pin": ""})[0], 403)
            self.app.save_settings({"pin": "correct horse"}, True)
            web.Handler.failures.clear()
            code, _, head = self.call("POST", "/api/login", {"pin": "correct horse"})
            self.assertEqual(code, 200)
            cookie = head["Set-Cookie"].split(";")[0]
            self.assertEqual(self.call("GET", "/api/state", Cookie=cookie)[0], 200)
            self.assertEqual(self.call("POST", "/api/update/apply", {}, Cookie=cookie)[0], 400)
            self.assertEqual(self.call("POST", "/api/settings", {"sharing": True}, Cookie=cookie)[0], 400)
            codes = [self.call("POST", "/api/login", {"pin": "wrong"})[0] for _ in range(6)]
            self.assertEqual(codes[-1], 429)
        web.Handler.failures.clear()

    def test_manual_figures_win_then_clear(self):
        self.app.save_facts("saffron", {"ratings": {"Fitch": "A"}, "metrics": {"cet1": 20}})
        self.assertEqual(self.app.banks()["saffron"]["ratings"]["ratings"], {"Fitch": "A"})
        self.call("POST", "/api/bank/saffron/clear", {})
        self.assertTrue(self.app.banks()["saffron"]["ratings"]["unrated"])

    def test_rejected_figures_save_nothing(self):
        d = {"name": "Test Fund", "type": "mmf", "ratings": {"Fitch": "AAAxyz"}}
        self.assertRaises(web.Bad, self.app.add_bank, d)
        i = self.app.add_bank({**d, "ratings": {"Fitch": "AAAmmf"}})  # the corrected form goes through
        self.assertGreater(self.app.banks()[i]["result"]["score"], 9)
        self.assertRaises(web.Bad, self.app.save_facts, i, {"ratings": {"Fitch": "B"}, "metrics": {"cet1": -1}})
        self.assertEqual(self.app.banks()[i]["ratings"]["ratings"], {"Fitch": "AAAmmf"})

    def test_tells_itself_from_other_local_programs(self):
        self.assertTrue(web.already_running(self.app.port))
        other = web.Server(("127.0.0.1", 0), web.BaseHTTPRequestHandler)  # answers, but is not Couple Hub
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.assertFalse(web.already_running(other.server_address[1]))
        other.shutdown()
        other.server_close()

    def test_deadlines_and_silly_years(self):
        self.assertEqual(self.call("POST", "/api/todo", {"title": "x", "due": "0072-01-07"})[0], 400)
        self.assertEqual(self.call("POST", "/api/todo", {"title": "x", "deadline": True})[0], 400)
        code, body, _ = self.call("POST", "/api/todo", {"title": "x", "due": "2027-01-07", "deadline": "on"})
        self.assertEqual(code, 200)
        i = json.loads(body)["id"]
        self.assertTrue(next(t for t in self.app.store.items("todo") if t["id"] == i)["deadline"])
        self.assertEqual(self.call("DELETE", f"/api/todo/{i}")[0], 200)

    def test_shortlist_and_journeys(self):
        places = {"N19GU": {"postcode": "N1 9GU", "lat": 51.534, "lon": -0.125, "area": "Islington"}}
        trip = {"transit": {"min": 20, "how": "bus 73", "changes": 0}, "walk": None, "at": "2026-12-29"}
        urn = self.app.schools()["schools"][0]["urn"]
        with mock.patch.object(schools, "find_postcode", lambda v: places[v.replace(" ", "")]), mock.patch.object(schools, "journey", lambda a, b: trip):
            place = json.loads(self.call("POST", "/api/place", {"postcode": "N1 9GU", "title": "Flat"})[1])["id"]
            mine = json.loads(self.call("POST", "/api/school", {"urn": urn, "status": "nonsense"})[1])["id"]
            self.assertEqual(self.call("POST", "/api/school", {"urn": urn})[0], 400)       # already there
            self.assertEqual(self.call("POST", "/api/school", {"urn": 1})[0], 400)
            for _ in range(100):
                if f"N1 9GU|{urn}" in self.app.homes()["travel"] and not self.app.homes()["busy"]:
                    break
                time.sleep(.02)
            more = {"urn": urn, "fee": "8,000", "fee_vat": "ex", "visit": "8", "press": [{"name": "Tatler", "year": "2026", "url": ""}, {"name": ""}]}
            self.assertEqual(self.call("POST", f"/api/school/{mine}", more)[0], 200)
            for bad in ({"fee_url": "javascript:alert(1)"}, {"visit": 11}, {"press": [{"name": "Tatler", "url": "nope"}]}):
                self.assertEqual(self.call("POST", f"/api/school/{mine}", {**more, **bad})[0], 400, bad)
        self.assertEqual(self.call("POST", "/api/settings", {"weights": {"visit": 40, "fees": 9, "journey": 9}})[0], 200)
        got = json.loads(self.call("GET", "/api/state")[1])["homes"]
        self.assertEqual((got["shortlist"][0]["fee"], got["shortlist"][0]["press"]), (8000, [{"name": "Tatler", "year": 2026, "url": ""}]))
        self.assertEqual((got["weights"]["visit"], got["weights"]["gcse"], bool({"fees", "journey"} & set(got["weights"]))), (40, 20, False))
        self.assertEqual(got["weights"]["inspection"], 40)
        self.assertEqual(got["travel"][f"N1 9GU|{urn}"]["transit"]["min"], 20)
        self.assertEqual(got["shortlist"][0]["status"], "considering")
        self.assertEqual(self.call("POST", f"/api/place/{place}", {"postcode": "n19gu", "title": "Renamed"})[0], 200)   # no lookup needed
        self.call("DELETE", f"/api/place/{place}"); self.call("DELETE", f"/api/school/{mine}")
        with mock.patch.object(web.Handler, "is_local", lambda s: False):
            self.assertEqual(self.call("GET", "/api/schools")[0], 401)

    def test_calendar_file(self):
        self.call("POST", "/api/event", {"title": "Viewing, 2 High St", "date": "2027-01-10", "time": "14:30", "repeat": "weekly"})
        body = self.call("GET", "/calendar.ics")[1].decode()
        self.assertIn("DTSTART:20270110T143000", body)
        self.assertIn("SUMMARY:Viewing\\, 2 High St", body)

    def test_savings_rates(self):
        def rows():
            return {x["key"]: x for x in json.loads(self.call("GET", "/api/state")[1])["savings"]["rows"]}
        key, page = "marcus:1 year fixed", b"<p>1 Year Fixed Rate Saver</p><b>5.05% AER</b> Online Savings Account 3.9% AER. A higher rate when you don't. 4.25% AER"
        start = rows()[key]["rate"]
        with mock.patch.object(sources, "fetch", side_effect=lambda u, *a: b"User-agent: *\nAllow: /" if u.endswith("robots.txt") else page) as got:
            self.assertEqual(self.app.read_rates(), (0, 0))      # nothing is read until a bank is switched on
            self.assertFalse(got.called)
            self.assertEqual(self.call("POST", "/api/rate-site", {"bank_id": "nowhere", "on": True})[0], 400)
            self.assertEqual(self.call("POST", "/api/rate-site", {"bank_id": "marcus", "on": True})[0], 200)
            self.assertEqual(json.loads(self.call("POST", "/api/rates", {})[1]), {"read": 1, "problems": 0})
        self.assertEqual(rows()[key]["rate"], 5.05)
        for answer, why in ((b"User-agent: *\nDisallow: /", "allow"), (urllib.error.HTTPError("", 403, "no", {}, None), "allow")):
            with mock.patch.object(sources, "fetch", side_effect=[answer] * 2):
                self.assertEqual(self.app.read_rates(), (1, 1))
            self.assertIn(why, self.app.store.get("rate_sites")["marcus"]["error"])
        self.assertEqual(rows()[key]["rate"], 5.05)      # the last rate seen is kept
        with mock.patch.object(sources, "fetch", side_effect=lambda u, *a: b"User-agent: *\nDisallow: /" if u.endswith("robots.txt") else page):
            self.call("POST", "/api/rate-site", {"bank_id": "marcus", "on": True, "agreed": True})
            self.assertEqual(self.app.read_rates(), (1, 0))      # the company's own permission outranks its general rules
        with mock.patch.object(sources, "fetch", side_effect=urllib.error.HTTPError("", 403, "no", {}, None)), mock.patch.object(savings, "through_browser") as edge:
            self.assertEqual(self.app.read_rates(), (1, 1))      # but being turned away is final
            self.assertFalse(edge.called)
        self.call("POST", "/api/rate", {"key": key, "rate": "4.6"})
        self.call("POST", "/api/rate", {"key": key, "rate": "4.7"})      # replaces, never doubles
        self.assertEqual((rows()[key]["rate"], len(self.app.store.items("rate"))), (4.7, 1))
        self.call("DELETE", f"/api/rate/{rows()[key]['item']}")
        self.assertEqual(rows()[key]["rate"], 5.05)
        self.assertEqual(self.call("POST", "/api/rate", {"bank_id": "coventry", "name": "Bond", "kind": "fixed", "rate": "4.7"})[0], 400)      # no length
        mine = json.loads(self.call("POST", "/api/rate", {"bank_id": "coventry", "name": "Bond", "kind": "fixed", "rate": "4.7", "months": "24"})[1])["id"]
        self.assertEqual(rows()[f"own:{mine}"]["months"], 24)
        self.call("DELETE", f"/api/rate/{mine}"); self.call("POST", "/api/rate-site", {"bank_id": "marcus", "on": False})
        self.assertEqual(self.app.store.get("rate_sites"), {})
        self.assertGreater(start, 0)

    def test_refresh_survives_failures(self):
        with mock.patch.object(sources, "fetch", side_effect=OSError("offline")):
            before = self.app.banks()["lloyds"]["result"]["score"]
            self.app.refresh()
        self.assertEqual(self.app.banks()["lloyds"]["result"]["score"], before)
        self.assertTrue(any(not r["ok"] for r in self.app.store.get("refresh")["results"]))


if __name__ == "__main__":
    unittest.main()
