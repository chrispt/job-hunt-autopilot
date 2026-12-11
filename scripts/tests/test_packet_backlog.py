"""queue_rank.py --submit-list, the packet backlog cap and the Needs the candidate gate (2026-12-11).

Background: 57 unsubmitted packets, 35+ older than 14 days, about half Enablement, and
apply-prep kept building three more per run. Reports on 12-08 and 12-10 listed rows apply-prep
had already declined (out-of-state hybrid, below the salary floor) as Top 3 picks."""
import json
import os
import re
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
TODAY = date(2026, 12, 11)
SENT = "Referral hold: ask sent 2026-12-09, apply by 2026-12-14 (Pat Doe)"


def pk(company, role="Product Manager", track=None, created="2026-12-01T10:00:00Z", packet="2026-12-05", **kw):
    r = {"Company": company, "Role": role, "Created": created, "Packet Ready": packet, "url": f"https://n/{company}"}
    if track:
        r["Track"] = track
    r.update(kw)
    return r


def names(res):
    return [x["company"] for x in res["submit_next"]]


def sl(rows, **kw):
    return queue_rank.submit_list(rows, CFG, TODAY, SIDE, **kw)


class Config(unittest.TestCase):
    def test_cap_is_ten_in_screens_json(self):
        self.assertEqual(SCREENS["ranking"]["packet_backlog_max"], 10)
        self.assertEqual(CFG["packet_backlog_max"], 10)

    def test_default_list_size_is_five(self):
        rows = [pk(f"c{i}") for i in range(8)]
        self.assertEqual(len(sl(rows)["submit_next"]), 5)
        self.assertEqual(len(sl(rows, top=3)["submit_next"]), 3)


class Ordering(unittest.TestCase):
    def test_warm_first_even_over_a_better_track(self):
        rows = [pk("enable", "Enablement Manager", "Enablement", Notes=SENT),
                pk("ai", "AI PM", "AI PM", created="2026-12-10T10:00:00Z")]
        self.assertEqual(names(sl(rows)), ["enable", "ai"])

    def test_track_then_newest_posting_then_oldest_packet(self):
        rows = [
            pk("ai-old", "AI PM", "AI PM", created="2026-12-01T10:00:00Z"),
            pk("other-new", "Product Manager", "PM Lifecycle", created="2026-12-10T10:00:00Z"),
            pk("ai-new", "AI PM", "AI PM", created="2026-12-09T10:00:00Z"),
            pk("ai-new-oldpacket", "AI PM", "AI PM", created="2026-12-09T10:00:00Z", packet="2026-11-20"),
            pk("enable", "Enablement Manager", "Enablement", created="2026-12-10T10:00:00Z"),
        ]
        self.assertEqual(names(sl(rows, top=10)),
                         ["ai-new-oldpacket", "ai-new", "ai-old", "other-new", "enable"])

    def test_senior_title_after_plain_title_in_the_same_track(self):
        rows = [pk("senior", "Senior Product Manager", "AI PM", created="2026-12-10T10:00:00Z"),
                pk("plain", "Product Manager", "AI PM", created="2026-12-02T10:00:00Z")]
        self.assertEqual(names(sl(rows)), ["plain", "senior"])

    def test_drafted_ask_is_not_warm_for_ordering(self):
        rows = [pk("owed", "Enablement Manager", "Enablement", Notes="Referral ask drafted 2026-12-08 (Pat Doe)"),
                pk("cold", "Product Manager", "PM Lifecycle")]
        self.assertEqual(names(sl(rows)), ["cold", "owed"])

    def test_reason_fields(self):
        res = sl([pk("w", "AI PM", "AI PM", Notes=SENT, created="2026-12-08T10:00:00Z")])
        r = res["submit_next"][0]
        self.assertTrue(r["warm"])
        self.assertEqual((r["days_old"], r["packet_age_days"]), (3, 6))
        self.assertIn("warm: ask sent 2026-12-09 (Pat Doe)", r["reason"])
        self.assertIn("AI PM track", r["reason"])
        self.assertIn("posted 3d ago", r["reason"])
        self.assertIn("packet 6d old", r["reason"])


