#!/usr/bin/env python3
"""Stop hook: save the daily-sweep report exactly as the run sent it.

The sweep skill tells the run to save its report and send the same text, but on 2026-11-13
two runs saved one version and then sent a reworded one. This hook removes the model from
that step: when a sweep session stops, it copies the final message itself into the
"Sweep reports" folder named in context/config.md.

  - Reads the hook input on stdin (session_id, transcript_path, and the final message when
    the harness provides it as last_assistant_message).
  - Acts only in a sweep session (scheduled daily-job-sweep task, or /sweep / daily-sweep
    skill invoked) and only when the final message starts with "# Daily sweep, YYYY-MM-DD".
  - Overwrites the file this session already wrote in the reports folder (the skill's own
    save step); otherwise writes <date>.md, or <date>-<HHMM>.md when an earlier run owns it.
  - Never blocks the stop and never fails loudly: every problem exits 0 with a note on stderr.

Usage (hooks.json):  python save_sweep_report.py            (hook input on stdin)
Test:                python save_sweep_report.py --transcript X.jsonl [--config C] [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "..", "context", "config.md")
HEADING = re.compile(r"^# Daily sweep, (\d{4}-\d{2}-\d{2})\b")
# Matched against the raw JSONL, where quotes inside strings appear as \"
SWEEP_MARKER = re.compile(r'scheduled-task name=\\?"daily-job-sweep\\?"|job-search-agent:(?:daily-)?sweep\b')


def reports_dir(config_path):
    """Folder from the '| Sweep reports |' row, or None when absent or still a placeholder."""
    try:
        with open(config_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("| Sweep reports |"):
            m = re.search(r"`([^`]+)`", line)
            if not m:
                return None
            path = m.group(1)
            folder = re.split(r"[\\/]<YYYY-MM-DD>", path)[0]
            if "<" in folder:  # community template not set up yet
                return None
            return folder
    return None


def load(path):
    """(records, raw text) of a transcript."""
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    recs = []
    for line in raw.splitlines():
        try:
            recs.append(json.loads(line))
        except ValueError:
            continue
    return recs, raw


def is_sweep_session(raw):
    return bool(SWEEP_MARKER.search(raw))


def last_assistant_text(recs):
    """Text of the last assistant message that has any text block."""
    for r in reversed(recs):
        if r.get("type") != "assistant":
            continue
        content = (r.get("message") or {}).get("content")
        if isinstance(content, list):
            texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            if any(t.strip() for t in texts):
                return "".join(texts)
    return None


def files_written(recs, folder):
    """Paths in the reports folder this session wrote with the Write tool, in order."""
    norm = os.path.normcase(os.path.normpath(folder))
    out = []
    for r in recs:
        content = (r.get("message") or {}).get("content")
        if r.get("type") != "assistant" or not isinstance(content, list):
            continue
        for b in content:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Write":
                p = (b.get("input") or {}).get("file_path") or ""
                if p and os.path.normcase(os.path.normpath(os.path.dirname(p))) == norm:
                    out.append(p)
    return out


def session_start_local(recs):
    for r in recs:
        ts = r.get("timestamp")
        if ts:
            try:
                return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
            except ValueError:
                continue
    return dt.datetime.now().astimezone()


def target_path(recs, folder, date):
    own = files_written(recs, folder)
    if own:
        return own[-1]
    first = os.path.join(folder, f"{date}.md")
    if not os.path.exists(first):
        return first
    stamp = session_start_local(recs).strftime("%H%M")
    path = os.path.join(folder, f"{date}-{stamp}.md")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{date}-{stamp}-{n}.md")
        n += 1
    return path


def run(hook, config_path, dry_run=False):
    """Return the path written (or that would be), or None when there is nothing to do."""
    tpath = hook.get("transcript_path")
    if not tpath or not os.path.exists(tpath):
        return None
    recs, raw = load(tpath)
    if not is_sweep_session(raw):
        return None
    text = hook.get("last_assistant_message") or last_assistant_text(recs)
    if not text:
        return None
    m = HEADING.match(text.lstrip())
    if not m:
        return None
    folder = reports_dir(config_path)
    if not folder:
        print("save_sweep_report: no Sweep reports folder configured; skipped", file=sys.stderr)
        return None
    path = target_path(recs, folder, m.group(1))
    if not dry_run:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.strip() + "\n")
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--transcript", help="run against a transcript instead of hook stdin")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.transcript:
            hook = {"transcript_path": a.transcript}
        else:
            raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")  # not the console code page
            hook = json.loads(raw) if raw.strip() else {}
        path = run(hook, a.config, a.dry_run)
        if path:
            print(f"save_sweep_report: {'would write' if a.dry_run else 'wrote'} {path}", file=sys.stderr)
    except Exception as e:  # a hook must never break the session
        print(f"save_sweep_report: skipped ({e})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
