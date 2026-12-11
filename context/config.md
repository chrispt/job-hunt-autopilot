# Environment Bindings & File Conventions (single source of truth)

Tool identifiers, file paths, and naming conventions live here and ONLY here. Skills reference
this file instead of inlining ids or paths. `/setup-job-search` fills in the placeholders.

## Runtime: paths, scripts, run directory

| Binding | Value |
|---|---|
| Python | `<path to python 3.11+>` (Git Bash form too, e.g. `/c/Python314/python`). Always run with `PYTHONIOENCODING=utf-8`; pipeline text carries `❌` and `™` characters that break the default Windows console codec |
| Plugin root at runtime | `${CLAUDE_PLUGIN_ROOT}`; if empty, the installed plugin path under `~/.claude/plugins/cache/<marketplace>/job-search-agent/<version>/` |
| Scripts | `${CLAUDE_PLUGIN_ROOT}/scripts/`: `audit.py`, `discover.py`, `candidates.py`, `screen.py`, `dedup_query.py`, `parse_linkedin_digest.py`, `normalize.py`, `notion_rows.py`, `queue_rank.py`, `hygiene.py`, `company_size.py`, `lock.py`, `snapshot_build.py`, `ats_check.py` (JD term coverage and PDF parse check; uses `pypdf` if installed, `python -m pip install pypdf`, and reports SKIPPED without it); tests in `scripts/tests/` |
| Run files | `${CLAUDE_PLUGIN_ROOT}/runs/<date>/` (ephemeral) |
| Sweep reports | `<your documents folder>\Sweep Reports\<YYYY-MM-DD>.md`, one per daily-sweep run, written before the final message. Keep it outside the plugin folder: `runs/` is gone after an update |
| Locks | `${CLAUDE_PLUGIN_ROOT}/data/locks/<task>.lock`, 3 h staleness |
| Pipeline snapshot | `data/pipeline-snapshot.json`, refreshed weekly by `funnel-review` |
| Session transcript | `~/.claude/projects/<cwd slug>/$CLAUDE_CODE_SESSION_ID.jsonl`; `audit.py` locates it itself |
| Discovery queries and gate | `data/queries.json` |
| Intake screens | `data/screens.json` + `data/exclusions.md` |
| Notion ids | `data/notion.json` (written by setup) and the view catalogue in `notion-schema.md` |

## Source vs installed copy, and where your files live

The installed copy under the plugin cache is what executes, and an update installs a new version
folder. Your personal files (listed in `data/userdata-files.json`: profile, accuracy rules, this
file, Notion ids, queries, screens, exclusions, pipeline snapshot) are therefore kept in the
plugin's persistent data folder, `~/.claude/plugins/data/job-search-agent-<marketplace>/`.
`scripts/userdata.py` restores them into each new version folder at session start and saves
edits at the end of every turn. Edit them where the skills read them, in the plugin folder; do
not edit the data folder by hand unless you know why. `python scripts/userdata.py status` shows
what is saved. `scripts/audit.py` on the next scheduled run proves which instructions ran.

## Tool bindings

| Binding | Value | Notes |
|---|---|---|
| Indeed job search | `mcp__<indeed server id>__search_jobs` | Find the id with a tool search for `search_jobs`; pin the full name here so the right server answers |
| Indeed company data | `mcp__<indeed server id>__get_company_data` | Company metadata including number of employees; used for Company Size. Check that the company it matched is the one on the row |
| Indeed job details | `mcp__<indeed server id>__get_job_details` | Takes the `JOBSEARCH_...` id from a search result, not the short link. First rung of the JD read ladder |
| LinkedIn alert sender | `jobalerts-noreply@linkedin.com` | Also in `data/queries.json` for `audit.py`. Set up LinkedIn job alerts (email, daily) for each of your queries |

Board quirks: Indeed has no posted-date parameter, so `screen.py` post-filters on the
"Posted on" field; neither board pages beyond ~10 results per query.

## Master resume

- **Path**: `<your documents folder>\<Lastname_Firstname>_Resume.docx` (a local copy that syncs
  to cloud storage). Tailoring always starts from this file, never from a previously tailored
  version.
- **Live-read recipe**: if a cloud-drive connector is available, read the master by file id
  (record the id here) for scoring; otherwise read the local file. Reuse within a session.

## Tailored-document naming & save location

| Type | Filename |
|---|---|
| Tailored resume | `<Lastname_Firstname>_Resume.docx` (+ `.pdf`) |
| Cover letter | `<Lastname_Firstname>_CoverLetter.docx` (+ `.pdf`) |

Save to `<your documents folder>\<Company> - <Role>\`. The company name never appears in the
filename: the uploaded file is what the employer receives. A PDF is generated alongside each
`.docx` at build time (some ATSes accept PDF only). At form-fill time the agent attaches them
from a per-session scratchpad copy, verified against these originals (see `ats-learnings.md`);
this folder stays the record.

## LinkedIn connections roster

- **Path**: `<your documents folder>\network\Connections.csv`, exported yourself via LinkedIn's
  "Get a copy of your data" (never a scrape). Used by `referral-match`, the standout rule, and
  `apply-prep`.

## JD read ladder (used by apply-prep and apply-assist step 3)

Note for the JD term map (apply-assist step 5b): `WebFetch` summarizes pages through a model
and paraphrases them. For the term list, fetch the raw text (`curl` to a scratch file, strip
the HTML) so the terms are the posting's own words. LinkedIn's public
`jobs-guest/jobs/api/jobPosting/<job id>` endpoint returns the posting anonymously.

Anonymous fetches of LinkedIn and `to.indeed.com` URLs never return the posting. Read a JD
through the first rung that works and record which one:

1. **Indeed row**: `get_job_details` with the `JOBSEARCH_...` id (the sweep writes it into
   Notes as `Indeed id: ...`).
2. **Employer / ATS URL** via `WebFetch` on the platform's JSON endpoint:
   Greenhouse `https://boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?content=true`;
   Lever `https://api.lever.co/v0/postings/<company>/<id>`; Ashby
   `https://api.ashbyhq.com/posting-api/job-board/<org>`; Workday
   `https://<tenant>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/job/<path>`. A bare shell
   render is inconclusive, never a closed signal.
3. **LinkedIn URL, or rung 2 inconclusive**: the Claude in Chrome extension (logged in). A page
   reading "No longer accepting applications" is a positive closed signal.
4. **Nothing rendered**: flag "JD unreadable by every path, possibly expired, not withdrawn"
   and move on. Never withdraw a row on an empty render.

**Liveness is a separate check.** LinkedIn's `jobs-guest` endpoint is fine for the JD text but
lags on status: a missing "No longer accepting applications" notice there is inconclusive.
Before building or rebuilding a packet, confirm the req appears on the employer's own ATS job
list (Greenhouse `boards-api.greenhouse.io/v1/boards/<board>/jobs`, Ashby posting-api, Lever
`api.lever.co/v0/postings/<company>`, Workday CXS search: POST
`/wday/cxs/<tenant>/<site>/jobs` with `{"appliedFacets":{},"limit":20,"offset":0,"searchText":"<title>"}`,
Workable) or on logged-in LinkedIn via the extension, which also shows the workplace type
(On-site / Hybrid / Remote) to check against your location rule. To find the ATS, follow
LinkedIn's "Apply on company website" link and read only the origin and path, or use the
employer's careers page. Record `Liveness: <source>, <date>` in the manifest; if nothing
reliable answers, do not build.

## Referral-site policy

If you use a cold-referral marketplace, keep it manual: its terms typically forbid scraping and
unsolicited messaging of referrers. `referral-match` only lists candidates for you to act on.
