#!/usr/bin/env python3
"""Queue order, packet gate and weekly warm-AI-PM target for the "To Apply" queue.

Where the ranking lives: the Notion view "Ranked queue" sorts server-side on two formula
properties, Track Tier and Title Tier, then Created (newest first), then Priority. This script
mirrors that order from raw row fields so apply-prep, daily-sweep and /job-status can re-sort a
page they already pulled, apply the standout promotion (a roster contact, which the view cannot
see) and apply the packet gate for cold Enablement roles. Keep the two in step: the patterns
live in data/screens.json "ranking" and the Notion formulas are written in
context/notion-schema.md.

Order key (all ascending): track tier (0 AI PM, 1 anything else or blank, 2 Enablement /
Adoption), title tier (1 when the title carries a level word: senior, sr, principal, staff,
lead, director, head; else 0), standout (0 before 1, inside its own tier only), Created newest
first, Priority (gold, silver, bronze). Senior-level titles are demoted, never dropped.

Packet gate: a tier 2 row with no warm path is packet_eligible false ("track-only: cold
Enablement, no warm path"). A warm path is a sent or received referral, a named hiring-team
contact or roster contact, Source = Referral, or an ask drafted and owed (the packet is built
while the ask is owed, apply-assist step 5a). Nothing is dropped or written.

Warm (the number counted against the weekly target) is stricter: a drafted-only ask is not
warm (funnel-review, 2026-11-12). Each row gets a `warm_state` (changed 2026-12-11, after a
lowercase `Known contact: ... referral ask drafted` line and a denied refer.me request were
both counted warm):
  sent             ask sent (hold / hold_due, a resolved state with a send, `Referral ask sent`)
                   or `Referral received`. WARM.
  hiring_team      a named hiring-team contact. WARM.
  source_referral  Source = Referral and Notes say nothing more (unknown provenance, kept warm
                   rather than silently downgraded). WARM. Also a legacy `Known contact ...
                   referral ask drafted` line on a row whose Source is already Referral.
  drafted          ask drafted, Send not confirmed (ask_owed). A warm path, NOT warm.
  contact          a usable roster contact named, no ask yet. A warm path, NOT warm.
  denied           the latest refer.me request was denied and nothing else is warm. Not a path,
                   not warm (this also cancels a Source = Referral that came from refer.me).
  none             cold.
An owed ask wins over every other marker, except the legacy-draft-on-Source-Referral case above.

Needs-decision gate (2026-12-11): a row whose Notes end in an unresolved `Needs the candidate
<date>: <reason>` line is packet_eligible false with `packet_block_reason` "decision".
apply-prep writes that line when it declines a row for a reason only the candidate can settle, and
skips rows that carry it.

No Notion I/O. JSON in, JSON out.

Usage:
  queue_rank.py rows.json [--screens data/screens.json] [--json] [--limit N] [--today YYYY-MM-DD]
      rows.json is notion_rows.py --json output (run with --referral), or a bare list. Rows
      may carry `standout: true`. Prints the ranked list with tier, warm and packet_eligible.
  queue_rank.py packets.json --submit-list [--also ranked.json] [--top N] [--today YYYY-MM-DD] [--json]
      The "Packets ready" pull (notion_rows.py --json --referral). Prints the submit-next list:
      the top N (default 5) unsubmitted packets, warm (ask sent or referral received) first,
      then track and title tier, then newest posting, then oldest packet. Rows with an
      unresolved `Needs the candidate` line or a `Packet incomplete` line are left out of the list and
      named separately. Also reports the usable packet count against ranking.packet_backlog_max,
      and the referral state of every row in both files (--also adds the ranked-queue page):
      asks owed (with days waiting), holds due, rows needing the candidate.
  queue_rank.py rows.json --target [--today YYYY-MM-DD] [--json]
      Counts warm AI PM rows whose Date Applied falls in the current Monday-to-Sunday week
      (any current Status; the caller pulls every row applied this week, not only Status =
      Applied) against ranking.targets.warm_ai_pm_per_week.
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
from notion_rows import days_old as _days_old, needs_decision, packet_incomplete, referral_state, warm_signals  # noqa: E402

DEFAULT_RANKING = {
    "track_tiers": {"0": ["AI PM"], "2": ["Enablement"]},
    "title_ai_patterns": [r"\b(ai|ml|llm|agentic|generative ai|machine learning)\b"],
    "title_product_patterns": ["product"],
    "title_enablement_patterns": ["enablement", "adoption", "customer education"],
    "level_demote_patterns": [r"\b(senior|sr|principal|staff|lead|director|head)\b"],
    "cold_enablement_packets": False,
    "ghost_after_days": 30,
    "targets": {"warm_ai_pm_per_week": 2},
    "packet_backlog_max": 10,
    "submit_list_size": 5,
}
PRIORITY_ORDER = {"🥇": 0, "🥈": 1, "🥉": 2}


def load_screens(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


def load_ranking(screens):
    return {**DEFAULT_RANKING, **((screens or {}).get("ranking") or {})}


def load_rows(path):
    with open(path, encoding="utf-8") as fh:
        obj = json.load(fh)
    if isinstance(obj, dict):
        obj = obj.get("rows") or obj.get("results") or []
    return obj


def _any(patterns, text):
    return any(re.search(p, text) for p in patterns)


def track_tier(track, role, cfg):
    """0 AI PM, 1 other, 2 Enablement. A set Track wins; a blank one falls back to the title."""
    track = (track or "").strip()
    tiers = cfg["track_tiers"]
    if track:
        for tier, names in tiers.items():
            if track in names:
                return int(tier)
        return 1
    low = (role or "").lower()
    if _any(cfg["title_enablement_patterns"], low):
        return 2
    if _any(cfg["title_ai_patterns"], low) and _any(cfg["title_product_patterns"], low):
        return 0
    return 1


def title_tier(role, cfg):
    return 1 if _any(cfg["level_demote_patterns"], (role or "").lower()) else 0


def _priority(p):
    for emoji, n in PRIORITY_ORDER.items():
        if isinstance(p, str) and emoji in p:
            return n
    return 3


def _created_ts(row):
    c = row.get("Created") or row.get("created")
    if not c:
        return None
    try:
        return datetime.fromisoformat(str(c).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def warm_detail(row, today):
    """{warm, warm_path, warm_state, warm_reason} for a row. See the module docstring."""
    ref = row.get("referral")
    if ref is None:
        ref = referral_state(row.get("Notes"), today)
    sig = row.get("warm_signals")
    if sig is None:
        sig = warm_signals(row.get("Notes"))
    sig = set(sig)
    state = (ref or {}).get("state")
    contact = (ref or {}).get("contact")
    source = (row.get("Source") or "") == "Referral"
    denied = "refer_me_denied" in sig

    def out(warm, path, st, reason):
        return {"warm": warm, "warm_path": path, "warm_state": st, "warm_reason": reason}

    if state == "ask_owed":
        if source and (ref or {}).get("format") == "known_contact":
            # legacy line plus Source already Referral: the send was probably real, the marker
            # was never written. Keep it warm, say why, and let the report ask the candidate to confirm.
            return out(True, True, "source_referral", "Source = Referral, legacy draft line, send not recorded")
        return out(False, True, "drafted", f"ask drafted {(ref or {}).get('drafted') or ''}".strip()
                   + (f" ({contact})" if contact else ""))
    sent = state in ("hold", "hold_due") or (state == "resolved" and bool((ref or {}).get("sent")))
    received = "referral_received" in sig or (state == "resolved" and (ref or {}).get("outcome") == "received")
    if received:
        return out(True, True, "sent", "referral received" + (f" ({contact})" if contact else ""))
    if sent or "ask_sent" in sig:
        when = (ref or {}).get("sent")
        return out(True, True, "sent", "ask sent" + (f" {when}" if when and when != "undated" else "")
                   + (f" ({contact})" if contact else ""))
    if "hiring_team_contact" in sig:
        return out(True, True, "hiring_team", "hiring-team contact")
    if source and not denied:
        return out(True, True, "source_referral", "Source = Referral, provenance unknown")
    if "known_contact" in sig:
        return out(False, True, "contact", "usable contact, no ask yet")
    if denied:
        return out(False, bool(ref), "denied", "refer.me request denied")
    return out(False, bool(ref), "none", "")


def warm_info(row, today):
    """(warm, warm_path) for a row. See the module docstring for the two definitions."""
    d = warm_detail(row, today)
    return d["warm"], d["warm_path"]


def classify(row, cfg, today):
    tier = track_tier(row.get("Track"), row.get("Role"), cfg)
    detail = warm_detail(row, today)
    nd = row.get("needs_decision")
    reason = row.get("needs_decision_reason")
    if nd is None:
        found = needs_decision(row.get("Notes"))
        nd, reason = bool(found), (found or {}).get("reason")
    out = dict(row)
    out.update({
        "track_tier": tier,
        "title_tier": title_tier(row.get("Role"), cfg),
        **detail,
    })
    cold_enablement = tier == 2 and not detail["warm_path"] and not cfg.get("cold_enablement_packets")
    out["packet_eligible"] = not (cold_enablement or nd)
    out["packet_block_reason"] = "decision" if nd else ("track-only" if cold_enablement else None)
    if nd:
        out["needs_decision"] = True
        out["needs_decision_reason"] = reason or ""
    if cold_enablement:
        out["track_only_reason"] = "cold Enablement, no warm path"
    return out


def rank(rows, cfg, today, side=()):
    """Classified rows in queue order. Side-track rows (Side Gig) are left out."""
    kept = [classify(r, cfg, today) for r in rows if not row_side_track(r, side)]

    def key(r):
        ts = _created_ts(r)
        return (r["track_tier"], r["title_tier"], 0 if r.get("standout") else 1,
                0 if ts is not None else 1, -(ts or 0), _priority(r.get("Priority")))
    return sorted(kept, key=key)


def week_bounds(today):
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def _day(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def weekly_target(rows, cfg, today, side=()):
    """Warm AI PM applications this Monday-to-Sunday week, against the configured target."""
    start, end = week_bounds(today)
    hits = []
    for r in rows:
        if row_side_track(r, side):
            continue
        d = _day(r.get("Date Applied"))
        if d is None or not (start <= d <= end):
            continue
        c = classify(r, cfg, today)
        if c["track_tier"] == 0 and c["warm"]:
            hits.append({"company": r.get("Company"), "role": r.get("Role"), "date_applied": d.isoformat()})
    target = int((cfg.get("targets") or {}).get("warm_ai_pm_per_week", 2))
    return {"week_start": start.isoformat(), "week_end": end.isoformat(), "count": len(hits),
            "target": target, "met": len(hits) >= target, "rows": hits}


def render_rank(rows):
    L = []
    for i, r in enumerate(rows, 1):
        flags = []
        if r["warm"]:
            flags.append("warm")
        if r.get("standout"):
            flags.append("standout")
        if r.get("packet_block_reason") == "decision":
            flags.append("Needs the candidate: " + (r.get("needs_decision_reason") or "decision pending"))
        elif not r["packet_eligible"]:
            flags.append("TRACK-ONLY: " + r["track_only_reason"])
        L.append(f"{i}. T{r['track_tier']}/L{r['title_tier']} {r.get('Company')} | {r.get('Role')}"
                 + (f" [{', '.join(flags)}]" if flags else ""))
    return "\n".join(L)


def _packet_age(row, today):
    d = _day(row.get("Packet Ready"))
    return (today - d).days if d else None


def _row_key(r):
    return r.get("url") or r.get("Job URL") or (r.get("Company"), r.get("Role"))


def submit_list(rows, cfg, today, side=(), top=None, extra=()):
    """The submit-next list over the "Packets ready" rows (see the module docstring).

    Order key (all ascending): warm packets first (sent or received referral, hiring-team
    contact, Source = Referral), track tier, title tier, newest posting (Created), oldest packet
    (Packet Ready). Rows needing the candidate or with an unfinished PDF check are not offered: they are
    returned apart. `extra` rows (the ranked-queue page) only feed the referral lists."""
    classified = [classify(r, cfg, today) for r in rows if not row_side_track(r, side)]
    needs, incomplete, usable = [], [], []
    for r in classified:
        r["packet_age_days"] = _packet_age(r, today)
        if r.get("days_old") is None:
            r["days_old"] = _days_old(r.get("Created"), today)
        pk = r.get("packet_incomplete") or packet_incomplete(r.get("Notes"))
        if r.get("needs_decision"):
            needs.append(r)
        elif pk:
            r["packet_incomplete"] = pk
            incomplete.append(r)
        else:
            usable.append(r)

    def key(r):
        ts = _created_ts(r)
        age = r["packet_age_days"]
        return (0 if r["warm"] else 1, r["track_tier"], r["title_tier"],
                0 if ts is not None else 1, -(ts or 0), -(age if age is not None else -1))
    usable.sort(key=key)
    n = top if top is not None else int(cfg.get("submit_list_size", 5))
    listed = []
    for r in usable[:n]:
        listed.append({
            "company": r.get("Company"), "role": r.get("Role"), "url": r.get("url"),
            "warm": r["warm"], "warm_state": r["warm_state"], "track_tier": r["track_tier"],
            "title_tier": r["title_tier"], "days_old": r.get("days_old"),
            "packet_age_days": r["packet_age_days"], "reason": _submit_reason(r)})
    cap = int(cfg.get("packet_backlog_max", 10))
    seen, owed, due, ask_rows = set(), [], [], []
    for r in classified + [classify(x, cfg, today) for x in extra if not row_side_track(x, side)]:
        k = _row_key(r)
        if k in seen:
            continue
        seen.add(k)
        st = (r.get("referral") or referral_state(r.get("Notes"), today) or {})
        base = {"company": r.get("Company"), "role": r.get("Role"), "contact": st.get("contact"), "url": r.get("url")}
        if st.get("state") == "ask_owed":
            drafted = _day(st.get("drafted"))
            owed.append({**base, "drafted": st.get("drafted"),
                         "days_waiting": (today - drafted).days if drafted else None,
                         "legacy_format": st.get("format") == "known_contact",
                         "source_referral": (r.get("Source") or "") == "Referral"})
        elif st.get("state") == "hold_due":
            due.append({**base, "sent": st.get("sent"), "apply_by": st.get("apply_by")})
        if r.get("needs_decision") and not any(_row_key(x) == k for x in needs):
            needs.append(r)
    owed.sort(key=lambda x: -(x["days_waiting"] if x["days_waiting"] is not None else -1))
    return {
        "today": today.isoformat(), "packets_total": len(classified), "packets_usable": len(usable),
        "backlog_max": cap, "at_cap": len(usable) >= cap,
        "submit_next": listed,
        "packet_incomplete": [{"company": r.get("Company"), "role": r.get("Role"),
                               "since": r["packet_incomplete"]["date"], "reason": r["packet_incomplete"]["reason"]}
                              for r in incomplete],
        "needs_decision": [{"company": r.get("Company"), "role": r.get("Role"), "url": r.get("url"),
                            "date": r.get("needs_decision_date"), "reason": r.get("needs_decision_reason")}
                           for r in needs],
        "asks_owed": owed, "holds_due": due,
    }


def _submit_reason(r):
    bits = []
    if r["warm"]:
        bits.append("warm: " + r["warm_reason"])
    bits.append({0: "AI PM track", 1: "other track", 2: "Enablement track"}[r["track_tier"]])
    if r["title_tier"]:
        bits.append("senior-level title")
    if r.get("days_old") is not None:
        bits.append(f"posted {r['days_old']}d ago")
    if r["packet_age_days"] is not None:
        bits.append(f"packet {r['packet_age_days']}d old")
    return "; ".join(bits)


def render_submit_list(res):
    L = [f"Packets ready: {res['packets_total']} total, {res['packets_usable']} usable "
         f"(cap {res['backlog_max']}{', AT CAP' if res['at_cap'] else ''})"]
    for i, r in enumerate(res["submit_next"], 1):
        L.append(f"{i}. {r['company']} | {r['role']}: {r['reason']}")
    if res["packet_incomplete"]:
        L.append("Packet incomplete (PDF check not finished): " + "; ".join(
            f"{r['company']} | {r['role']} since {r['since']}" for r in res["packet_incomplete"]))
    if res["needs_decision"]:
        L.append("Needs the candidate: " + "; ".join(f"{r['company']} | {r['role']} ({r['reason']})" for r in res["needs_decision"]))
    if res["asks_owed"]:
        L.append("Asks owed: " + "; ".join(f"{r['company']} | {r['role']} ({r['contact'] or 'contact unknown'}, "
                                           f"{r['days_waiting']}d)" for r in res["asks_owed"]))
    if res["holds_due"]:
        L.append("Holds due: " + "; ".join(f"{r['company']} | {r['role']}" for r in res["holds_due"]))
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--screens", default=os.path.join(HERE, "..", "data", "screens.json"))
    ap.add_argument("--today")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--target", action="store_true")
    ap.add_argument("--submit-list", action="store_true")
    ap.add_argument("--also", help="with --submit-list: another rows file (the ranked-queue page) for the referral lists")
    ap.add_argument("--top", type=int)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    today = datetime.strptime(a.today, "%Y-%m-%d").date() if a.today else date.today()
    screens = load_screens(a.screens)
    cfg = load_ranking(screens)
    side = side_tracks(screens)
    rows = load_rows(a.rows)
    if a.target:
        res = weekly_target(rows, cfg, today, side)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print(f"Warm AI PM this week ({res['week_start']} to {res['week_end']}): "
                  f"{res['count']} of {res['target']}")
        return
    if a.submit_list:
        res = submit_list(rows, cfg, today, side, a.top, load_rows(a.also) if a.also else ())
        print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else render_submit_list(res))
        return
    ranked = rank(rows, cfg, today, side)
    if a.limit:
        ranked = ranked[:a.limit]
    print(json.dumps({"rows": ranked}, ensure_ascii=False, indent=1) if a.json else render_rank(ranked))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
