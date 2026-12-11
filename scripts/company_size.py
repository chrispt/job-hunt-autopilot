#!/usr/bin/env python3
"""Company size bands: map source text to a band, plan the Notion backfill, report the
interview rate by company size.

The Notion properties are "Company Size" (select: 1-50, 51-200, 201-1000, 1001-5000,
5001-10000, 10001+) and "Size Source" (select: LinkedIn, Indeed, Posting, Estimate). Band
edges, display labels, min_n and the collapsed grouping live in data/screens.json
"company_size". Rules (context/notion-schema.md, "Company size convention"): size the hiring
brand as the source lists it, not a parent company; only rows with a Date Applied are sized;
Estimate is model knowledge and is reported apart from sourced sizes.

No Notion I/O. JSON in, JSON or text out.

Usage:
  company_size.py band "1,001 to 5,000 employees" [...]
      Print the band for each value, or "(none)" when it cannot be read or straddles two bands.
  company_size.py todo ROWS.json [--all] [--screens data/screens.json]
      ROWS.json is notion_rows.py --json output (fields Company, Role, Status, Date Applied,
      Company Size, Size Source, url), or a bare list. Groups rows by normalized company, drops
      side-track rows and rows with no Date Applied (--all keeps the latter), and prints
      lookup (no size on any row), propagate (some rows sized, some not: no lookup needed) and
      conflicts (same company, different bands).
  company_size.py plan TODO.json --ledger LEDGER.json [--chunk 25]
      LEDGER.json is {company: {band, source, raw, matched_name, as_of}} (band may be left out
      when raw can be read). Prints update payloads (page url, Company Size, Size Source) in
      chunks. Only unsized rows are in TODO.json, so a todo and plan run after the writes
      emits nothing.
  company_size.py report AGG.json [--pulled ISO] [--json] [--freeze [DIR]] [--force]
      AGG.json holds the aggregate rows from the funnel-review query: size, size_source, path
      (warm or cold), apps, interviews. Prints the per-band table for sourced sizes, the
      Estimate and Unknown rows, totals and coverage. --freeze writes the same figures to
      company-size-<pull date>.json (default folder runs/size-report/) and refuses to
      overwrite an existing file without --force, so published numbers do not drift.
"""
import argparse
import json
import math
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from normalize import normalize_company, row_side_track, side_tracks  # noqa: E402

DEFAULT_CONFIG = {
    "bands": [
        {"name": "1-50", "min": 1, "max": 50, "label": "1-50"},
        {"name": "51-200", "min": 51, "max": 200, "label": "51-200"},
        {"name": "201-1000", "min": 201, "max": 1000, "label": "201-1,000"},
        {"name": "1001-5000", "min": 1001, "max": 5000, "label": "1,001-5,000"},
        {"name": "5001-10000", "min": 5001, "max": 10000, "label": "5,001-10,000"},
        {"name": "10001+", "min": 10001, "max": None, "label": "10,001+"},
    ],
    "exact_sources": ["LinkedIn", "Indeed", "Posting"],
    "estimate_source": "Estimate",
    "min_n": 20,
    "collapsed": [
        {"label": "Up to 200", "bands": ["1-50", "51-200"]},
        {"label": "201-5,000", "bands": ["201-1000", "1001-5000"]},
        {"label": "5,001+", "bands": ["5001-10000", "10001+"]},
    ],
}
UNKNOWN = "(unknown)"
Z95 = 1.959964


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_screens(path):
    try:
        return load_json(path)
    except (OSError, json.JSONDecodeError):
        return {}


def load_config(screens):
    return {**DEFAULT_CONFIG, **((screens or {}).get("company_size") or {})}


def band_names(cfg):
    return [b["name"] for b in cfg["bands"]]


def band_label(cfg, name):
    for b in cfg["bands"]:
        if b["name"] == name:
            return b.get("label") or name
    return name


def _band_of_number(n, cfg):
    for b in cfg["bands"]:
        if n >= b["min"] and (b["max"] is None or n <= b["max"]):
            return b["name"]
    return None


_NUM = re.compile(r"(\d+(?:\.\d+)?)\s*(k\b)?")
_OPEN = re.compile(r"\+|\b(more than|over|above|at least|or more)\b")
_UPTO = re.compile(r"\b(fewer than|less than|under|up to)\b")
_RANGE_SEP = re.compile(r"\s*(?:-|\u2013|\u2014|\bto\b)\s*")