class Exclusions(unittest.TestCase):
    def test_incomplete_packets_are_flagged_apart(self):
        rows = [pk("ok", "AI PM", "AI PM"),
                pk("nopdf", "AI PM", "AI PM", Notes="Packet incomplete 2026-12-06: PDF check pending (Word timed out)")]
        res = sl(rows)
        self.assertEqual(names(res), ["ok"])
        self.assertEqual([(x["company"], x["since"], x["reason"]) for x in res["packet_incomplete"]],
                         [("nopdf", "2026-12-06", "PDF check pending (Word timed out)")])
        self.assertEqual((res["packets_total"], res["packets_usable"]), (2, 1))

    def test_completed_after_incomplete_is_usable_again(self):
        rows = [pk("fixed", Notes="Packet incomplete 2026-12-06: PDF pending<br />Packet complete 2026-12-08")]
        self.assertEqual(names(sl(rows)), ["fixed"])

    def test_needs_decision_rows_are_excluded_and_listed(self):
        rows = [pk("ok", "AI PM", "AI PM"),
                pk("hybrid", "AI PM", "AI PM", Notes="Needs the candidate 2026-12-10: hybrid in Austin, needs a relocation")]
        res = sl(rows)
        self.assertEqual(names(res), ["ok"])
        self.assertEqual(res["needs_decision"][0]["reason"], "hybrid in Austin, needs a relocation")
        self.assertEqual(res["packets_usable"], 1)

    def test_needs_decision_from_the_compacted_row_field(self):
        rows = [pk("hybrid", needs_decision=True, needs_decision_reason="below floor", needs_decision_date="2026-12-10")]
        res = sl(rows)
        self.assertEqual(res["submit_next"], [])
        self.assertEqual(res["needs_decision"][0]["reason"], "below floor")

    def test_resolved_needs_decision_is_back_in_the_list(self):
        rows = [pk("back", Notes="Needs the candidate 2026-12-08: hybrid<br />Needs the candidate resolved 2026-12-09: apply")]
        self.assertEqual(names(sl(rows)), ["back"])

    def test_side_track_rows_are_left_out(self):
        self.assertEqual(sl([pk("Example Mart", "Sales", "Side Gig")])["packets_total"], 0)


class BacklogCap(unittest.TestCase):
    def test_under_the_cap(self):
        res = sl([pk(f"c{i}") for i in range(9)])
        self.assertEqual((res["packets_usable"], res["backlog_max"], res["at_cap"]), (9, 10, False))

    def test_at_the_cap(self):
        self.assertTrue(sl([pk(f"c{i}") for i in range(10)])["at_cap"])

    def test_incomplete_and_needs_decision_rows_do_not_count_toward_the_cap(self):
        rows = [pk(f"c{i}") for i in range(8)]
        rows += [pk("a", Notes="Packet incomplete 2026-12-06: no PDF"), pk("b", Notes="Needs the candidate 2026-12-10: floor")]
        res = sl(rows)
        self.assertEqual((res["packets_total"], res["packets_usable"], res["at_cap"]), (10, 8, False))

    def test_cap_follows_config(self):
        res = queue_rank.submit_list([pk(f"c{i}") for i in range(3)], {**CFG, "packet_backlog_max": 3}, TODAY, SIDE)
        self.assertTrue(res["at_cap"])


class NeedsDecisionGate(unittest.TestCase):
    def test_ranked_row_with_the_marker_is_not_packet_eligible(self):
        r = queue_rank.classify({"Company": "A", "Role": "AI PM", "Track": "AI PM",
                                 "Notes": "Needs the candidate 2026-12-10: hybrid in Austin"}, CFG, TODAY)
        self.assertFalse(r["packet_eligible"])
        self.assertEqual(r["packet_block_reason"], "decision")
        self.assertEqual(r["needs_decision_reason"], "hybrid in Austin")

    def test_decision_wins_over_track_only(self):
        r = queue_rank.classify({"Company": "A", "Role": "Enablement Manager", "Track": "Enablement",
                                 "Notes": "Needs the candidate 2026-12-10: floor"}, CFG, TODAY)
        self.assertEqual(r["packet_block_reason"], "decision")

    def test_track_only_reason_is_unchanged(self):
        r = queue_rank.classify({"Company": "E", "Role": "Enablement Manager", "Track": "Enablement"}, CFG, TODAY)
        self.assertEqual((r["packet_eligible"], r["packet_block_reason"]), (False, "track-only"))
        self.assertEqual(r["track_only_reason"], "cold Enablement, no warm path")

    def test_eligible_row_has_no_block_reason(self):
        r = queue_rank.classify({"Company": "A", "Role": "AI PM", "Track": "AI PM"}, CFG, TODAY)
        self.assertTrue(r["packet_eligible"])
        self.assertIsNone(r["packet_block_reason"])

    def test_render_names_the_decision(self):
        ranked = queue_rank.rank([{"Company": "A", "Role": "AI PM", "Track": "AI PM",
                                   "Notes": "Needs the candidate 2026-12-10: hybrid"}], CFG, TODAY, SIDE)
        self.assertIn("Needs the candidate: hybrid", queue_rank.render_rank(ranked))


