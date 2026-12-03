#!/usr/bin/env python3
"""Compact rows out of a Notion query result (inline JSON or a spilled tool-result file).

Why: view-mode results return every property including multi-kilobyte Notes, and SHOW does
not shrink the payload, so a 100-row page is ~100-300K characters. The harness spills
oversized results to a file; this script reads that file and prints only the fields a
skill needs, plus `days_old` computed from `Created` (formula values come back as opaque
formulaResult:// references in view mode, so age is derived here instead).

With --referral it also adds a `referral` field read from the full Notes (before Notes is
truncated): where the row stands on the warm-path referral ask (apply-assist step 5a).

Side tracks (added 2026-11-18): rows whose Track is a side track in data/screens.json
"side_tracks" (for example "Side Gig", short-term hourly work) are left out by
default, so every queue, metric and follow-up list built from a view counts PM rows only. The
output says how many were left out. --include-side-tracks keeps them, each tagged with a
`side_track` field; use it for the pipeline snapshot (dedup must still see them) and for the
daily sweep's email reconciliation (their Status should still follow the mail).

Usage: notion_rows.py FILE [--fields Company,Role,...] [--limit N] [--json] [--count]
       [--today YYYY-MM-DD] [--referral] [--full-notes] [--include-side-tracks] [--screens data/screens.json]
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from normalize import row_side_track, side_tracks  # noqa: E402

DEFAULT_FIELDS = ["Company", "Role", "Status", "Priority", "Track", "Match %", "Source", "Job URL", "Created", "Packet Ready",
                  "Date Applied", "Follow Up Date", "Outreach Sent", "Application Confirmed", "url"]


def load_result(path):
    with open(path, encoding="utf-8") as fh:
        txt = fh.read()
    # spilled files may carry a preamble line before the JSON
    start = txt.find("{")
    obj = json.loads(txt[start:]) if start >= 0 else {}
    return obj


def flatten(row):
    out = {}
    for k, v in row.items():
        if k.startswith("date:") and k.endswith(":start"):
            out[k[5:-6]] = v
        elif k.startswith("date:"):
            continue
        else:
            out[k] = v
    return out


def days_old(created, today):
    if not created:
        return None
    try:
        d = datetime.fromisoformat(created.replace("Z", "+00:00")).date()
    except ValueError:
        return None
    return (today - d).days


# Referral-ask lines in Notes (convention split 2026-11-12, after five holds expired on asks
# that were drafted and never sent). Read in the order they appear; the last one decides.
#   Referral ask drafted <date> (<contact>)                       ask owed: drafted, not sent
#   Referral hold: ask drafted <date>, apply by <date> (<contact>)  pre-2026-11-12 form; also
#                                                                  ask owed, its apply-by never counted
#   Referral hold: ask sent <date>, apply by <date> (<contact>)     hold: sent, clock running
#   Referral ask sent <date> ...                                   free-form sent note (Oct 2026
#                                                                  rows); a hold, apply-by = sent + 3
#                                                                  business days
#   Referral received / Referral not received / Referral hold lifted   resolved
# Case-sensitive on purpose: referral-match writes "Known contact: ... referral ask drafted"
# in lower case, which records a contact, not a packet's ask. Other "Referral hold: ..." prose
# (an employer's referral rule, say) matches nothing here.
_ISO = r"\d{4}-\d{2}-\d{2}"
REFERRAL_RE = re.compile(
    r"Referral hold: ask (?P<hkind>drafted|sent) (?P<hdate>" + _ISO + r")"
    r"(?:, apply by (?P<happly>" + _ISO + r"))?(?: \((?P<hcontact>[^)]*)\))?"
    r"|Referral ask (?P<kind>drafted|sent)(?: (?P<date>" + _ISO + r"))?(?: \((?P<contact>[^)]*)\))?"
    r"|(?P<resolved>Referral (?:received|not received|hold lifted))"
)
HOLD_BUSINESS_DAYS = 3


def add_business_days(iso, n):
    d = date.fromisoformat(iso)
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d.isoformat()


def referral_state(notes, today):
    """Return None when Notes carry no referral-ask line, else a dict whose `state` is
    ask_owed (drafted, never confirmed sent: not warm, no hold), hold (sent, apply-by ahead),
    hold_due (sent, apply-by today or past) or resolved."""
    if not isinstance(notes, str):
        return None
    st = None
    for m in REFERRAL_RE.finditer(notes):
        prev = st or {}
        if m.group("resolved"):
            st = {**prev, "state": "resolved"}
            continue
        kind = m.group("hkind") or m.group("kind")
        when = m.group("hdate") or m.group("date")
        contact = (m.group("hcontact") or m.group("contact") or "").split(",")[0].strip() or prev.get("contact")
        if kind == "drafted":
            st = {"state": "ask_owed", "contact": contact, "drafted": when}
            if m.group("hkind"):
                st["legacy"] = True
        else:
            apply_by = m.group("happly") or (add_business_days(when, HOLD_BUSINESS_DAYS) if when else None)
            # "undated" keeps the fact of the send (warm) when the note gave only a time of day
            st = {"state": "hold", "contact": contact, "drafted": prev.get("drafted"), "sent": when or "undated",
                  "apply_by": apply_by}
    if st and st["state"] == "hold" and st.get("apply_by") and st["apply_by"] <= today.isoformat():
        st["state"] = "hold_due"
    return {k: v for k, v in st.items() if v is not None} if st else None


def warm_signals(notes):
    """Warm-path markers read from the FULL Notes (before compact() truncates them), for
    scripts/queue_rank.py: known_contact (a `Known contact:` line), hiring_team_contact,
    referral_received, ask_sent. Empty list when none."""
    if not isinstance(notes, str):
        return []
    low = notes.lower()
    out = []
    if "known contact:" in low:
        out.append("known_contact")
    if "hiring-team contact" in low or "hiring team contact" in low:
        out.append("hiring_team_contact")
    if "referral received" in low:
        out.append("referral_received")
    if "referral hold: ask sent" in low or "referral ask sent" in low:
        out.append("ask_sent")
    return out


def load_side_tracks(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return side_tracks(json.load(fh))
    except (OSError, json.JSONDecodeError):
        return side_tracks(None)


def side_track_counts(obj, tracks):
    """{track: n} for the rows in a result that sit on a side track."""
    counts = {}
    for r in obj.get("results") or obj.get("rows") or []:
        t = row_side_track(flatten(r), tracks)
        if t:
            counts[t] = counts.get(t, 0) + 1
    return counts


def compact(obj, fields, today, limit=None, referral=False, exclude_tracks=(), tag_tracks=(), full_notes=False):
    """exclude_tracks: drop rows on these Tracks (applied before --limit). tag_tracks: keep
    them but add a `side_track` field so the reader can tell them apart."""
    rows = obj.get("results") or obj.get("rows") or []
    out = []
    for r in rows:
        if limit and len(out) >= limit:
            break
        f = flatten(r)
        if exclude_tracks and row_side_track(f, exclude_tracks):
            continue
        rec = {k: f.get(k) for k in fields if k in f}
        side = row_side_track(f, tag_tracks) if tag_tracks else None
        if side:
            rec["side_track"] = side
        rec["days_old"] = days_old(f.get("Created"), today)
        if referral:
            ref = referral_state(f.get("Notes"), today)
            if ref:
                rec["referral"] = ref
            sig = warm_signals(f.get("Notes"))
            if sig:
                rec["warm_signals"] = sig
        if isinstance(rec.get("Notes"), str):
            rec["Notes"] = re.sub(r"\s+", " ", rec["Notes"])
            if not full_notes:
                rec["Notes"] = rec["Notes"][:300]
        out.append(rec)
    return out, obj.get("has_more"), obj.get("next_cursor")


def _fmt(v):
    return " ".join(f"{k}:{x}" for k, x in v.items()) if isinstance(v, dict) else v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--fields", default=",".join(DEFAULT_FIELDS))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--today")
    ap.add_argument("--referral", action="store_true", help="add the referral-ask state read from Notes")
    ap.add_argument("--full-notes", action="store_true",
                    help="keep Notes untruncated (needed by scripts/hygiene.py for its Notes markers)")
    ap.add_argument("--include-side-tracks", action="store_true",
                    help="keep side-track rows (e.g. Side Gig), tagged with a side_track field")
    ap.add_argument("--screens", default=os.path.join(HERE, "..", "data", "screens.json"))
    a = ap.parse_args(argv)
    today = datetime.strptime(a.today, "%Y-%m-%d").date() if a.today else date.today()
    obj = load_result(a.file)
    tracks = load_side_tracks(a.screens)
    side = side_track_counts(obj, tracks)
    excl, tag = ((), tracks) if a.include_side_tracks else (tracks, ())
    rows, more, cursor = compact(obj, [x.strip() for x in a.fields.split(",")], today, a.limit, a.referral,
                                 exclude_tracks=excl, tag_tracks=tag, full_notes=a.full_notes)
    if a.count:
        total = len(obj.get("results") or obj.get("rows") or [])
        kept = total if a.include_side_tracks else total - sum(side.values())
        print(json.dumps({"rows": kept, "side_track_rows": side, "side_tracks_included": a.include_side_tracks,
                          "has_more": more, "next_cursor": cursor}))
        return
    if a.json:
        print(json.dumps({"rows": rows, "side_track_rows": side, "side_tracks_included": a.include_side_tracks,
                          "has_more": more, "next_cursor": cursor}, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print(" | ".join(f"{k}={_fmt(r[k])}" for k in r if r[k] not in (None, "", "__NO__")))
        note = ""
        if side:
            what = ", ".join(f"{n} {t}" for t, n in side.items())
            note = f"; side-track rows {'kept and tagged' if a.include_side_tracks else 'left out'}: {what}"
        print(f"# {len(rows)} rows shown; has_more={more}{note}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
