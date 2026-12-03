"""Side-track rows (Track = Side Gig, added 2026-11-18) stay out of PM metrics, the queue,
the PM screens and the age-out pass, but remain readable on request."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from io import StringIO

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import age_out  # noqa: E402
import notion_rows  # noqa: E402
from normalize import DEFAULT_SIDE_TRACKS, row_side_track, side_tracks  # noqa: E402
from screen import Screener  # noqa: E402

ROOT = os.path.dirname(HERE)
TODAY = date(2026, 11, 18)


def screens():
    with open(os.path.join(ROOT, "data", "screens.json"), encoding="utf-8") as fh:
        return json.load(fh)


VIEW = {"results": [
    {"Company": "Example Mart", "Role": "Sales Consultant", "Status": "Applied", "Track": "Side Gig",
     "date:Date Applied:start": "2026-11-18"},
    {"Company": "Acme", "Role": "AI Product Manager", "Status": "Applied", "Track": "AI PM",
     "date:Date Applied:start": "2026-11-17"},
    {"Company": "Beta", "Role": "Technical PM", "Status": "Applied",
     "date:Date Applied:start": "2026-11-16"},
], "has_more": False}


def run_cli(args):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(VIEW, fh)
    try:
        buf = StringIO()
        with redirect_stdout(buf):
            notion_rows.main([fh.name, "--today", TODAY.isoformat()] + args)
        return buf.getvalue()
    finally:
        os.remove(fh.name)


class Config(unittest.TestCase):
    def test_screens_json_lists_side_gig(self):
        self.assertIn("Side Gig", side_tracks(screens()))

    def test_missing_config_falls_back_to_default(self):
        self.assertEqual(side_tracks(None), DEFAULT_SIDE_TRACKS)
        self.assertEqual(side_tracks({}), DEFAULT_SIDE_TRACKS)

    def test_row_side_track_keys(self):
        self.assertEqual(row_side_track({"Track": "Side Gig"}), "Side Gig")
        self.assertEqual(row_side_track({"track": "Side Gig"}), "Side Gig")
        self.assertEqual(row_side_track({"side_track": "Side Gig"}), "Side Gig")
        self.assertIsNone(row_side_track({"Track": "AI PM"}))
        self.assertIsNone(row_side_track({"Track": None}))
        self.assertIsNone(row_side_track({}))


class NotionRows(unittest.TestCase):
    def test_default_leaves_side_tracks_out(self):
        out = json.loads(run_cli(["--json", "--fields", "Company,Status"]))
        self.assertEqual([r["Company"] for r in out["rows"]], ["Acme", "Beta"])
        self.assertEqual(out["side_track_rows"], {"Side Gig": 1})
        self.assertFalse(out["side_tracks_included"])

    def test_include_keeps_and_tags(self):
        out = json.loads(run_cli(["--json", "--fields", "Company", "--include-side-tracks"]))
        self.assertEqual(len(out["rows"]), 3)
        self.assertEqual(out["rows"][0]["side_track"], "Side Gig")
        self.assertNotIn("side_track", out["rows"][1])

    def test_count_excludes_side_tracks(self):
        out = json.loads(run_cli(["--count"]))
        self.assertEqual(out["rows"], 2)
        self.assertEqual(out["side_track_rows"], {"Side Gig": 1})
        out = json.loads(run_cli(["--count", "--include-side-tracks"]))
        self.assertEqual(out["rows"], 3)

    def test_text_mode_says_what_was_left_out(self):
        txt = run_cli(["--fields", "Company"])
        self.assertNotIn("Example Mart", txt)
        self.assertIn("left out: 1 Side Gig", txt)

    def test_limit_counts_pm_rows_only(self):
        rows, _, _ = notion_rows.compact(VIEW, ["Company"], TODAY, limit=1, exclude_tracks=DEFAULT_SIDE_TRACKS)
        self.assertEqual([r["Company"] for r in rows], ["Acme"])

    def test_compact_default_is_unfiltered(self):
        # library callers that pass no tracks see every row, as before
        rows, _, _ = notion_rows.compact(VIEW, ["Company"], TODAY)
        self.assertEqual(len(rows), 3)


class Ranking(unittest.TestCase):
    """Track is a default field so queue_rank.py can tier rows; Side Gig stays out of the rank."""
    def test_track_is_a_default_field(self):
        self.assertIn("Track", notion_rows.DEFAULT_FIELDS)

    def test_compact_carries_track_and_warm_signals(self):
        obj = {"results": [{"Company": "Acme", "Role": "AI PM", "Track": "AI PM", "Created": "2026-11-17T00:00:00Z",
                            "Notes": "x" * 400 + " Known contact: Pat (Dir) referral ask drafted 2026-11-01"}]}
        rows, _, _ = notion_rows.compact(obj, notion_rows.DEFAULT_FIELDS + ["Notes"], TODAY, referral=True)
        self.assertEqual(rows[0]["Track"], "AI PM")
        self.assertIn("known_contact", rows[0]["warm_signals"])
        self.assertEqual(len(rows[0]["Notes"]), 300)
        full, _, _ = notion_rows.compact(obj, ["Notes"], TODAY, full_notes=True)
        self.assertGreater(len(full[0]["Notes"]), 300)

    def test_queue_rank_leaves_side_tracks_out(self):
        import queue_rank
        cfg = queue_rank.load_ranking(screens())
        rows = [{"Company": "Example Mart", "Role": "Sales", "Track": "Side Gig"},
                {"Company": "Acme", "Role": "AI PM", "Track": "AI PM"}]
        out = queue_rank.rank(rows, cfg, TODAY, side_tracks(screens()))
        self.assertEqual([r["Company"] for r in out], ["Acme"])


class Screen(unittest.TestCase):
    def test_side_track_row_is_never_screened(self):
        s = Screener(screens(), set(), today=TODAY)
        # hourly pay far below the floor, from a hard-floor source: a PM row would be discarded
        row = {"title": "Sales Consultant", "company": "Example Mart", "salary": "$16 an hour",
               "source": "LinkedIn", "track": "Side Gig"}
        res = s.screen_all([row, {**row, "track": None}])
        self.assertEqual(res["counts"]["side_track"], 1)
        self.assertEqual(res["counts"]["discard"], 1)
        self.assertEqual(res["side_track"][0]["rules"], ["side-track:Side Gig"])


class AgeOut(unittest.TestCase):
    def test_side_track_rows_are_set_aside(self):
        rows = [{"Company": "Example Club", "Role": "Cashier", "Match %": None, "side_track": "Side Gig"},
                {"Company": "A", "Role": "PM", "Match %": 60, "Job URL": "u", "url": "n"}]
        pm, side = age_out.drop_side_tracks(rows, DEFAULT_SIDE_TRACKS)
        self.assertEqual([r["Company"] for r in pm], ["A"])
        self.assertEqual(side[0]["action"], "leave_untouched")
        direct, borderline = age_out.split(pm, 70)
        self.assertEqual(len(direct), 1)


if __name__ == "__main__":
    unittest.main()
