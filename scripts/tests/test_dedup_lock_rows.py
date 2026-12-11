import json, os, sys, tempfile, unittest
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dedup_query, lock, notion_rows


class Dedup(unittest.TestCase):
    rows = [
        {"Company": "SHI International", "Role": "AI Change Enablement Consultant", "Status": "To Apply", "Job URL": "https://www.linkedin.com/jobs/view/111"},
        {"Company": "❌ Globex", "Role": "Senior Product Manager, AI", "Status": "Rejected", "Job URL": "https://x/globex"},
        {"Company": "Acme", "Role": "Deployment Manager, NYC", "Status": "Withdrawn", "Job URL": ""},
        {"Company": "Acme", "Role": "Customer Success Manager", "Status": "Aged Out", "Job URL": ""},
    ]

    def test_suffix_variant_and_url(self):
        res = dedup_query.dedup([
            {"company": "SHI International Corp.", "title": "AI Change Enablement Consultant", "url": "https://www.linkedin.com/jobs/view/999"},
            {"company": "Someone", "title": "X", "url": "https://www.linkedin.com/comm/jobs/view/111/?trk=abc"},
        ], self.rows)
        self.assertEqual(len(res["duplicate"]), 2)
        self.assertEqual(res["duplicate"][0]["why"], "same company + title")
        self.assertEqual(res["duplicate"][1]["why"], "same url")

    def test_rejected_and_aged_out_still_block(self):
        res = dedup_query.dedup([
            {"company": "Globex", "title": "Product Manager, AI, Senior"},
            {"company": "Acme Inc", "title": "Customer Success Manager"},
        ], self.rows)
        self.assertEqual(len(res["duplicate"]), 2)

    def test_location_variant_is_duplicate_but_different_function_is_new(self):
        res = dedup_query.dedup([
            {"company": "Acme", "title": "Deployment Manager, EDU"},
            {"company": "Acme", "title": "AI Product Manager"},
        ], self.rows)
        self.assertEqual(len(res["duplicate"]), 1)
        self.assertEqual(len(res["new"]), 1)
        self.assertTrue(res["new"][0]["sibling_rows"])

    def test_sql_covers_every_spelling(self):
        s = dedup_query.sql_for([{"company": "VODA.ai™"}, {"company": "SHI International Corp."}])
        self.assertEqual(s["distinct_companies"], 2)
        self.assertIn("VODA.ai™", s["in_list"])
        self.assertIn("voda ai", s["in_list"])
        self.assertIn("REPLACE(Company, '❌', '')", s["sql"])

    def test_epam_escaped_pipe_title_is_a_duplicate(self):
        rows = [{"Company": "Example Systems", "Role": "Senior Product Manager \\| Applied AI", "Status": "To Apply", "Job URL": ""}]
        res = dedup_query.dedup([{"company": "Example Systems", "title": "Senior Product Manager | Applied AI"}], rows)
        self.assertEqual(len(res["duplicate"]), 1)
        self.assertEqual(len(res["new"]), 0)


class ConfirmationSqlRoleFilter(unittest.TestCase):
    """2026-12-11: the confirmation SQL selected every row at each company and hit Notion's
    100-row cap on most runs. Each candidate now carries a Role LIKE on its title core."""

    def test_each_candidate_has_a_role_like(self):
        s = dedup_query.sql_for([{"company": "Example Systems", "title": "Senior Product Manager | Applied AI"},
                                 {"company": "Acme", "title": "Deployment Manager, NYC"}])
        self.assertEqual(s["clauses"], 2)
        self.assertIn("LOWER(Role) LIKE '%product%manager%'", s["sql"])
        self.assertIn("LOWER(Role) LIKE '%deployment%manager%'", s["sql"])
        self.assertEqual(s["sql"].count(" OR "), 1)

    def test_quote_in_company_is_escaped(self):
        s = dedup_query.sql_for([{"company": "O'Reilly", "title": "Product Manager"}])
        self.assertIn("'O''Reilly'", s["sql"])

    def test_expected_rows_counts_only_matching_roles(self):
        rows = [{"Company": "Acme", "Role": "Product Manager, Growth"},
                {"Company": "Acme", "Role": "Senior Product Manager \\| AI"},
                {"Company": "Acme", "Role": "Office Manager"},
                {"Company": "Other", "Role": "Product Manager"}]
        s = dedup_query.sql_for([{"company": "Acme", "title": "Product Manager"}], rows=rows)
        self.assertEqual(s["expected_rows"], 2)
        self.assertIsNone(s["warning"])

    def test_warns_when_the_result_could_reach_the_cap(self):
        rows = [{"Company": "Acme", "Role": f"Product Manager {i}"} for i in range(85)]
        s = dedup_query.sql_for([{"company": "Acme", "title": "Product Manager"}], rows=rows)
        self.assertEqual(s["expected_rows"], 85)
        self.assertIn("100", s["warning"])

    def test_no_local_rows_means_no_estimate(self):
        s = dedup_query.sql_for([{"company": "Acme", "title": "Product Manager"}])
        self.assertIsNone(s["expected_rows"])