def band_for(value, cfg=None):
    """Band name for a headcount: an int, a band label, or source text such as
    "1,001-5,000 employees", "5,001 to 10,000", "10,000+", "more than 10,000" or one of
    LinkedIn's finer buckets ("201-500"). None when the text cannot be read or the range
    covers more than one band."""
    cfg = cfg or DEFAULT_CONFIG
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return _band_of_number(int(value), cfg) if value >= 1 else None
    text = str(value).strip().lower().replace(",", "")
    if not text:
        return None
    for b in cfg["bands"]:
        if text in (b["name"], (b.get("label") or "").replace(",", "")):
            return b["name"]
    nums = [int(float(n) * (1000 if k else 1)) for n, k in _NUM.findall(text)]
    top = cfg["bands"][-1]
    if len(nums) == 1:
        n = nums[0]
        if _OPEN.search(text):
            # "10,000+" and "more than 10,000" are how sources write the top bucket. An
            # open-ended count below it ("500+") could sit in several bands.
            return top["name"] if n >= top["min"] - 1 else None
        if _UPTO.search(text):
            lo, hi = 1, n
        else:
            lo = hi = n
    elif len(nums) == 2 and _RANGE_SEP.search(text):
        lo, hi = nums
        if hi < lo:
            return None
        # Some sources write shared edges ("50-200", "1000-5000"). A lower edge that is
        # exactly a band's top belongs to the next band up.
        if hi > lo and any(b["max"] == lo for b in cfg["bands"]):
            lo += 1
    else:
        return None
    lo = max(lo, 1)
    if hi < 1:
        return None
    a, b = _band_of_number(lo, cfg), _band_of_number(hi, cfg)
    return a if a and a == b else None


# ---------------------------------------------------------------- todo

def _rows(obj):
    if isinstance(obj, dict):
        for key in ("rows", "results", "data"):
            if isinstance(obj.get(key), list):
                return obj[key]
        return []
    return obj or []


def _val(row, *keys):
    for k in keys:
        v = row.get(k)
        if isinstance(v, str):
            v = v.strip()
        if v not in (None, "", "__NO__"):
            return v
    return None


def is_interviewed(row):
    """A dated application counts as interviewed when it has an Interview Date or its Status is
    Interviewing or Offer, even if it was rejected later. Same rule as the dashboard and the
    funnel-review aggregates."""
    return bool(_val(row, "Interview Date", "interview")) or _val(row, "Status", "status") in ("Interviewing", "Offer")


def _display(name):
    return (name or "").replace("\u274c", "").strip()


def todo(rows, cfg=None, tracks=None, applied_only=True):
    cfg = cfg or DEFAULT_CONFIG
    tracks = side_tracks(None) if tracks is None else tracks
    order = cfg["exact_sources"] + [cfg["estimate_source"]]
    groups, skipped_side, skipped_unapplied = {}, 0, 0
    for r in _rows(rows):
        if not isinstance(r, dict):
            continue
        if row_side_track(r, tracks):
            skipped_side += 1
            continue
        if applied_only and not _val(r, "Date Applied", "applied"):
            skipped_unapplied += 1
            continue
        key = normalize_company(r.get("Company") or r.get("company") or "")
        if not key:
            continue
        g = groups.setdefault(key, {"company": _display(r.get("Company") or r.get("company")), "rows": []})
        g["rows"].append(r)
    lookup, propagate, conflicts = [], [], []
    for key, g in groups.items():
        sized = [r for r in g["rows"] if _val(r, "Company Size")]
        unsized = [r for r in g["rows"] if not _val(r, "Company Size")]
        bands = sorted({_val(r, "Company Size") for r in sized})
        base = {"key": key, "company": g["company"], "applications": len(g["rows"])}
        if len(bands) > 1:
            conflicts.append({**base, "bands": {b: [r.get("url") for r in sized if _val(r, "Company Size") == b]
                                                for b in bands}})
        elif not sized:
            lookup.append({**base, "interviewed": any(is_interviewed(r) for r in g["rows"]),
                           "urls": [r.get("url") for r in unsized]})
        elif unsized:
            sources = {_val(r, "Size Source") for r in sized} - {None}
            source = next((s for s in order if s in sources), None)
            propagate.append({**base, "band": bands[0], "source": source, "urls": [r.get("url") for r in unsized]})
    lookup.sort(key=lambda e: (not e["interviewed"], -e["applications"], e["key"]))
    propagate.sort(key=lambda e: e["key"])
    conflicts.sort(key=lambda e: e["key"])
    return {
        "lookup": lookup, "propagate": propagate, "conflicts": conflicts,
        "summary": {"companies": len(groups), "lookup": len(lookup), "propagate": len(propagate),
                    "conflicts": len(conflicts), "rows_to_write": sum(len(e["urls"]) for e in lookup + propagate),
                    "side_track_rows_skipped": skipped_side, "rows_without_date_applied_skipped": skipped_unapplied},
    }


# ---------------------------------------------------------------- plan

