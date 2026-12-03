# Contributing

Issues and suggestions are welcome. Bug reports, ATS notes for platforms the plugin does not
cover yet, and ideas for the screening and audit logic are the most useful.

## How this repository is produced

The public tree is **generated** from a private source repository by a build script, which
redacts personal data and overlays the community templates. Anything committed here that the
build does not produce is removed on the next build. That has one practical consequence for
you: **a pull request cannot be merged as-is.** The maintainer ports accepted changes into the
source by hand and credits you in the commit and the changelog. Opening a pull request is still
a good way to show exactly what you mean, and small, focused ones are easiest to port.

If you would rather not write code, open an issue describing the problem or the idea.

## Running the tests

The scripts use only the Python standard library (3.11 or newer). From the repository root:

```
python -m unittest discover -s scripts/tests
```

The same command runs in GitHub Actions on Linux and Windows for Python 3.11 and 3.13. Two
tests are skipped unless private transcripts are present on the machine; that is expected.

## Style

- **Standard library only.** No third-party packages in `scripts/`. If a feature needs one,
  open an issue first.
- Keep rules in data files (`data/queries.json`, `data/screens.json`) rather than in code or
  prose where a script applies them.
- Add or update a test for any change in `scripts/`.
- Do not weaken the automation boundary in `context/ats-learnings.md`: nothing submits, sends
  or fabricates on the user's behalf.
- Plain, direct writing in docs and comments.

## Do not post personal data

Never paste resumes, Notion exports, email content, job-search transcripts or tokens into an
issue or pull request. Scrub names, ids, addresses and employers first. If a bug only shows up
with real data, describe its shape instead.
