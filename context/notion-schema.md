# Notion Job Tracker Schema

`/setup-job-search` creates this database and its views for you and writes the ids into
`data/notion.json`. Every skill reads ids from there; this file is the human-readable
catalogue.

## Field schema

| Field | Type | Options / notes |
|---|---|---|
| Company | title | `❌ ` prefix marks a rejected company (see marker rule) |
| Role | text | exact job title |
| Job URL | url | |
| Salary Range | text | |
| Notes | text | append-only convention; `JD screen:` line written by apply-assist; `Indeed id:` line by the sweep |
| Status | select | To Apply · Applied · Interviewing · Offer · Rejected · Withdrawn · Ghosted · Aged Out |
| Source | select | LinkedIn · Indeed · Referral · Direct · Other |
| Priority | select | 🥇 Core target · 🥈 Adjacent · 🥉 General (option order = sort order; rename to your tracks) |
| Track | select | your target tracks, e.g. AI PM · Technical PM · CS Leader · Enablement |
| Match % | number | |
| ATS | select | Greenhouse · Ashby · Workday · Lever · iCIMS · Direct · Other (add as you meet them) |
| Easy Apply / Rejected / Application Confirmed / Cover Letter | checkbox | |
| Date Applied / Follow Up Date / Interview Date / Outreach Sent / Packet Ready | date | |
| Created | created time | auto; the age source for every view and script |
| Days Old | formula | `dateBetween(now(), prop("Created"), "days")`; UI only |
| Days Since Applied | formula | `dateBetween(now(), prop("Date Applied"), "days")` |
| Track Tier | formula | queue sort key: 0 for your first-choice track, 2 for a track you only want with a warm path, 1 for everything else; a blank Track falls back to title patterns. See "Queue ranking" below |
| Title Tier | formula | 1 when Role carries a level word (senior, sr, principal, staff, lead, director, head), else 0 |
| Company Size | select | 1-50 · 51-200 · 201-1000 · 1001-5000 · 5001-10000 · 10001+ (headcount band of the hiring brand; option names cannot contain commas). See "Company size convention" |
| Size Source | select | LinkedIn · Indeed · Posting · Estimate (where the band came from; Estimate is model knowledge and is reported apart) |
| Recruiter Name / Recruiter LinkedIn / Resume URL / Cover Letter URL | text / url | |

**Status must be set explicitly on every create.** The connector's create path applies no UI
default. The sweep verifies with the null-check view after every create batch and
`scripts/audit.py` flags any create payload without Status.

**Adding a select option:** do it in the Notion UI. `ALTER COLUMN ... SET SELECT(...)` replaces
the whole option list.

## Saved views (quota-exempt reads)

View-mode queries cost no `Query Data Source` quota; SQL and rows mode share a cap that runs
out mid-run on free and Plus plans. Every routine read goes through one of these views.
Results carry every property and spill to a file; pipe that file through
`scripts/notion_rows.py`.

| View | Key in `data/notion.json` | Filter / sort |
|---|---|---|
| ⚠ Status integrity | `status_integrity` | Status is empty |
| ⚙ Fresh queue | `fresh_queue` | To Apply, Match ≥ 55, Created ≥ today−14 (date refreshed by the sweep each run), Packet Ready empty; Priority asc, Created asc |
| ⚙ Ranked queue | `ranked_queue` | To Apply, Match ≥ 55, Packet Ready empty; Track Tier asc, Title Tier asc, Created desc, Priority asc |
| ⚙ Applied open | `applied_open` | Status = Applied; Date Applied asc |
| ⚙ Outreach owed | `outreach_owed` | Applied or Interviewing, Outreach Sent empty |
| ⚙ Packets ready | `packets_ready` | To Apply, Packet Ready not empty |
| ⚙ Added last 7 days | `added_last_7_days` | Created ≥ today−7 (date refreshed each run) |
| ⚙ Age-out candidates | `age_out_candidates` | To Apply, Packet Ready empty, (Created ≤ today−60 OR (Created ≤ today−45 AND Match < 70)) |
| ⚙ Snapshot slice | `snapshot_slice` | Created within a date window (rewritten per slice) |
| ⚙ Size missing | `size_missing` | Date Applied is not empty AND Company Size is empty; Date Applied asc |

The view DSL has no relative dates, so the windowed views carry an absolute date the sweep
rewrites at Step 0 with `notion-update-view`.

## Company size convention

Company Size and Size Source record how big the employer is, so the funnel review can report
the interview rate by company size.

- **Bands, not numbers:** `1-50`, `51-200`, `201-1000`, `1001-5000`, `5001-10000`, `10001+`.
  `scripts/company_size.py band "<text>"` maps source text (including LinkedIn's finer
  buckets) to a band and returns nothing for a range that covers two bands. Band edges,
  labels, `min_n` and the collapsed grouping live in `data/screens.json` "company_size".
- **Size the hiring brand as the source lists it,** not a parent company.
- **Applied rows only.** Rows you never applied to stay empty.
- **Size Source:** `LinkedIn` (company page), `Indeed` (`get_company_data`), `Posting`
  (headcount stated in the job posting), `Estimate` (model knowledge, only when the band is
  not in doubt).
- **Written only to the two properties,** never to Notes.
- **Reporting:** sourced sizes are the headline; Estimate and Unknown are separate rows, so
  the rows add up to the applied total. An application counts as interviewed when it has an
  Interview Date or its Status is Interviewing or Offer, even if it was rejected later.
  Report "x of n" and never a bare percentage for a band under `min_n` applications.