class ReferralLists(unittest.TestCase):
    """The morning report leads with asks owed (days waiting), then holds due, then packets."""

    def test_owed_and_due_come_from_both_files_oldest_ask_first(self):
        packets = [pk("p1", Notes="Referral ask drafted 2026-12-09 (Ann Lee)"),
                   pk("p2", Notes="Referral hold: ask sent 2026-12-03, apply by 2026-12-08 (Bo Kim)")]
        ranked = [pk("r1", Notes="Referral ask drafted 2026-12-04 (Cy Ng)"), pk("p1", Notes="Referral ask drafted 2026-12-09 (Ann Lee)")]
        res = sl(packets, extra=ranked)
        self.assertEqual([(x["company"], x["days_waiting"]) for x in res["asks_owed"]], [("r1", 7), ("p1", 2)])
        self.assertEqual([x["company"] for x in res["holds_due"]], ["p2"])
        self.assertEqual(res["holds_due"][0]["apply_by"], "2026-12-08")

    def test_needs_decision_in_the_ranked_page_is_listed_once(self):
        ranked = [pk("r1", Notes="Needs the candidate 2026-12-10: floor")]
        packets = [pk("p1", Notes="Needs the candidate 2026-12-09: hybrid")]
        res = sl(packets, extra=ranked + packets)
        self.assertEqual(sorted(x["company"] for x in res["needs_decision"]), ["p1", "r1"])

    def test_legacy_draft_is_listed_as_owed_and_tagged(self):
        res = sl([pk("L", Notes="Known contact: Pat Doe (CX) - referral ask drafted 2026-12-01.")])
        self.assertTrue(res["asks_owed"][0]["legacy_format"])
        self.assertEqual(res["asks_owed"][0]["days_waiting"], 10)


class Cli(unittest.TestCase):
    def test_submit_list_cli_text_and_json(self):
        import tempfile
        from contextlib import redirect_stdout
        from io import StringIO
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "packets.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({"rows": [pk("a", "AI PM", "AI PM", Notes="Referral ask drafted 2026-12-09 (Ann Lee)"),
                                    pk("b", "AI PM", "AI PM", Notes="Packet incomplete 2026-12-06: no PDF")]}, fh)
            buf = StringIO()
            with redirect_stdout(buf):
                queue_rank.main([p, "--submit-list", "--today", "2026-12-11"])
            text = buf.getvalue()
            self.assertIn("Packets ready: 2 total, 1 usable (cap 10)", text)
            self.assertIn("Packet incomplete", text)
            self.assertIn("Asks owed: a | AI PM", text)
            buf = StringIO()
            with redirect_stdout(buf):
                queue_rank.main([p, "--submit-list", "--today", "2026-12-11", "--json", "--top", "1"])
            out = json.loads(buf.getvalue())
            self.assertEqual(len(out["submit_next"]), 1)
            self.assertFalse(out["at_cap"])


class SkillProse(unittest.TestCase):
    """The skills must call the scripts the way these tests lock in."""

    def read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
            return " ".join(fh.read().split())

    def test_sweep_pulls_carry_referral_state(self):
        t = self.read("skills", "daily-sweep", "SKILL.md")
        self.assertRegex(t, r'"⚙ Ranked queue" page 1 → `ranked\.json` \(`--referral --limit 25`')
        self.assertRegex(t, r'"⚙ Packets ready" → `packets\.json` \(`--referral`')

    def test_sweep_report_leads_with_asks_owed_then_holds_then_packets(self):
        t = self.read("skills", "daily-sweep", "SKILL.md")
        part3 = t[t.index("## Part 3: Throughput"):t.index("## Report layout")]
        i_owed, i_due, i_pk = (part3.index("**Referral asks owed**"), part3.index("**Holds due**"), part3.index("**Submit next**"))
        self.assertLess(i_owed, i_due)
        self.assertLess(i_due, i_pk)
        self.assertIn("--submit-list", part3)
        self.assertIn("--also runs/<date>/ranked.json", part3)

    def test_sweep_shows_top_five_and_a_total_not_the_full_packet_list(self):
        t = self.read("skills", "daily-sweep", "SKILL.md")
        self.assertIn("top 5", t)
        self.assertNotIn("each with \"packet ready N days, not applied\"", t)

    def test_sweep_has_a_needs_decision_batch(self):
        t = self.read("skills", "daily-sweep", "SKILL.md")
        self.assertIn("Needs the candidate", t)
        self.assertRegex(t, r"yes or no")

    def test_apply_prep_cap_and_declines(self):
        t = self.read("skills", "apply-prep", "SKILL.md")
        self.assertIn("packet_backlog_max", t)
        self.assertIn("PROPOSE", t)
        self.assertIn("Needs the candidate", t)
        self.assertIn("Packet incomplete", t)
        self.assertRegex(t, r"Packet Ready.{0,80}only (when|after).{0,80}PDF")

    def test_schema_documents_the_marker_convention(self):
        t = self.read("context", "notion-schema.md")
        self.assertIn("Needs the candidate <YYYY-MM-DD>: <reason>", t)
        self.assertIn("Needs the candidate resolved", t)
        self.assertIn("Packet incomplete", t)

    def test_referral_match_writes_the_apply_assist_markers(self):
        t = self.read("skills", "referral-match", "SKILL.md")
        self.assertIn("Referral ask drafted <date> (<Name>)", t)
        self.assertIn("Referral hold: ask sent <sent date>, apply by <sent date + 3 business days> (<Name>)", t)
        self.assertNotIn("Append to **Notes**: `Known contact: <Name> (<Title>) \u2014 referral ask drafted", t)
        self.assertIn("retired", t)


if __name__ == "__main__":
    unittest.main()
