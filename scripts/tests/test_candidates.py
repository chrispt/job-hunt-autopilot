import json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import candidates, audit
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
REAL = os.path.expanduser("~/.claude/projects/C--Users-user-OneDrive-SoftwareDevelopment-Job-Application-Tool/00000000-0000-0000-0000-000000000000.jsonl")


class Indeed(unittest.TestCase):
    def test_fixture_parses_all_fields(self):
        with open(os.path.join(FIX, "indeed_result_sample.json"), encoding="utf-8") as fh:
            recs = candidates.parse_indeed(fh.read())
        self.assertGreaterEqual(len(recs), 5)
        r = recs[0]
        self.assertEqual(r["company"], "DataAnnotation")
        self.assertEqual(r["salary"], "$50 - $100 an hour")
        self.assertEqual(r["posted"], "June 18, 2026")
        self.assertTrue(r["url"].startswith("https://to.indeed.com/"))
        self.assertEqual(r["source"], "Indeed")

    def test_na_compensation_is_none(self):
        txt = json.dumps({"result": "**Job Title:** X\n**Job Id:** J1\n**Company:** C\n**Location:** Remote\n**Posted on:** September 01, 2026\n**Job Type:** Full-time\n**Compensation:** N/A\n**View Job URL:** https://to.indeed.com/abc\n"})
        self.assertIsNone(candidates.parse_indeed(txt)[0]["salary"])


class Singles(unittest.TestCase):
    def test_only_the_you_may_be_a_fit_shape_parses(self):
        self.assertEqual(candidates.parse_single_subject("You may be a fit for AHEAD‘s Principal Consultant, Internal AI role"),
                         {"company": "AHEAD", "title": "Principal Consultant, Internal AI"})
        self.assertIsNone(candidates.parse_single_subject("“AI Product Manager”: Foo - AI PM posted on LinkedIn"))

    def test_digest_shapes_do_not_parse_as_singles(self):
        """2026-09-18: these are multi-listing digests whose subject names only the first
        listing. A looser "<Role> at <Company>" pattern used to parse them, which made a
        six-listing email look like one fully-described job and dropped the other five."""
        for subject in ("Head of Artificial Intelligence at Elios AI: up to $300K/year",
                        "Field Enablement, Principal at Snowflake Computing, Inc.: up to $247K/year",
                        "MUFG is hiring a AI Risk Governance Director",
                        "Nutanix is hiring a Sr. Customer Experience Manager"):
            with self.subTest(subject=subject):
                self.assertIsNone(candidates.parse_single_subject(subject))


class SingleFallback(unittest.TestCase):
    """Since 2026-12-11 the sweep opens every alert, "You may be a fit" included. An unopened one
    is still recovered from its subject as a needs_open candidate, and an opened one is parsed
    from its body (several jobs) with no subject-only record."""
    S = "jobalerts-noreply@linkedin.com"

    def _recs(self, opened):
        def r(role, content, ts):
            return {"type": role, "timestamp": ts, "message": {"role": role, "content": content}}
        recs = [r("assistant", [{"type": "tool_use", "id": "s", "name": "mcp__g__search_threads", "input": {"query": "x"}}], "2026-12-11T12:00:01Z"),
                r("user", [{"type": "tool_result", "tool_use_id": "s", "content": json.dumps({"threads": [
                    {"id": "f1", "messages": [{"sender": self.S, "subject": "You may be a fit for Acme’s Head of AI role"}]}]})}], "2026-12-11T12:00:02Z")]
        if opened:
            body = "Head of AI\nAcme\nRemote\nView job: https://www.linkedin.com/comm/jobs/view/11/?x\n\n---------------------------\n\nPM\nBeta\nDenver, CO\nView job: https://www.linkedin.com/comm/jobs/view/12/?x\n"
            recs += [r("assistant", [{"type": "tool_use", "id": "g", "name": "mcp__g__get_thread", "input": {"threadId": "f1"}}], "2026-12-11T12:00:03Z"),
                     r("user", [{"type": "tool_result", "tool_use_id": "g", "content": json.dumps({"messages": [{"plaintextBody": body}]})}], "2026-12-11T12:00:04Z")]
        return recs

    def test_unopened_is_a_needs_open_candidate(self):
        c = candidates.extract(self._recs(False))
        self.assertEqual([(x["company"], x.get("needs_open")) for x in c], [("Acme", True)])

    def test_opened_yields_every_listing_in_the_body(self):
        c = candidates.extract(self._recs(True))
        self.assertEqual(sorted(x["company"] for x in c), ["Acme", "Beta"])
        self.assertFalse(any(x.get("needs_open") for x in c))


@unittest.skipUnless(os.path.exists(REAL), "real transcript not present")
class RealExtract(unittest.TestCase):
    def test_counts(self):
        cands = candidates.extract(audit.load_transcript(REAL), until_text="Daily Job Sweep")
        by = {}
        for c in cands:
            by[c["source"]] = by.get(c["source"], 0) + 1
        self.assertGreater(by.get("Indeed", 0), 50)
        self.assertGreaterEqual(by.get("LinkedIn", 0), 100)
        # every created row from that run must be findable among the candidates
        urls = {c["url"] for c in cands if c["url"]}
        self.assertIn("https://www.linkedin.com/jobs/view/4462775297", urls)  # Granicus, first created row


if __name__ == "__main__":
    unittest.main()
