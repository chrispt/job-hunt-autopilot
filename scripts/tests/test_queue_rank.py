"""queue_rank.py: track and title tiers, newest-first order, the cold Enablement packet gate,
and the weekly warm AI PM target."""
import json
import os
import sys
import unittest
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import queue_rank  # noqa: E402
from normalize import side_tracks  # noqa: E402

ROOT = os.path.dirname(HERE)
with open(os.path.join(ROOT, "data", "screens.json"), encoding="utf-8") as fh:
    SCREENS = json.load(fh)
CFG = queue_rank.load_ranking(SCREENS)
SIDE = side_tracks(SCREENS)
TODAY = date(2026, 12, 3)  # a Thursday


def row(company, role, track=None, created="2026-12-01T10:00:00Z", priority="🥈 AI-Adjacent", **kw):
    r = {"Company": company, "Role": role, "Created": created, "Priority": priority}
    if track:
        r["Track"] = track
    r.update(kw)
    return r


def order(rows):
    return [r["Company"] for r in queue_rank.rank(rows, CFG, TODAY, SIDE)]


class Tiers(unittest.TestCase):
    def test_track_order(self):
        rows = [row("E", "Customer Enablement Lead", "Enablement"),
                row("O", "Product Manager", "PM Lifecycle"),
                row("A", "AI Product Manager", "AI PM")]
        self.assertEqual(order(rows), ["A", "O", "E"])

    def test_blank_track_falls_back_to_title(self):
        self.assertEqual(queue_rank.track_tier(None, "Generative AI Product Manager", CFG), 0)
        self.assertEqual(queue_rank.track_tier("", "Customer Education Program Manager", CFG), 2)
        self.assertEqual(queue_rank.track_tier(None, "AI Adoption Manager", CFG), 2)
        self.assertEqual(queue_rank.track_tier(None, "Technical Program Manager", CFG), 1)
        self.assertEqual(queue_rank.track_tier(None, "Maintenance Product Manager", CFG), 1)

    def test_set_track_beats_title(self):
        self.assertEqual(queue_rank.track_tier("PM Lifecycle", "AI Product Manager", CFG), 1)

    def test_director_is_demoted_not_dropped(self):
        rows = [row("D", "Director, AI Product", "AI PM", created="2026-12-02T10:00:00Z"),
                row("M", "AI Product Manager", "AI PM", created="2026-11-20T10:00:00Z")]
        self.assertEqual(order(rows), ["M", "D"])
        self.assertEqual(len(queue_rank.rank(rows, CFG, TODAY, SIDE)), 2)

    def test_level_words(self):
        for t in ["Senior Product Manager", "Sr. PM", "Principal PM", "Staff PM", "Product Lead",
                  "Head of Product", "Director of Product"]:
            self.assertEqual(queue_rank.title_tier(t, CFG), 1, t)
        for t in ["Product Manager", "Leader of Teams", "Staffing Platform PM", "Manager, AI Programs"]:
            self.assertEqual(queue_rank.title_tier(t, CFG), 0, t)

    def test_newest_first_within_tier(self):
        rows = [row("old", "AI PM", "AI PM", created="2026-11-01T10:00:00Z", priority="🥇 AI-Centric"),
                row("new", "AI PM", "AI PM", created="2026-12-02T10:00:00Z", priority="🥉 General PM"),
                row("mid", "AI PM", "AI PM", created="2026-11-20T10:00:00Z")]
        self.assertEqual(order(rows), ["new", "mid", "old"])

    def test_priority_breaks_created_ties(self):
        rows = [row("b", "PM", created="2026-12-02T10:00:00Z", priority="🥉 General PM"),
                row("a", "PM", created="2026-12-02T10:00:00Z", priority="🥇 AI-Centric")]
        self.assertEqual(order(rows), ["a", "b"])

    def test_standout_promoted_only_within_its_tier(self):
        rows = [row("plain-ai", "AI PM", "AI PM", created="2026-12-02T10:00:00Z"),
                row("star-ai", "AI PM", "AI PM", created="2026-11-01T10:00:00Z", standout=True),
                row("star-enable", "Enablement Manager", "Enablement", standout=True, Source="Referral")]
        self.assertEqual(order(rows), ["star-ai", "plain-ai", "star-enable"])

    def test_side_track_left_out(self):
        rows = [row("Example Mart", "Sales", "Side Gig"), row("A", "AI PM", "AI PM")]
        self.assertEqual(order(rows), ["A"])