class DedupDirectorTitles(unittest.TestCase):
    """The four roles the 2026-10-06 sweep wrongly skipped. Each existing row is a different
    role at the same company, so each candidate is new, with the sibling noted."""
    rows = [
        {"Company": "Initrode", "Role": "Director, IT PMO", "Status": "Withdrawn", "Job URL": ""},
        {"Company": "Ladders", "Role": "Director, Enterprise AI Enablement & Execution", "Status": "Withdrawn", "Job URL": ""},
        {"Company": "OpenLoop", "Role": "Director, AI Technologies", "Status": "Withdrawn", "Job URL": ""},
        {"Company": "Vertex Pharmaceuticals", "Role": "Director, AI Governance & Policy", "Status": "To Apply", "Job URL": ""},
    ]

    def test_distinct_director_roles_are_new(self):
        res = dedup_query.dedup([
            {"company": "Initrode", "title": "Director, AI Governance Risk & Responsible AI"},
            {"company": "Ladders", "title": "Director, Product Strategy & Transformation"},
            {"company": "OpenLoop", "title": "Director, AI Enablement"},
            {"company": "Vertex Pharmaceuticals", "title": "Director - AI Transformation Portfolio Manager"},
        ], self.rows)
        self.assertEqual(res["duplicate"], [])
        self.assertEqual(len(res["new"]), 4)
        self.assertTrue(all(n.get("sibling_rows") for n in res["new"]))

    def test_same_director_role_is_still_a_duplicate(self):
        res = dedup_query.dedup([
            {"company": "OpenLoop", "title": "Director, AI Technologies"},
            {"company": "Initrode", "title": "Director, IT PMO (Remote)"},
        ], self.rows)
        self.assertEqual(len(res["duplicate"]), 2)

    def test_team_variant_of_a_functional_title_is_still_a_duplicate(self):
        res = dedup_query.dedup([{"company": "Acme", "title": "Deployment Manager, Boston"}],
                                [{"Company": "Acme", "Role": "Deployment Manager, NYC", "Status": "Withdrawn", "Job URL": ""}])
        self.assertEqual(len(res["duplicate"]), 1)


class Lock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        lock.LOCK_DIR = self.tmp

    def test_acquire_release_and_hold(self):
        self.assertEqual(lock.acquire("t", "s1", 3), 0)
        self.assertEqual(lock.acquire("t", "s2", 3), 1)
        self.assertEqual(lock.acquire("t", "s1", 3), 0)  # re-entrant for the holder
        self.assertEqual(lock.release("t", "s2"), 1)
        self.assertEqual(lock.release("t", "s1"), 0)
        self.assertEqual(lock.acquire("t", "s2", 3), 0)

    def test_stale_lock_replaced(self):
        self.assertEqual(lock.acquire("t", "old", 3), 0)
        self.assertEqual(lock.acquire("t", "new", 0), 0)  # stale immediately


class Rows(unittest.TestCase):
    def test_compact_and_days_old(self):
        obj = {"results": [{"Company": "A", "Role": "R", "Status": "To Apply", "Created": "2026-08-28T14:38:46.608Z",
                            "date:Packet Ready:start": None, "date:Date Applied:start": "2026-08-12", "Notes": "x" * 1000,
                            "Days Old": "formulaResult://x"}], "has_more": True, "next_cursor": "c1"}
        rows, more, cur = notion_rows.compact(obj, ["Company", "Role", "Date Applied", "Notes"], date(2026, 9, 8))
        self.assertEqual(rows[0]["days_old"], 11)
        self.assertEqual(rows[0]["Date Applied"], "2026-08-12")
        self.assertEqual(len(rows[0]["Notes"]), 300)
        self.assertTrue(more)
        self.assertEqual(cur, "c1")


if __name__ == "__main__":
    unittest.main()
