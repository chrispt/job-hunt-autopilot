# How it works

![How Job Hunt Autopilot works](images/how-it-works.svg)

## How a day runs

1. **Weekday mornings, `daily-sweep`.** Takes a lock, refreshes two date-windowed views,
   reads the queue and applied views, and decides a discovery gate from one SQL aggregate:
   under the threshold of fresh above-floor roles it runs full mode (every query by location
   plus every LinkedIn alert digest); over it, light mode (digests plus a few core Remote
   searches). `scripts/discover.py` turns the session transcript into screened, deduped
   candidates; the model scores and creates rows; `scripts/audit.py` prints a coverage block
   derived from the transcript. Then email reconciliation, then the report: packets ready,
   standouts, Top 3, outreach owed with drafts, follow-ups due.
2. **Mon/Wed/Fri, `apply-prep`.** Reads the ranked queue, prefers standouts (a company where
   you know someone; that role also goes on a referral hold so the ask goes out first), reads
   the JD through a ladder that works unattended, re-scores, gates, tailors your resume and
   cover letter from your master file, makes PDFs, drafts outreach, writes a manifest with a
   "claims changed vs master" section, and sets `Packet Ready`.
3. **You and the agent, `/apply <Company>`.** It fills the application from your profile and
   standing answers, attaches the packet's PDFs, and stops at Submit for your check. After you
   submit, it opens one LinkedIn tab per contact with the note typed in, and you click Send.
4. **Fridays, `funnel-review`.** Funnel metrics, packets built vs submitted, a coverage audit
   of the week's sweeps, rejection patterns, a standing-queue re-screen when a rule changed,
   and the pipeline snapshot refresh.

## What is in the box

| Piece | What it does |
|---|---|
| `skills/` | `daily-sweep`, `apply-prep`, `apply-assist`, `interview-prep`, `referral-match`, `funnel-review`, `cert-nudge`, `setup` |
| `commands/` | `/sweep`, `/apply`, `/apply-prep`, `/interview-prep`, `/job-status`, `/referral-match`, `/setup-job-search` |
| `agents/job-agent.md` | The conversational front door |
| `scripts/` | Transcript audit, discovery pipeline, digest parser, intake screen, dedup, row compaction, lock, snapshot merge; tests in `scripts/tests` |
| `context/` | Your profile and rules (templates), Notion schema and views, ATS learnings, the incident log |
| `data/` | Queries and gate, screen rules, exclusions, Notion ids (gitignored) |
| `scheduled-tasks/` | The three wrapper prompts the setup skill installs |

Every rule in the plugin exists because something went wrong once.
[`context/incident-log.md`](../context/incident-log.md) keeps those stories, with names
removed, so you can judge whether a rule applies to you.