class PacketGate(unittest.TestCase):
    def test_cold_enablement_ineligible(self):
        r = queue_rank.classify(row("E", "Enablement Manager", "Enablement"), CFG, TODAY)
        self.assertFalse(r["packet_eligible"])
        self.assertEqual(r["track_only_reason"], "cold Enablement, no warm path")

    def test_warm_enablement_eligible(self):
        r = queue_rank.classify(row("E", "Enablement Manager", "Enablement",
                                    Notes="Referral hold: ask sent 2026-12-01, apply by 2026-12-04 (Pat)"),
                                CFG, TODAY)
        self.assertTrue(r["packet_eligible"])
        self.assertTrue(r["warm"])

    def test_owed_ask_is_a_path_but_not_warm(self):
        r = queue_rank.classify(row("E", "Enablement Manager", "Enablement",
                                    Notes="Referral ask drafted 2026-12-02 (Pat)"), CFG, TODAY)
        self.assertTrue(r["packet_eligible"])
        self.assertFalse(r["warm"])

    def test_source_referral_with_owed_ask_is_cold(self):
        r = queue_rank.classify(row("E", "PM", "AI PM", Source="Referral",
                                    Notes="Referral ask drafted 2026-12-02 (Pat)"), CFG, TODAY)
        self.assertFalse(r["warm"])

    def test_known_contact_marker_counts(self):
        r = queue_rank.classify(row("E", "Enablement Manager", "Enablement",
                                    warm_signals=["hiring_team_contact"]), CFG, TODAY)
        self.assertTrue(r["packet_eligible"])

    def test_non_enablement_always_eligible(self):
        r = queue_rank.classify(row("O", "PM", "PM Lifecycle"), CFG, TODAY)
        self.assertTrue(r["packet_eligible"])

    def test_config_can_reopen_cold_enablement(self):
        cfg = {**CFG, "cold_enablement_packets": True}
        r = queue_rank.classify(row("E", "Enablement Manager", "Enablement"), cfg, TODAY)
        self.assertTrue(r["packet_eligible"])


class ReferralAttribution(unittest.TestCase):
    """2026-12-11: referral-match wrote a lowercase "Known contact: ... referral ask drafted"
    line that notion_rows did not read, so queue_rank counted the row warm; a denied refer.me
    request on a Source = Referral row counted warm too."""
    LEGACY = "Known contact: Pat Doe (Director CX, Acme) \u2014 referral ask drafted 2026-12-02."
    SENT = "Known contact: Pat Doe (Director CX, Acme).<br />Referral ask drafted 2026-12-02 (Pat Doe)<br />"            "Referral hold: ask sent 2026-12-03, apply by 2026-12-08 (Pat Doe)"

    def c(self, **kw):
        return queue_rank.classify(row("A", "AI PM", "AI PM", **kw), CFG, TODAY)

    def test_legacy_draft_line_is_drafted_not_warm(self):
        r = self.c(Notes=self.LEGACY)
        self.assertFalse(r["warm"])
        self.assertTrue(r["warm_path"])
        self.assertEqual(r["warm_state"], "drafted")

    def test_usable_contact_without_an_ask_is_a_path_not_warm(self):
        r = self.c(Notes="Known contact: Pat Doe (Director CX, Acme).")
        self.assertEqual((r["warm"], r["warm_path"], r["warm_state"]), (False, True, "contact"))

    def test_confirmed_send_is_warm(self):
        r = self.c(Notes=self.SENT, Source="Referral")
        self.assertEqual((r["warm"], r["warm_state"]), (True, "sent"))
        self.assertIn("Pat Doe", r["warm_reason"])

    def test_received_referral_is_warm(self):
        r = self.c(Notes=self.SENT + "<br />Referral received 2026-12-04: link")
        self.assertEqual((r["warm"], r["warm_state"]), (True, "sent"))
        self.assertIn("received", r["warm_reason"])

    def test_owner_hold_lift_after_an_owed_ask_is_not_warm(self):
        r = self.c(Notes="Referral ask drafted 2026-12-02 (Pat Doe)<br />Referral hold lifted 2026-12-03: not asking")
        self.assertFalse(r["warm"])

    def test_owner_hold_lift_after_a_send_stays_warm(self):
        r = self.c(Notes=self.SENT + "<br />Referral hold lifted 2026-12-05: apply now")
        self.assertTrue(r["warm"])

    def test_denied_refer_me_on_a_source_referral_row_is_not_warm(self):
        r = self.c(Source="Referral", Notes="Refer.me request sent 2026-12-01 \u2014 status: denied.")
        self.assertEqual((r["warm"], r["warm_state"]), (False, "denied"))
        self.assertFalse(r["warm_path"])

    def test_denial_does_not_cancel_a_real_send(self):
        r = self.c(Source="Referral", Notes="Refer.me request sent 2026-12-01 \u2014 status: denied.<br />" + self.SENT)
        self.assertTrue(r["warm"])

    def test_sparse_source_referral_keeps_current_behavior(self):
        for notes in (None, "", "Remote role, scored 61."):
            r = self.c(Source="Referral", Notes=notes)
            self.assertEqual((r["warm"], r["warm_state"]), (True, "source_referral"), repr(notes))

    def test_legacy_draft_on_a_source_referral_row_is_not_silently_downgraded(self):
        r = self.c(Source="Referral", Notes=self.LEGACY)
        self.assertEqual((r["warm"], r["warm_state"]), (True, "source_referral"))

    def test_modern_owed_ask_on_a_source_referral_row_stays_cold(self):
        r = self.c(Source="Referral", Notes="Referral ask drafted 2026-12-02 (Pat Doe)")
        self.assertEqual((r["warm"], r["warm_state"]), (False, "drafted"))

    def test_weekly_target_counts_only_the_sent_one(self):
        rows = [row("legacy", "AI PM", "AI PM", Notes=self.LEGACY, **{"Date Applied": "2026-12-01"}),
                row("sent", "AI PM", "AI PM", Notes=self.SENT, **{"Date Applied": "2026-12-01"}),
                row("denied", "AI PM", "AI PM", Source="Referral", Notes="Refer.me request sent 2026-11-20 \u2014 status: denied.",
                    **{"Date Applied": "2026-12-01"})]
        res = queue_rank.weekly_target(rows, CFG, TODAY, SIDE)
        self.assertEqual([r["company"] for r in res["rows"]], ["sent"])


