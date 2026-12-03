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

    def test_known_contact_note_is_not_a_packet_ask(self):
        notes = "Known contact: Pat Doe (Director CX, Acme) - referral ask drafted 2026-08-11."
        self.assertIsNone(referral_state(notes, TODAY))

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


if __name__ == "__main__":
    unittest.main()
