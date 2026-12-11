#!/usr/bin/env python3
"""Shared name normalization for the job-search-agent plugin.

One implementation for every consumer (daily-sweep dedup, exclusion check, referral-match
join, apply-assist referral lookup). The rules used to be restated in prose in four files
and drifted; see context/incident-log.md#2026-08-09 (SHI International vs SHI International
Corp. duplicate).

CLI:  python normalize.py [--title] NAME [NAME ...]      (or names on stdin, one per line)
Lib:  from normalize import normalize_company, normalize_title, title_core
"""
import re
import sys

LEGAL_SUFFIXES = {
    "inc", "llc", "corp", "corporation", "co", "company", "ltd", "limited", "plc",
    "gmbh", "pty", "holdings", "lp", "llp", "sa", "ag", "nv", "bv",
}
# Tokens that describe level, not function. Dropped when comparing two titles for the
# SAME posting ("Senior AI Product Manager" == "AI Product Manager, Senior"). They are NOT
# dropped by screen.py, which needs them.
LEVEL_TOKENS = {"senior", "sr", "jr", "junior", "staff", "principal", "lead", "ii", "iii", "iv", "l4", "l5", "l6"}
# Words that name a rank or a generic job family and nothing about the function. A title whose
# text before the first comma or dash is made only of these ("Director, AI Governance", "Vice
# President - Sales") has no usable core: the function lives after the separator.
BARE_RANK = {
    "director", "associate", "assistant", "manager", "vice", "president", "vp", "svp", "evp", "avp",
    "head", "of", "chief", "officer", "managing", "group", "general", "executive", "partner",
}
REJECTION_PREFIX = "❌"  # the red X the pipeline prefixes onto rejected companies
_PUNCT = re.compile(r"[.,&™®'\"!?:;()\[\]{}/\|+*#@$%^~`<>=]")
_WS = re.compile(r"\s+")
# Notion returns markdown-escaped punctuation in titles ("Product Manager \| Applied AI"). Drop the
# backslash so the escaped and plain spellings of one title normalize the same (2026-12-11).
_ESCAPE = re.compile(r"\\(?=[^\sA-Za-z0-9])")


def _unescape(s: str) -> str:
    return _ESCAPE.sub("", s)


def _basic(s: str) -> str:
    s = _unescape(s)
    s = s.replace(REJECTION_PREFIX, " ")
    s = s.lower().strip()
    s = _PUNCT.sub(" ", s)
    s = s.replace("-", " ").replace("–", " ").replace(",", " ")
    return _WS.sub(" ", s).strip()


def normalize_company(name: str) -> str:
    """lowercase, strip the rejection prefix, drop punctuation, strip legal suffixes repeatedly."""
    if not name:
        return ""
    tokens = _basic(name).split(" ")
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    # "the acme" == "acme"
    if len(tokens) > 1 and tokens[0] == "the":
        tokens = tokens[1:]
    return " ".join(tokens)


def normalize_title(title: str) -> str:
    """lowercase, drop punctuation, drop level tokens. Same function == same posting."""
    if not title:
        return ""
    tokens = [t for t in _basic(title).split(" ") if t and t not in LEVEL_TOKENS]
    return " ".join(tokens)


def title_core(title: str) -> str:
    """normalize_title with any trailing ', team' / ' - location' / '(qualifier)' segment removed.
    Two titles with the same core are PROBABLE duplicates (location/team variants of one
    function); callers should flag them for review, not auto-skip."""
    if not title:
        return ""
    t = re.sub(r"\([^)]*\)", " ", _unescape(title))
    # a pipe splits with or without spaces around it; other separators need whitespace on both sides
    core = normalize_title(re.split(r"\s[-\u2013,]\s|\s*\|\s*|,", t, maxsplit=1)[0])
    if core and set(core.split()) <= BARE_RANK:
        # "Director, IT PMO" and "Director, AI Governance" are different roles, not variants of
        # one function. Keep the whole title (minus parenthetical qualifiers) as the core.
        return normalize_title(t)
    return core


def same_company(a: str, b: str) -> bool:
    return normalize_company(a) == normalize_company(b)


# Side tracks: Notion "Track" values that are not part of the PM/AI PM search (added
# 2026-11-18 for short-term hourly work kept apart from the main search). Rows on a side track stay in
# the pipeline and in dedup, but are left out of PM funnel metrics and the apply queue, and the
# PM screens never re-screen, age out or withdraw them. The list lives in data/screens.json
# "side_tracks"; this default only covers a missing or unreadable file.
DEFAULT_SIDE_TRACKS = ("Side Gig",)


def side_tracks(screens) -> tuple:
    """The side-track names from a loaded data/screens.json dict (or None for the default)."""
    tracks = ((screens or {}).get("side_tracks") or {}).get("tracks")
    return tuple(tracks) if tracks is not None else DEFAULT_SIDE_TRACKS


def row_side_track(row, tracks=DEFAULT_SIDE_TRACKS):
    """Return the side-track name a row sits on, else None. Reads the Notion property
    ("Track"), a lower-case export key ("track"), or the tag notion_rows.py adds when it keeps
    such a row on request ("side_track")."""
    if not isinstance(row, dict):
        return None
    for key in ("Track", "track", "side_track"):
        v = row.get(key)
        if isinstance(v, str) and v.strip() in tracks:
            return v.strip()
    return None


def _main(argv):
    mode_title = "--title" in argv
    names = [a for a in argv if not a.startswith("--")]
    if not names:
        names = [line.rstrip("\n") for line in sys.stdin if line.strip()]
    fn = normalize_title if mode_title else normalize_company
    for n in names:
        print(fn(n))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _main(sys.argv[1:])
