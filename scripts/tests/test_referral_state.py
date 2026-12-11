import json, os, sys, tempfile, unittest
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import notion_rows
from notion_rows import referral_state

TODAY = date(2026, 11, 12)  # a Thursday


class ReferralState(unittest.TestCase):
    def test_no_referral_line(self):
        self.assertIsNone(referral_state("Remote CS role, scored 61.", TODAY))
        self.assertIsNone(referral_state(None, TODAY))

    def test_drafted_only_is_ask_owed(self):
        st = referral_state("Packet built.<br />Referral ask drafted 2026-11-10 (Pat Doe)", TODAY)
        self.assertEqual(st, {"state": "ask_owed", "contact": "Pat Doe", "drafted": "2026-11-10"})

    def test_sent_line_starts_the_hold(self):
        notes = ("Referral ask drafted 2026-11-10 (Pat Doe)<br />"
                 "Referral hold: ask sent 2026-11-11, apply by 2026-11-16 (Pat Doe)")
        st = referral_state(notes, TODAY)
        self.assertEqual(st["state"], "hold")
        self.assertEqual((st["drafted"], st["sent"], st["apply_by"]), ("2026-11-10", "2026-11-11", "2026-11-16"))

    def test_hold_due_on_or_after_apply_by(self):
        notes = "Referral hold: ask sent 2026-11-09, apply by 2026-11-12 (Pat Doe)"
        self.assertEqual(referral_state(notes, TODAY)["state"], "hold_due")

    def test_legacy_drafted_hold_is_still_ask_owed(self):
        """A pre-2026-11-12 'Referral hold: ask drafted' line never started a clock."""
        notes = "Referral hold: ask drafted 2026-10-26, apply by 2026-10-29 (Alex Kim, now Director CS). Posting live."
        st = referral_state(notes, TODAY)
        self.assertEqual(st, {"state": "ask_owed", "contact": "Alex Kim", "drafted": "2026-10-26", "legacy": True})

    def test_legacy_drafted_then_free_form_sent_is_a_hold(self):
        notes = ("Referral hold: ask drafted 2026-10-27, apply by 2026-10-30 (Sam Lee)<br />"
                 "Referral ask sent 2026-10-27 by text message to Sam Lee (shortened version).")
        st = referral_state(notes, date(2026, 10, 28))
        self.assertEqual(st["state"], "hold")
        self.assertEqual(st["contact"], "Sam Lee")
        self.assertEqual(st["apply_by"], "2026-10-30")  # Tue + 3 business days

    def test_computed_apply_by_skips_the_weekend(self):
        st = referral_state("Referral ask sent 2026-10-30 via LinkedIn DM.", date(2026, 11, 2))
        self.assertEqual(st["apply_by"], "2026-11-04")  # Fri + 3 business days = Wed

    def test_undated_sent_note_is_a_hold_without_a_date(self):
        notes = "Referral ask drafted 2026-10-29 (Sam Lee)<br />Referral ask sent 2:59 PM via Messenger; agreed 3:13 PM."
        st = referral_state(notes, TODAY)
        self.assertEqual(st["state"], "hold")
        self.assertEqual(st["sent"], "undated")
        self.assertNotIn("apply_by", st)

    def test_resolved_remembers_whether_the_ask_was_sent(self):
        sent = referral_state("Referral hold: ask sent 2026-11-02, apply by 2026-11-05 (Pat Doe)<br />"
                              "Referral received 2026-11-04: link", TODAY)
        lifted = referral_state("Referral ask drafted 2026-11-10 (Pat Doe)<br />"
                                "Referral hold lifted 2026-11-11: apply now", TODAY)
        self.assertEqual(sent["sent"], "2026-11-02")
        self.assertNotIn("sent", lifted)

    def test_legacy_known_contact_draft_line_is_ask_owed(self):
        """referral-match used to write a lowercase "Known contact: ... referral ask drafted"
        line. It means drafted, not sent (2026-12-11); queue_rank counted it warm."""
        for dash in ("-", "\u2014", "\u2013"):
            notes = f"Known contact: Pat Doe (Director CX, Acme) {dash} referral ask drafted 2026-08-11."
            st = referral_state(notes, TODAY)
            self.assertEqual(st, {"state": "ask_owed", "contact": "Pat Doe", "drafted": "2026-08-11",
                                  "format": "known_contact"}, dash)

    def test_known_contact_without_a_draft_is_still_no_referral_state(self):
        self.assertIsNone(referral_state("Known contact: Pat Doe (Director CX, Acme).", TODAY))

    def test_legacy_draft_then_confirmed_send_is_a_hold(self):
        notes = ("Known contact: Pat Doe (Director CX, Acme) - referral ask drafted 2026-11-08.<br />"
                 "Referral hold: ask sent 2026-11-10, apply by 2026-11-13 (Pat Doe)")
        st = referral_state(notes, TODAY)
        self.assertEqual((st["state"], st["sent"], st["contact"]), ("hold", "2026-11-10", "Pat Doe"))
        self.assertEqual(st["drafted"], "2026-11-08")

    def test_legacy_draft_without_a_date_still_reads(self):
        st = referral_state("Known contact: Pat Doe (CX) - referral ask drafted.", TODAY)
        self.assertEqual((st["state"], st["contact"]), ("ask_owed", "Pat Doe"))
        self.assertNotIn("drafted", st)

    def test_resolved_carries_its_outcome(self):
        base = "Referral hold: ask sent 2026-11-02, apply by 2026-11-05 (Pat Doe)<br />"
        for line, outcome in (("Referral received 2026-11-04: link", "received"),
                              ("Referral not received by hold date, applying direct 2026-11-06", "not_received"),
                              ("Referral hold lifted 2026-11-03: apply now", "lifted")):
            self.assertEqual(referral_state(base + line, TODAY)["outcome"], outcome, line)

    def test_employer_rule_prose_is_ignored(self):
        notes = "Referral hold: Acme allows one application per role per 180 days, so get the link first."
        self.assertIsNone(referral_state(notes, TODAY))

    def test_resolution_lines_close_it(self):
        base = "Referral hold: ask sent 2026-11-02, apply by 2026-11-05 (Pat Doe)<br />"
        for closer in ("Referral received 2026-11-04: submitted by contact",
                       "Referral not received by hold date, applying direct 2026-11-06",
                       "Referral hold lifted 2026-11-03: apply now"):
            st = referral_state(base + closer, TODAY)
            self.assertEqual(st["state"], "resolved", closer)
            self.assertEqual(st["contact"], "Pat Doe")

    def test_lift_also_clears_an_owed_ask(self):
        notes = "Referral ask drafted 2026-11-10 (Pat Doe)<br />Referral hold lifted 2026-11-11: not asking"
        self.assertEqual(referral_state(notes, TODAY)["state"], "resolved")

    def test_compact_reads_full_notes_before_truncating(self):
        notes = "x" * 400 + "<br />Referral ask drafted 2026-11-10 (Pat Doe)"
        obj = {"results": [{"Company": "Acme", "Notes": notes}, {"Company": "Beta", "Notes": "cold"}]}
        rows, _, _ = notion_rows.compact(obj, ["Company", "Notes"], TODAY, referral=True)
        self.assertEqual(rows[0]["referral"]["state"], "ask_owed")
        self.assertLessEqual(len(rows[0]["Notes"]), 300)
        self.assertNotIn("referral", rows[1])
        rows, _, _ = notion_rows.compact(obj, ["Company"], TODAY)
        self.assertNotIn("referral", rows[0])

    def test_cli_prints_referral_field(self):
        obj = {"results": [{"Company": "Acme", "Notes": "Referral ask drafted 2026-11-10 (Pat Doe)"}]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(obj, fh)
        try:
            from io import StringIO
            from contextlib import redirect_stdout
            buf = StringIO()
            with redirect_stdout(buf):
                notion_rows.main([fh.name, "--fields", "Company", "--today", "2026-11-12", "--referral", "--json"])
            out = json.loads(buf.getvalue())
            self.assertEqual(out["rows"][0]["referral"]["contact"], "Pat Doe")
        finally:
            os.remove(fh.name)


class NotesMarkers(unittest.TestCase):
    """Needs the candidate, Packet incomplete and refer.me lines (2026-12-11)."""

    def test_needs_decision_parses_reason_and_date(self):
        nd = notion_rows.needs_decision("JD screen: 61%.<br />Needs the candidate 2026-12-10: hybrid in Austin, needs a relocation<br />ATS terms: x")
        self.assertEqual(nd, {"needs_decision": True, "date": "2026-12-10", "reason": "hybrid in Austin, needs a relocation"})

    def test_needs_decision_stops_at_the_next_marker_on_the_same_line(self):
        nd = notion_rows.needs_decision("Needs the candidate 2026-12-10: below the floor Referral ask drafted 2026-12-10 (Pat Doe)")
        self.assertEqual(nd["reason"], "below the floor")

    def test_resolved_line_closes_it_and_a_later_one_reopens_it(self):
        closed = "Needs the candidate 2026-12-08: hybrid<br />Needs the candidate resolved 2026-12-09: apply anyway"
        self.assertIsNone(notion_rows.needs_decision(closed))
        reopened = closed + "<br />Needs the candidate 2026-12-10: salary below floor"
        self.assertEqual(notion_rows.needs_decision(reopened)["reason"], "salary below floor")

    def test_no_marker(self):
        self.assertIsNone(notion_rows.needs_decision("Remote role, scored 61."))
        self.assertIsNone(notion_rows.needs_decision(None))

    def test_packet_incomplete_and_complete(self):
        self.assertEqual(notion_rows.packet_incomplete("Packet incomplete 2026-12-09: PDF check pending"),
                         {"date": "2026-12-09", "reason": "PDF check pending"})
        self.assertIsNone(notion_rows.packet_incomplete(
            "Packet incomplete 2026-12-09: PDF check pending<br />Packet complete 2026-12-10"))

    def test_refer_me_latest_line_decides(self):
        notes = "Refer.me request sent 2026-12-01 \u2014 status: matched.<br />Refer.me request sent 2026-12-05 \u2014 status: denied."
        self.assertEqual(notion_rows.refer_me_status(notes), {"status": "denied", "date": "2026-12-05"})
        self.assertIn("refer_me_denied", notion_rows.warm_signals(notes))
        later = notes + "<br />Refer.me request sent 2026-12-07 \u2014 status: confirmed."
        self.assertNotIn("refer_me_denied", notion_rows.warm_signals(later))
        self.assertNotIn("refer_me_denied", notion_rows.warm_signals("Refer.me request sent 2026-12-01 \u2014 status: viewed."))

    def test_compact_exposes_markers_without_the_referral_flag(self):
        notes = "x" * 400 + "<br />Needs the candidate 2026-12-10: hybrid in Austin<br />Packet incomplete 2026-12-09: no PDF"
        obj = {"results": [{"Company": "Acme", "Notes": notes}, {"Company": "Beta", "Notes": "cold"}]}
        rows, _, _ = notion_rows.compact(obj, ["Company"], TODAY)
        self.assertTrue(rows[0]["needs_decision"])
        self.assertEqual(rows[0]["needs_decision_reason"], "hybrid in Austin")
        self.assertEqual(rows[0]["packet_incomplete"]["reason"], "no PDF")
        self.assertNotIn("needs_decision", rows[1])


if __name__ == "__main__":
    unittest.main()