def plan(todo_obj, ledger, cfg=None, chunk=25):
    """Update payloads for every unsized row whose company has a ledger entry or a size on
    another row. Sets only Company Size and Size Source."""
    cfg = cfg or DEFAULT_CONFIG
    names = band_names(cfg)
    sources = cfg["exact_sources"] + [cfg["estimate_source"]]
    ledger = {normalize_company(k): v for k, v in (ledger or {}).items() if isinstance(v, dict)}
    updates, missing, invalid = [], [], []

    def add(entry, band, source):
        for url in entry.get("urls") or []:
            props = {"Company Size": band}
            if source:
                props["Size Source"] = source
            updates.append({"url": url, "company": entry["company"], "properties": props})

    for e in todo_obj.get("lookup") or []:
        led = ledger.get(e["key"])
        if not led:
            missing.append(e["company"])
            continue
        band = led.get("band") or band_for(led.get("raw"), cfg)
        source = led.get("source")
        if band not in names or source not in sources:
            invalid.append({"company": e["company"], "band": band, "source": source, "raw": led.get("raw")})
            continue
        add(e, band, source)
    for e in todo_obj.get("propagate") or []:
        add(e, e["band"], e.get("source"))
    chunk = max(1, chunk)
    return {"chunks": [updates[i:i + chunk] for i in range(0, len(updates), chunk)],
            "updates": len(updates), "missing": missing, "invalid": invalid,
            "conflicts": [e["company"] for e in todo_obj.get("conflicts") or []]}


# ---------------------------------------------------------------- report

def wilson(k, n, z=Z95):
    """Wilson score interval for k of n, as (low, high) fractions. (None, None) when n is 0."""
    if not n:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _cell(apps=0, interviews=0, warm=0):
    return {"apps": apps, "interviews": interviews, "warm": warm}


def _add(cell, apps, interviews, warm):
    cell["apps"] += apps
    cell["interviews"] += interviews
    cell["warm"] += warm


def _finish(cell, min_n=None):
    lo, hi = wilson(cell["interviews"], cell["apps"])
    out = {**cell, "ci_low": None if lo is None else round(lo, 4), "ci_high": None if hi is None else round(hi, 4)}
    if min_n is not None:
        out["too_few"] = cell["apps"] < min_n
    return out


def build_report(agg_rows, cfg=None, pulled=None):
    """Sourced sizes (LinkedIn, Indeed, Posting) are the headline bands. Estimate and Unknown
    are their own rows, so sourced + estimate + unknown equals the applied total."""
    cfg = cfg or DEFAULT_CONFIG
    names, exact, min_n = band_names(cfg), set(cfg["exact_sources"]), cfg["min_n"]
    sourced = {n: _cell() for n in names}
    est_by_band = {n: _cell() for n in names}
    estimate, unknown, unsourced = _cell(), _cell(), 0
    for r in _rows(agg_rows):
        apps = _int(r.get("apps", r.get("n")))
        interviews = _int(r.get("interviews"))
        warm = apps if str(r.get("path") or "").strip().lower() == "warm" else 0
        size = _val(r, "size", "Company Size")
        source = _val(r, "size_source", "Size Source")
        if size not in sourced:
            _add(unknown, apps, interviews, warm)
        elif source in exact:
            _add(sourced[size], apps, interviews, warm)
        else:
            _add(estimate, apps, interviews, warm)
            _add(est_by_band[size], apps, interviews, warm)
            if source != cfg["estimate_source"]:
                unsourced += apps
    bands = [{"band": n, "label": band_label(cfg, n), **_finish(sourced[n], min_n)} for n in names]
    sourced_total = _cell()
    for n in names:
        _add(sourced_total, **sourced[n])
    total = _cell()
    for c in (sourced_total, estimate, unknown):
        _add(total, **c)
    collapsed = []
    if any(b["too_few"] for b in bands):
        for g in cfg["collapsed"]:
            c = _cell()
            for n in g["bands"]:
                _add(c, **sourced[n])
            collapsed.append({"label": g["label"], "bands": g["bands"], **_finish(c, min_n)})
    return {
        "pulled": pulled,
        "interview_definition": "Interview Date set, or Status Interviewing or Offer (counts even if rejected later)",
        "scope": "rows with a Date Applied, side tracks left out",
        "min_n": min_n,
        "bands": bands,
        "sourced_total": sourced_total,
        "estimate": {**estimate, "by_band": [{"band": n, "label": band_label(cfg, n), **est_by_band[n]}
                                             for n in names if est_by_band[n]["apps"]],
                     "without_source": unsourced},
        "unknown": unknown,
        "applied_total": total,
        "coverage": {"sized": sourced_total["apps"] + estimate["apps"], "sourced": sourced_total["apps"],
                     "estimated": estimate["apps"], "of": total["apps"]},
        "collapsed": collapsed,
    }


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def _line(label, c, interval=True, note=""):
    xn = f"{c['interviews']} of {c['apps']}"
    ci = f"{_pct(c.get('ci_low'))} to {_pct(c.get('ci_high'))}" if interval and c["apps"] else ""
    return f"{label:<16}{c['apps']:>6}{c['interviews']:>12}   {xn:<11}{ci:<14}{c['warm']:>5}  {note}".rstrip()


