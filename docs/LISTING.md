# Job Hunt Autopilot: a self-auditing job search for Claude Code

A Claude Code plugin that runs the busywork of a job search. You make every decision. It
installs as `job-search-agent`.

**Pay what you want. Free is a valid price.**

You do not need more job postings. You need the ones you already found turned into finished
applications, on a schedule, without the tool quietly skipping steps and telling you it did
everything. That is what this plugin does.

## What it does

- **Finds roles on weekday mornings** from Indeed and your own LinkedIn alert emails, screens
  them against rules you wrote down (titles to skip, salary floor, deal-breaker domains),
  dedups them, and files them in a Notion pipeline it keeps honest.
- **Gates discovery on your queue.** When you already have more fresh roles than you can apply
  to, it searches less and prepares more. It never stops reading your alerts, so a great
  posting still surfaces.
- **Builds application packets three mornings a week:** reads the real job description,
  re-scores the fit, tailors your resume and cover letter from your master file, makes PDFs,
  drafts three outreach messages, and writes a manifest that lists exactly which claims
  changed so you review a diff, not a document.
- **Reconciles your inbox** (rejections, interviews, confirmations) into the pipeline and
  tells you what follow-up is due, with the one-line nudge already drafted.
- **Audits itself from the session transcript.** Every run ends with a coverage block derived
  from what the tools actually returned, not from the model's summary. A skipped search or an
  unopened digest shows up as such.
- **Reviews the week on Fridays:** applications out, packets built vs submitted, rejection
  patterns, and one concrete adjustment for next week.

When you apply, it fills the form from your profile, attaches the files, and sets up the
LinkedIn outreach. You do the last mile every time: login, attestations, Submit, and Send.
Nothing here sends or submits on your behalf.

## What you get

A Claude Code plugin (skills, commands, an agent, eleven Python scripts with tests), a setup
skill that creates the Notion database and views for you, templates for your profile and
rules, wrapper prompts for the scheduled tasks, and an incident log that explains why every
rule exists.

## What you need

A paid Claude subscription or an Anthropic Console account, and Claude Code (the Claude
desktop app, which has it built in, or the terminal CLI). The desktop app is what runs the
weekday schedule by itself; with the CLI alone you start each run by hand. Also: Python 3.11+;
a Notion workspace (free plan is fine); Gmail; an Indeed job-search connector; optionally
Google Drive and the Claude in Chrome extension. Windows, macOS and Linux; the PDF step uses
Word on Windows and degrades to .docx elsewhere.

## Install

1. `claude plugin marketplace add chrispt/job-hunt-autopilot`
2. `claude plugin install job-search-agent@job-hunt-autopilot`
3. Connect Notion and Gmail, then run `/setup-job-search`

Your profile and settings are saved outside the version folder, so updates do not wipe them. Desktop-app steps are in `docs/install.md` and updating is in `docs/updating.md`.

## Honest limits

It is opinionated: it assumes a Notion pipeline, a master resume you keep truthful, and that
you will do a ten-minute last mile per application. It is not a mass-apply bot and will not
become one. ATS platforms change; the ATS notes cover Greenhouse, Workday, Oracle HCM and
iCIMS as of September 2026.

## Support and donations

No support contract; issues and suggestions on GitHub are welcome (see `CONTRIBUTING.md`; pull
requests are ported by hand because this tree is generated). If it helps, see `DONATING.md`.
Licence: MIT.

Built by Chris Pohlad-Thomas, an AI product manager, and used during his own job search.
https://www.linkedin.com/in/chrispohladthomas
