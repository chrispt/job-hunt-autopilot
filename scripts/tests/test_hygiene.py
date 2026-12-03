"""hygiene.py: ghost nominations, the one final nudge, and owed mock rounds."""
import json
import os
import sys
import unittest
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import hygiene  # noqa: E402
from normalize import side_tracks  # noqa: E402

ROOT = os.path.dirname(HERE)
with open(os.path.join(ROOT, "data", "screens.json"), encoding="utf-8") as fh:
    SCREENS = json.load(fh)
SIDE = side_tracks(SCREENS)
DAYS = hygiene.ghost_days(SCREENS)
TODAY = date(2026, 12, 3)


def applied(applied_on, **kw):
    r = {"Company": "Acme", "Role": "PM", "Status": "Applied", "Date Applied": applied_on}
    r.update(kw)
    return r


def run(rows):
    return hygiene.classify(rows, TODAY, DAYS, SIDE)


class Ghost(unittest.TestCase):
    def test_threshold_is_30_days_from_config(self):
        self.assertEqual(DAYS, 30)

    def test_29_vs_30_days(self):
        self.assertEqual(run([applied("2026-11-04")])["ghost"], [])  # 29 days
        out = run([applied("2026-11-03")])["ghost"]  # 30 days
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["days_silent"], 30)

    def test_interview_date_exempts(self):
        self.assertEqual(run([applied("2026-10-01", **{"Interview Date": "2026-10-20"})])["ghost"], [])

    def test_open_referral_hold_exempts(self):
        notes = "Referral hold: ask sent 2026-11-30, apply by 2026-12-04 (Pat)"
        self.assertEqual(run([applied("2026-10-01", Notes=notes)])["ghost"], [])

    def test_owed_ask_does_not_exempt(self):
        notes = "Referral ask drafted 2026-10-01 (Pat)"
        self.assertEqual(len(run([applied("2026-10-01", Notes=notes)])["ghost"]), 1)

    def test_side_gig_excluded(self):
        self.assertEqual(run([applied("2026-10-01", Track="Side Gig")])["ghost"], [])

    def test_later_employer_contact_resets_clock(self):
        self.assertEqual(run([applied("2026-10-01", last_contact="2026-11-20")])["ghost"], [])

    def test_only_applied_rows(self):
        self.assertEqual(run([applied("2026-10-01", Status="Rejected")])["ghost"], [])


class FinalNudge(unittest.TestCase):
    def test_due_and_overdue(self):
        self.assertEqual(len(run([applied("2026-11-20", **{"Follow Up Date": "2026-12-03"})])["final_nudge"]), 1)
        self.assertEqual(len(run([applied("2026-11-20", **{"Follow Up Date": "2026-11-27"})])["final_nudge"]), 1)

    def test_not_yet_due(self):
        self.assertEqual(run([applied("2026-11-28", **{"Follow Up Date": "2026-12-04"})])["final_nudge"], [])

    def test_marker_makes_it_idempotent(self):
        r = applied("2026-11-20", **{"Follow Up Date": "2026-11-27"}, Notes="Final nudge drafted 2026-12-01")
        self.assertEqual(run([r])["final_nudge"], [])

    def test_no_follow_up_date(self):
        self.assertEqual(run([applied("2026-11-20")])["final_nudge"], [])

    def test_side_gig_excluded(self):
        r = applied("2026-11-20", Track="Side Gig", **{"Follow Up Date": "2026-11-27"})
        self.assertEqual(run([r])["final_nudge"], [])


class MockOwed(unittest.TestCase):
    def iv(self, when, notes=""):
        return {"Company": "Acme", "Role": "PM", "Status": "Interviewing", "Interview Date": when, "Notes": notes}

    def test_owed_without_a_line(self):
        self.assertEqual(len(run([self.iv("2026-12-08")])["mock_owed"]), 1)

    def test_past_interview_is_not_owed(self):
        self.assertEqual(run([self.iv("2026-12-02")])["mock_owed"], [])

    def test_line_for_this_interview_clears_it(self):
        n = "Mock round run 2026-12-04 (interview 2026-12-08)"
        self.assertEqual(run([self.iv("2026-12-08", n)])["mock_owed"], [])

    def test_second_round_owes_its_own_mock(self):
        n = "Mock round run 2026-11-25 (interview 2026-12-01)"
        self.assertEqual(len(run([self.iv("2026-12-09", n)])["mock_owed"]), 1)

    def test_plain_line_close_before_the_interview_counts(self):
        self.assertEqual(run([self.iv("2026-12-08", "Mock round run 2026-12-05")])["mock_owed"], [])
        self.assertEqual(len(run([self.iv("2026-12-20", "Mock round run 2026-12-05")])["mock_owed"]), 1)

    def test_only_interviewing_rows(self):
        r = self.iv("2026-12-08")
        r["Status"] = "Applied"
        self.assertEqual(run([r])["mock_owed"], [])


if __name__ == "__main__":
    unittest.main()