def format_report(rep):
    head = f"{'Size':<16}{'Apps':>6}{'Interviews':>12}   {'x of n':<11}{'95% interval':<14}{'Warm':>5}"
    out = ["Interview rate by company size (sourced sizes: LinkedIn, Indeed, Posting)",
           f"Data pulled: {rep['pulled'] or 'not recorded'}",
           f"Interviewed = {rep['interview_definition']}. Scope: {rep['scope']}.", "", head]
    for b in rep["bands"]:
        out.append(_line(b["label"], b, note="too few to read" if b["too_few"] else ""))
    out.append(_line("Sourced total", rep["sourced_total"], interval=False))
    out.append(_line("Estimate", rep["estimate"], interval=False))
    out.append(_line("Unknown", rep["unknown"], interval=False))
    out.append(_line("Applied total", rep["applied_total"], interval=False))
    cov = rep["coverage"]
    out += ["", f"Coverage: {cov['sized']} of {cov['of']} sized ({cov['sourced']} sourced, {cov['estimated']} estimated)."]
    if rep["estimate"]["by_band"]:
        out.append("Estimated sizes by band: " + "; ".join(
            f"{b['label']}: {b['interviews']} of {b['apps']}" for b in rep["estimate"]["by_band"]) + ".")
    if rep["estimate"]["without_source"]:
        out.append(f"{rep['estimate']['without_source']} sized applications have no Size Source and are counted with Estimate.")
    if rep["collapsed"]:
        out += ["", f"A band has fewer than {rep['min_n']} sourced applications, so here are three wider groups:", head]
        for g in rep["collapsed"]:
            out.append(_line(g["label"], g, note="too few to read" if g["too_few"] else ""))
    out += ["", f"Report counts with n. Do not quote a bare percentage for a band under {rep['min_n']} applications."]
    return "\n".join(out)


def freeze(rep, target, force=False):
    """Write the report to company-size-<pull date>.json. Returns the path."""
    day = (rep.get("pulled") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise SystemExit("freeze needs a pull timestamp that starts with YYYY-MM-DD (pass --pulled)")
    path = target if target.lower().endswith(".json") else os.path.join(target, f"company-size-{day}.json")
    if os.path.exists(path) and not force:
        raise SystemExit(f"{path} already exists. Frozen figures are not overwritten without --force.")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    return path


def _pulled(arg, agg, path):
    if arg:
        return arg
    if isinstance(agg, dict) and isinstance(agg.get("pulled"), str):
        return agg["pulled"]
    return datetime.fromtimestamp(os.path.getmtime(path)).astimezone().isoformat(timespec="minutes")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--screens", default=os.path.join(HERE, "..", "data", "screens.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("band")
    p.add_argument("values", nargs="+")
    p = sub.add_parser("todo")
    p.add_argument("rows")
    p.add_argument("--all", action="store_true", help="keep rows with no Date Applied")
    p = sub.add_parser("plan")
    p.add_argument("todo")
    p.add_argument("--ledger", required=True)
    p.add_argument("--chunk", type=int, default=25)
    p = sub.add_parser("report")
    p.add_argument("agg")
    p.add_argument("--pulled", help="when the data was pulled (ISO). Default: the file's 'pulled' key, else its modified time")
    p.add_argument("--json", action="store_true")
    p.add_argument("--freeze", nargs="?", const=os.path.join(HERE, "..", "runs", "size-report"),
                   help="write the figures to a dated JSON file (folder or .json path)")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    screens = load_screens(a.screens)
    cfg = load_config(screens)
    if a.cmd == "band":
        for v in a.values:
            print(f"{v}\t{band_for(v, cfg) or '(none)'}")
    elif a.cmd == "todo":
        print(json.dumps(todo(load_json(a.rows), cfg, side_tracks(screens), applied_only=not a.all),
                         ensure_ascii=False, indent=1))
    elif a.cmd == "plan":
        print(json.dumps(plan(load_json(a.todo), load_json(a.ledger), cfg, a.chunk), ensure_ascii=False, indent=1))
    else:
        agg = load_json(a.agg)
        rep = build_report(agg, cfg, _pulled(a.pulled, agg, a.agg))
        if a.freeze:
            rep["frozen_to"] = os.path.normpath(freeze(rep, a.freeze, a.force))
        print(json.dumps(rep, indent=1) if a.json else format_report(rep))
        if a.freeze and not a.json:
            print(f"\nFrozen to {rep['frozen_to']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