class WeeklyTarget(unittest.TestCase):
    WARM = "Referral hold: ask sent 2026-11-25, apply by 2026-11-30 (Pat)"

    def test_week_bounds(self):
        self.assertEqual(queue_rank.week_bounds(date(2026, 12, 3)), (date(2026, 11, 30), date(2026, 12, 6)))
        self.assertEqual(queue_rank.week_bounds(date(2026, 12, 6)), (date(2026, 11, 30), date(2026, 12, 6)))
        self.assertEqual(queue_rank.week_bounds(date(2026, 11, 30)), (date(2026, 11, 30), date(2026, 12, 6)))

    def test_counts_across_monday_boundary(self):
        rows = [row("sun", "AI PM", "AI PM", Notes=self.WARM, **{"Date Applied": "2026-11-29"}),
                row("mon", "AI PM", "AI PM", Notes=self.WARM, **{"Date Applied": "2026-11-30"}),
                row("wed", "AI PM", "AI PM", Notes=self.WARM, **{"Date Applied": "2026-12-02", "Status": "Rejected"})]
        res = queue_rank.weekly_target(rows, CFG, TODAY, SIDE)
        self.assertEqual(res["count"], 2)
        self.assertTrue(res["met"])
        self.assertEqual({r["company"] for r in res["rows"]}, {"mon", "wed"})

    def test_cold_and_non_ai_pm_do_not_count(self):
        rows = [row("cold", "AI PM", "AI PM", **{"Date Applied": "2026-12-01"}),
                row("warm-enable", "Enablement", "Enablement", Notes=self.WARM, **{"Date Applied": "2026-12-01"})]
        self.assertEqual(queue_rank.weekly_target(rows, CFG, TODAY, SIDE)["count"], 0)

    def test_unsent_ask_is_not_warm(self):
        rows = [row("owed", "AI PM", "AI PM", Notes="Referral ask drafted 2026-11-29 (Pat)",
                    Source="Referral", **{"Date Applied": "2026-12-01"})]
        res = queue_rank.weekly_target(rows, CFG, TODAY, SIDE)
        self.assertEqual(res["count"], 0)
        self.assertFalse(res["met"])

    def test_target_comes_from_config(self):
        self.assertEqual(queue_rank.weekly_target([], CFG, TODAY, SIDE)["target"], 2)
        cfg = {**CFG, "targets": {"warm_ai_pm_per_week": 5}}
        self.assertEqual(queue_rank.weekly_target([], cfg, TODAY, SIDE)["target"], 5)


if __name__ == "__main__":
    unittest.main()
