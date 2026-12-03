#!/usr/bin/env python3
"""Pipeline hygiene classifier: ghosting, the one final nudge, and owed mock rounds.

Pure JSON in, JSON out. No Notion or Gmail I/O: the caller (daily-sweep Part 3, funnel-review
step 4) pulls the rows, runs this, then does the checks and writes this script cannot.

Over Applied rows (PM only; side-track rows such as Side Gig are skipped):
  ghost        30+ days since the latest employer contact (the row's `last_contact` when the
               caller supplied one from the mail, else Date Applied), no Interview Date, no open
               referral hold. The threshold is data/screens.json ranking.ghost_after_days.
               This only nominates. daily-sweep checks Gmail for the requisition before
               setting Ghosted and routes anything ambiguous to review.
  final_nudge  Follow Up Date today or earlier and no `Final nudge drafted <date>` line in
               Notes. The nudge is drafted text plus that Notes marker; the candidate sends it themselves.
               The marker makes the pass idempotent.

Over Interviewing rows:
  mock_owed    Interview Date today or later and no `Mock round run <date>` line covering that
               interview. A line covers an interview when it reads
               `Mock round run <date> (interview <interview date>)` for that date, or, for a
               line with no parenthetical, when its run date is within 7 days before the
               interview. A second round at the same company therefore owes its own mock.

Usage: hygiene.py rows.json [--today YYYY-MM-DD] [--screens data/screens.json] [--json]
       rows.json is notion_rows.py --json output (--referral, Notes needed in full: pass
       --fields with Notes, or supply rows from a SQL read) or a bare list.
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from normalize import row_side_track, side_tracks  # noqa: E402
from notion_rows import referral_state  # noqa: E402

DEFAULT_GHOST_DAYS = 30
NUDGE_RE = re.compile(r"Final nudge drafted \d{4}-\d{2}-\d{2}")
MOCK_RE = re.compile(r"Mock round run (\d{4}-\d{2}-\d{2})(?: \(interview (\d{4}-\d{2}-\d{2})\))?")
MOCK_WINDOW_DAYS = 7


def _day(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def load_rows(path):
    with open(path, encoding="utf-8") as fh:
        obj = json.load(fh)
    if isinstance(obj, dict):
        obj = obj.get("rows") or obj.get("results") or []
    return obj


def ghost_days(screens):
    return int(((screens or {}).get("ranking") or {}).get("ghost_after_days", DEFAULT_GHOST_DAYS))


def _hold_open(row, today):
    ref = row.get("referral")
    if ref is None:
        ref = referral_state(row.get("Notes"), today)
    return (ref or {}).get("state") in ("hold", "hold_due")


def is_ghost(row, today, days=DEFAULT_GHOST_DAYS):
    if row.get("Interview Date") or _hold_open(row, today):
        return False
    since = _day(row.get("last_contact")) or _day(row.get("Date Applied"))
    return since is not None and (today - since).days >= days


def needs_final_nudge(row, today):
    due = _day(row.get("Follow Up Date"))
    if due is None or due > today:
        return False
    return not NUDGE_RE.search(row.get("Notes") or "")


def mock_owed(row, today):
    when = _day(row.get("Interview Date"))
    if when is None or when < today:
        return False
    for m in MOCK_RE.finditer(row.get("Notes") or ""):
        ran, for_iv = _day(m.group(1)), _day(m.group(2))
        if for_iv is not None:
            if for_iv == when:
                return False
        elif ran is not None and 0 <= (when - ran).days <= MOCK_WINDOW_DAYS:
            return False
    return True


def classify(rows, today, days=DEFAULT_GHOST_DAYS, side=()):
    out = {"ghost": [], "final_nudge": [], "mock_owed": []}
    for r in rows:
        if row_side_track(r, side):
            continue
        rec = {"company": r.get("Company"), "role": r.get("Role"), "url": r.get("url")}
        status = r.get("Status")
        if status == "Applied":
            if is_ghost(r, today, days):
                since = _day(r.get("last_contact")) or _day(r.get("Date Applied"))
                out["ghost"].append({**rec, "days_silent": (today - since).days})
            if needs_final_nudge(r, today):
                out["final_nudge"].append({**rec, "follow_up_date": str(r.get("Follow Up Date"))[:10]})
        elif status == "Interviewing" and mock_owed(r, today):
            out["mock_owed"].append({**rec, "interview_date": str(r.get("Interview Date"))[:10]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--today")
    ap.add_argument("--screens", default=os.path.join(HERE, "..", "data", "screens.json"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    today = datetime.strptime(a.today, "%Y-%m-%d").date() if a.today else date.today()
    try:
        with open(a.screens, encoding="utf-8") as fh:
            screens = json.load(fh)
    except (OSError, json.JSONDecodeError):
        screens = {}
    res = classify(load_rows(a.rows), today, ghost_days(screens), side_tracks(screens))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    for r in res["ghost"]:
        print(f"GHOST? {r['company']} | {r['role']} | {r['days_silent']} days silent")
    for r in res["final_nudge"]:
        print(f"FINAL NUDGE {r['company']} | {r['role']} | follow-up was due {r['follow_up_date']}")
    for r in res["mock_owed"]:
        print(f"MOCK OWED {r['company']} | {r['role']} | interview {r['interview_date']}")
    print(f"# {len(res['ghost'])} ghost candidates, {len(res['final_nudge'])} final nudges, "
          f"{len(res['mock_owed'])} mock rounds owed")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