## The sweep aggregate (one SQL call per run)

Substitute the data source from `data/notion.json`:

```sql
SELECT
  SUM(CASE WHEN Status='To Apply' AND "Match %">=55 AND date(createdTime)>=date('now','-14 days') AND "date:Packet Ready:start" IS NULL THEN 1 ELSE 0 END) AS fresh_queue,
  SUM(CASE WHEN Status IS NULL THEN 1 ELSE 0 END) AS null_status,
  SUM(CASE WHEN Status='To Apply' AND "Match %">=70 THEN 1 ELSE 0 END) AS band_70,
  SUM(CASE WHEN Status='To Apply' AND "Match %">=55 AND "Match %"<70 THEN 1 ELSE 0 END) AS band_55,
  SUM(CASE WHEN Status='To Apply' AND ("Match %"<55 OR "Match %" IS NULL) THEN 1 ELSE 0 END) AS band_below,
  SUM(CASE WHEN Status='Applied' THEN 1 ELSE 0 END) AS applied,
  SUM(CASE WHEN "date:Packet Ready:start" IS NOT NULL AND Status='To Apply' THEN 1 ELSE 0 END) AS packets_ready
FROM "collection://<data_source_id>"
```

## SQL-mode quirks

Date properties are `"date:<Property>:start"`; created time is `createdTime`. Result pages cap
at ~100 rows and `has_more: false` on page 1 is not an end-of-table signal. Never dedup with a
full-table pull; use `scripts/dedup_query.py` plus the one confirmation `IN (...)` query it
prints. Formula properties are not queryable in SQL and come back as references in view mode;
compute age from `Created`.

## Conventions

- **Queue ranking**: read the ⚙ Ranked queue view (floor-gated). It sorts server-side on Track
  Tier, Title Tier, Created newest first, then Priority; `scripts/queue_rank.py` mirrors the
  order from raw fields and applies the packet gate. Patterns and thresholds are in
  `data/screens.json` "ranking": edit the track names and title patterns to match your search,
  and keep the two Notion formulas in step. Tier 0 is your first-choice track, tier 2 a track
  you only want with a warm path (a cold tier 2 role gets no packet, listed as track-only).
  Senior-level titles are demoted, never screened out. Match % is a floor, not a ranking
  signal. Packets-ready rows are listed first; standouts (a company in your connections
  roster) jump the order inside their own tier for `apply-prep`. A role with a warm contact
  carries `Referral ask drafted <date> (<contact>)` in Notes from packet build (ask owed: not
  on a hold, not warm), then `Referral hold: ask sent <date>, apply by <date> (<contact>)`
  once you confirm you sent the ask. It is not submitted while the ask is owed or the hold is
  open; an old `Referral hold: ask drafted` line counts as ask owed.
  `scripts/notion_rows.py --referral` reads the state. `queue_rank.py --target` counts warm
  first-choice-track applications this Monday-to-Sunday week against
  `ranking.targets.warm_ai_pm_per_week`. Each row's `warm_state` (sent, hiring_team,
  source_referral, drafted, contact, denied, none) says why it is or is not warm: a drafted ask,
  a bare contact and a denied refer.me request are not.
- **Needs a decision from you:** when `apply-prep` declines a role for a reason only you can
  settle (a relocation, a salary below your floor), it appends `Needs the candidate
  <YYYY-MM-DD>: <reason>` to Notes and skips the row from then on; `queue_rank.py` marks it
  `packet_eligible` false with reason "decision", and the morning report lists such rows once
  for a yes or no. Your answer is a `Needs the candidate resolved <date>: <call>` line. The last line decides.
- **Packet backlog cap:** `ranking.packet_backlog_max` (10) in `data/screens.json`. At the cap
  `apply-prep` builds only warm or first-choice-track packets and proposes Withdrawn or Aged
  Out for dead or stale old packets without writing them. `queue_rank.py --submit-list` prints
  the submit-next list (warm first, then track, newest posting, oldest packet; top 5). A packet
  is ready only when its PDF check finished; otherwise Packet Ready stays empty and Notes carry
  `Packet incomplete <date>: <what is missing>`.
  Formulas: `Track Tier = ifs(prop("Track") == "<tier 0 track>", 0, prop("Track") == "<tier 2
  track>", 2, !empty(prop("Track")), 1, 1)`; `Title Tier = if(test(lower(prop("Role")),
  "\\b(senior|sr|principal|staff|lead|director|head)\\b"), 1, 0)`.
- **Follow-up & ghosting**: on submission set Follow Up Date = Date Applied + 5 business days.
  The sweep drafts a nudge when it arrives and sends nothing. `scripts/hygiene.py` then finds
  overdue follow-ups with no `Final nudge drafted <date>` Notes line (one last nudge, drafted
  for you to send) and Applied rows with 30+ days of silence, no Interview Date and no open
  referral hold. The sweep checks Gmail for the requisition before setting Ghosted and appends
  a dated Notes line; anything ambiguous goes to review instead.
- **Age-out**: `Aged Out` marks a To Apply row never applied to and too old for a packet (60+
  days, or 45+ days under 70%). Dedup treats it like Withdrawn. Bulk-set it from the
  ⚙ Age-out candidates view in the Notion UI.
- **Exclusion list**: `data/exclusions.md` holds company-level deliberate passes.
- **Rejection marker (MANDATORY)**: when setting Status = Rejected, in the same call set the
  Rejected checkbox and prefix the Company title with `❌ `. Never `~~strikethrough~~`.
- **No delete tool**: removal is always a Status change plus, for Withdrawn, a dated Notes line.
