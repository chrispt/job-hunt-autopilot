# Job Hunt Autopilot

**A Claude Code plugin that runs the busywork of a job search. You make every decision.**

The plugin installs as `job-search-agent` (the repository name is Job Hunt Autopilot).

[![Latest release](https://img.shields.io/github/v/release/chrispt/job-hunt-autopilot?display_name=tag&sort=semver)](https://github.com/chrispt/job-hunt-autopilot/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Tests](https://img.shields.io/github/actions/workflow/status/chrispt/job-hunt-autopilot/tests.yml?branch=master&label=tests)](https://github.com/chrispt/job-hunt-autopilot/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](docs/install.md#requirements)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-0f6b6b.svg)](docs/install.md)

![How Job Hunt Autopilot works: Find, Screen, Tailor, Apply, Track, Measure](docs/images/how-it-works.svg)

## What it does

- **Finds roles on a schedule.** Weekday mornings it reads job-board searches and your own
  LinkedIn alert emails, screens them against rules you wrote down, and files what survives in
  a Notion pipeline.
- **Builds application packets.** Three mornings a week it reads the real job description,
  re-scores the fit, tailors your resume and cover letter from your master file, and lists
  exactly which claims changed so you review a diff, not a document.
- **Fills the form, then stops.** It fills the application from your profile, attaches the
  files and sets up the LinkedIn outreach. Login, attestations, Submit and Send are yours.
- **Keeps the pipeline honest.** It reconciles your inbox (rejections, interviews,
  confirmations) into Notion and tells you which follow-ups are due.
- **Audits itself.** Every run ends with a coverage block derived from the session transcript,
  not from the model's own summary, so a skipped search shows up as skipped. A Friday review
  covers the funnel and proposes one adjustment.

It was built for one job seeker's search over four months and then generalized. Every rule in
it exists because something went wrong once; [`context/incident-log.md`](context/incident-log.md)
keeps the stories (names removed).

## Quick start

You need Claude Code (the desktop app or the terminal CLI), Python 3.11 or newer, and a Notion
workspace. Full requirements, including the connectors, are in [docs/install.md](docs/install.md).

```
claude plugin marketplace add chrispt/job-hunt-autopilot
claude plugin install job-search-agent@job-hunt-autopilot
```

Then restart Claude Code (or run `/reload-plugins`), connect Notion and Gmail, and run
`/setup-job-search`. It creates the Notion database and saved views and walks you through your
profile, accuracy rules, search queries, screens and the scheduled tasks. Run `/sweep` once
while you watch, then `/apply-prep 1`.

- [docs/install.md](docs/install.md): requirements, connectors, every install route (terminal,
  in-session command, desktop app, clone), and troubleshooting.
- [docs/updating.md](docs/updating.md): where your settings are saved, update commands, and
  moving from 0.2.x.
- [docs/how-it-works.md](docs/how-it-works.md): how a day runs and what is in the box.

## Design principles

- **Nothing submits, sends, or fabricates.** The automation boundary is written down in
  `context/ats-learnings.md`. The agent fills only what your profile and standing answers
  cover; attestations, logins, uncovered questions, Submit and Send are yours.
- **Coverage claims come from the transcript,** never from the model's own summary.
- **Rules live in data files** (`queries.json`, `screens.json`, `exclusions.md`), not in prose.
- **The daily output is something you can act on in ten minutes,** not a longer list.
- **Only terms-of-service-clean sources:** job-board connectors, your own LinkedIn alert emails
  and your connections export. No scrapers.

## Privacy

Everything runs inside your own accounts and on your own machine. `data/notion.json`, the
pipeline snapshot, run files and locks are gitignored. Your profile and rules are files you
own; do not publish a fork without scrubbing them. To report a security problem, see
[SECURITY.md](SECURITY.md).

## Contributing

Issues and suggestions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Release notes are
in [CHANGELOG.md](CHANGELOG.md).

## Built by

Built by Chris Pohlad-Thomas, an AI product manager, and used during his own job search.
[LinkedIn](https://www.linkedin.com/in/chrispohladthomas) | [GitHub](https://github.com/chrispt)

## License

MIT. See [LICENSE](LICENSE). The product page text is in [docs/LISTING.md](docs/LISTING.md).
Donations are welcome and never required: see [DONATING.md](DONATING.md).
