"""company_size.py: band mapping, the backfill todo and plan, and the interview-rate report."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import company_size as cs  # noqa: E402

ROOT = os.path.dirname(HERE)
with open(os.path.join(ROOT, "data", "screens.json"), encoding="utf-8") as fh:
    CFG = cs.load_config(json.load(fh))


def row(company, size=None, source=None, applied="2026-11-01", **kw):
    r = {"Company": company, "Role": "Product Manager", "Status": "Applied", "Date Applied": applied,
         "url": "https://notion.example/" + company.replace(" ", "-") + "-" + str(kw.pop("n", 1))}
    if size:
        r["Company Size"] = size
    if source:
        r["Size Source"] = source
    r.update(kw)
    return r


class BandFor(unittest.TestCase):
    def test_config_matches_defaults(self):
        self.assertEqual(cs.band_names(CFG), ["1-50", "51-200", "201-1000", "1001-5000", "5001-10000", "10001+"])
        self.assertEqual(CFG["bands"], cs.DEFAULT_CONFIG["bands"])

    def test_integer_boundaries(self):
        for n, band in [(1, "1-50"), (50, "1-50"), (51, "51-200"), (200, "51-200"), (201, "201-1000"),
                        (1000, "201-1000"), (1001, "1001-5000"), (5000, "1001-5000"), (5001, "5001-10000"),
                        (10000, "5001-10000"), (10001, "10001+"), (250000, "10001+")]:
            self.assertEqual(cs.band_for(n, CFG), band, n)
        self.assertIsNone(cs.band_for(0, CFG))
        self.assertIsNone(cs.band_for(-5, CFG))

    def test_source_text(self):
        for text, band in [
            ("1,001-5,000 employees", "1001-5000"),
            ("5,001 to 10,000", "5001-10000"),
            ("10,000+", "10001+"),
            ("10,001+ employees", "10001+"),
            ("more than 10,000", "10001+"),
            ("10K+", "10001+"),
            ("51-200 employees", "51-200"),
            ("1001-5000", "1001-5000"),
            ("201-1,000", "201-1000"),
            ("about 3,400 employees", "1001-5000"),
            ("3400", "1001-5000"),
            ("fewer than 50", "1-50"),
            ("1 to 50", "1-50"),
            ("5,001\u201310,000", "5001-10000"),
        ]:
            self.assertEqual(cs.band_for(text, CFG), band, text)

    def test_linkedin_finer_buckets(self):
        for text, band in [("2-10 employees", "1-50"), ("11-50 employees", "1-50"),
                           ("201-500 employees", "201-1000"), ("501-1,000 employees", "201-1000")]:
            self.assertEqual(cs.band_for(text, CFG), band, text)

    def test_shared_edges_read_as_the_upper_band(self):
        self.assertEqual(cs.band_for("50-200", CFG), "51-200")
        self.assertEqual(cs.band_for("1000 to 5000", CFG), "1001-5000")

    def test_straddling_and_garbage(self):
        for text in ["100-500", "40 to 60", "500+", "1,000+", "under 500", "", "   ", "unknown", "midsize",
                     "5000-100", "10 20 30", None, True]:
            self.assertIsNone(cs.band_for(text, CFG), text)


class Todo(unittest.TestCase):
    def test_grouping_ignores_suffix_and_rejection_prefix(self):
        out = cs.todo([row("Acme Inc"), row("\u274c Acme", n=2)], CFG)
        self.assertEqual(len(out["lookup"]), 1)
        self.assertEqual(out["lookup"][0]["key"], "acme")
        self.assertEqual(out["lookup"][0]["company"], "Acme Inc")
        self.assertEqual(out["lookup"][0]["applications"], 2)
        self.assertEqual(len(out["lookup"][0]["urls"]), 2)

    def test_side_tracks_and_unapplied_rows_dropped(self):
        rows = [row("Acme"), row("Initech", Track="Side Gig"), row("Globex", applied=None)]
        out = cs.todo(rows, CFG)
        self.assertEqual([e["key"] for e in out["lookup"]], ["acme"])
        self.assertEqual(out["summary"]["side_track_rows_skipped"], 1)
        self.assertEqual(out["summary"]["rows_without_date_applied_skipped"], 1)
        self.assertEqual(len(cs.todo(rows, CFG, applied_only=False)["lookup"]), 2)

    def test_propagate_takes_the_best_source(self):
        rows = [row("Acme", "51-200", "Estimate"), row("Acme LLC", "51-200", "LinkedIn", n=2), row("Acme", n=3)]
        out = cs.todo(rows, CFG)
        self.assertEqual(out["lookup"], [])
        self.assertEqual(len(out["propagate"]), 1)
        p = out["propagate"][0]
        self.assertEqual((p["band"], p["source"], len(p["urls"])), ("51-200", "LinkedIn", 1))

    def test_conflict_is_listed_and_not_propagated(self):
        rows = [row("Globex", "51-200", "Indeed"), row("Globex Corp", "201-1000", "LinkedIn", n=2), row("Globex", n=3)]
        out = cs.todo(rows, CFG)
        self.assertEqual(out["propagate"], [])
        self.assertEqual(sorted(out["conflicts"][0]["bands"]), ["201-1000", "51-200"])

    def test_interviewed_companies_come_first(self):
        rows = [row("Acme"), row("Acme", n=2), row("Initech", Status="Rejected", **{"Interview Date": "2026-10-02"}),
                row("Globex", Status="Interviewing")]
        out = cs.todo(rows, CFG)
        self.assertEqual([e["key"] for e in out["lookup"]], ["globex", "initech", "acme"])
        self.assertTrue(out["lookup"][0]["interviewed"])
        self.assertFalse(out["lookup"][2]["interviewed"])

    def test_reads_notion_rows_wrapper(self):
        self.assertEqual(len(cs.todo({"rows": [row("Acme")], "has_more": False}, CFG)["lookup"]), 1)


class Plan(unittest.TestCase):
    ROWS = [row("Acme Inc"), row("Acme", n=2), row("Initech"), row("Globex", "1-50", "Posting"), row("Globex", n=2),
            row("Umbrella")]
    LEDGER = {"Acme": {"band": "1001-5000", "source": "Indeed", "raw": "1,001 to 5,000", "matched_name": "Acme",
                       "as_of": "2026-12-05"},
              "initech": {"source": "LinkedIn", "raw": "201-500 employees"}}

    def test_payloads_touch_only_the_two_properties(self):
        out = cs.plan(cs.todo(self.ROWS, CFG), self.LEDGER, CFG, chunk=2)
        self.assertEqual(out["updates"], 4)
        self.assertEqual([len(c) for c in out["chunks"]], [2, 2])
        for u in (u for c in out["chunks"] for u in c):
            self.assertEqual(sorted(u["properties"]), ["Company Size", "Size Source"])
        by_company = {u["company"]: u["properties"] for c in out["chunks"] for u in c}
        self.assertEqual(by_company["Acme Inc"], {"Company Size": "1001-5000", "Size Source": "Indeed"})
        self.assertEqual(by_company["Initech"], {"Company Size": "201-1000", "Size Source": "LinkedIn"})
        self.assertEqual(by_company["Globex"], {"Company Size": "1-50", "Size Source": "Posting"})
        self.assertEqual(out["missing"], ["Umbrella"])

    def test_invalid_ledger_entries_are_reported_not_written(self):
        ledger = {"Acme": {"band": "big", "source": "Indeed"}, "Initech": {"raw": "100-500", "source": "Indeed"},
                  "Umbrella": {"band": "1-50", "source": "A friend"}}
        out = cs.plan(cs.todo(self.ROWS, CFG), ledger, CFG)
        self.assertEqual(sorted(e["company"] for e in out["invalid"]), ["Acme Inc", "Initech", "Umbrella"])
        self.assertEqual(out["updates"], 1)  # only the Globex propagate row

    def test_second_run_after_the_writes_emits_nothing(self):
        first = cs.plan(cs.todo(self.ROWS, CFG), {**self.LEDGER, "Umbrella": {"band": "1-50", "source": "Estimate"}}, CFG)
        applied = {u["url"]: u["properties"] for c in first["chunks"] for u in c}
        rows = [{**r, **applied.get(r["url"], {})} for r in self.ROWS]
        again = cs.plan(cs.todo(rows, CFG), self.LEDGER, CFG)
        self.assertEqual((again["updates"], again["chunks"], again["missing"]), (0, [], []))


AGG = [
    {"size": "1-50", "size_source": "LinkedIn", "path": "cold", "apps": 10, "interviews": 0},
    {"size": "51-200", "size_source": "Indeed", "path": "cold", "apps": 18, "interviews": 1},
    {"size": "51-200", "size_source": "LinkedIn", "path": "warm", "apps": 4, "interviews": 1},
    {"size": "10001+", "size_source": "Posting", "path": "warm", "apps": 30, "interviews": 3},
    {"size": "10001+", "size_source": "Estimate", "path": "cold", "apps": 6, "interviews": 1},
    {"size": "201-1000", "size_source": None, "path": "cold", "apps": 2, "interviews": 0},
    {"size": "(unknown)", "size_source": None, "path": "cold", "apps": 9, "interviews": 1},
]


class Report(unittest.TestCase):
    def setUp(self):
        self.rep = cs.build_report(AGG, CFG, "2026-12-05T07:02-05:00")
        self.bands = {b["band"]: b for b in self.rep["bands"]}

    def test_wilson_interval(self):
        lo, hi = cs.wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.2775, places=3)
        lo, hi = cs.wilson(3, 30)
        self.assertAlmostEqual(lo, 0.0346, places=3)
        self.assertAlmostEqual(hi, 0.2562, places=3)
        self.assertEqual(cs.wilson(0, 0), (None, None))

    def test_sourced_bands_are_the_headline(self):
        self.assertEqual([b["band"] for b in self.rep["bands"]], cs.band_names(CFG))
        b = self.bands["51-200"]
        self.assertEqual((b["apps"], b["interviews"], b["warm"]), (22, 2, 4))
        self.assertEqual(self.bands["10001+"]["apps"], 30)  # the 6 estimated rows are not in the headline
        self.assertEqual(self.bands["201-1000"]["apps"], 0)

    def test_min_n_marking(self):
        self.assertTrue(self.bands["1-50"]["too_few"])
        self.assertFalse(self.bands["51-200"]["too_few"])
        self.assertFalse(self.bands["10001+"]["too_few"])

    def test_estimate_and_unknown_rows_and_totals_reconcile(self):
        est, unk, tot = self.rep["estimate"], self.rep["unknown"], self.rep["applied_total"]
        self.assertEqual((est["apps"], est["interviews"], est["without_source"]), (8, 1, 2))
        self.assertEqual((unk["apps"], unk["interviews"]), (9, 1))
        self.assertEqual(tot["apps"], sum(r["apps"] for r in AGG))
        self.assertEqual(tot["interviews"], sum(r["interviews"] for r in AGG))
        self.assertEqual(self.rep["sourced_total"]["apps"] + est["apps"] + unk["apps"], tot["apps"])
        self.assertEqual(self.rep["coverage"], {"sized": 70, "sourced": 62, "estimated": 8, "of": 79})

    def test_collapsed_table_when_a_band_is_thin(self):
        self.assertEqual([(g["label"], g["apps"], g["interviews"]) for g in self.rep["collapsed"]],
                         [("Up to 200", 32, 2), ("201-5,000", 0, 0), ("5,001+", 30, 3)])
        full = [{"size": n, "size_source": "Indeed", "path": "cold", "apps": 20, "interviews": 1}
                for n in cs.band_names(CFG)]
        self.assertEqual(cs.build_report(full, CFG)["collapsed"], [])

    def test_text_output(self):
        text = cs.format_report(self.rep)
        self.assertIn("Data pulled: 2026-12-05T07:02-05:00", text)
        self.assertIn("too few to read", text)
        self.assertIn("2 of 22", text)
        self.assertIn("Coverage: 70 of 79 sized (62 sourced, 8 estimated).", text)
        self.assertIn("10,001+: 1 of 6", text)
        for label in ("Sourced total", "Estimate", "Unknown", "Applied total", "1,001-5,000"):
            self.assertIn(label, text)
        self.assertNotIn("\u2014", text)

    def test_freeze_writes_a_dated_file_and_will_not_overwrite(self):
        d = tempfile.mkdtemp()
        path = cs.freeze(self.rep, d)
        self.assertEqual(os.path.basename(path), "company-size-2026-12-05.json")
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["applied_total"]["apps"], 79)
        with self.assertRaises(SystemExit):
            cs.freeze(self.rep, d)
        cs.freeze(self.rep, d, force=True)
        with self.assertRaises(SystemExit):
            cs.freeze({**self.rep, "pulled": None}, d)


if __name__ == "__main__":
    unittest.main()
