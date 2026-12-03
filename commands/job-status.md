---
description: Quick read of the job search pipeline, packets ready, what's aging, what's due for follow-up, what to apply to today
---

Give the candidate a quick, conversational status read on their Notion Job Search Pipeline (schema and
saved views in `context/notion-schema.md`) without running a full sweep or funnel review.
Use the saved views (quota-exempt) and `scripts/notion_rows.py` to compact the results. Pass
`--referral` for the "⚙ Packets ready", "⚙ Ranked queue" and "⚙ Applied open" pulls so each row
carries its referral-ask state (`ask_owed`, `hold`, `hold_due`, `resolved`; rules in
`skills/apply-assist` step 5a):

- **Packets ready** ("⚙ Packets ready" view): roles with a tailored packet waiting for them
  to submit, with days since the packet was built.
- **Asks owed** (split out 2026-11-12): rows in `ask_owed`, meaning the referral ask was
  drafted (`Referral ask drafted`, or an old `Referral hold: ask drafted` line with no later
  sent line) and the candidate has not confirmed sending it. List contact, company and days since
  drafting, oldest first, and put this list **first** in the read: no hold is running on
  these, so nothing happens until they send. Never show an apply-by date for them; an old
  line's apply-by never counted. On 2026-11-12, 5 of 6 "holds" turned out to be this.
- **Holds** (added 2026-10-26): rows in `hold` or `hold_due`, meaning the ask was confirmed sent
  (`Referral hold: ask sent ...`, or a free-form `Referral ask sent <date>` note) and no
  `Referral received` / `Referral not received` / `Referral hold lifted` line follows. Show
  the contact, sent date and apply-by date; flag `hold_due` rows (apply-by today or past) as
  ready to apply direct now. Find both lists in the results already pulled above (packets are
  built while an ask is owed or held), not with a new query.
- **Weekly warm AI PM target** (added 2026-12-03): "N of 2" warm applications on the AI PM
  track this Monday-to-Sunday week. Pull every row with a Date Applied this week, any Status
  (one small SQL or rows read, not only "⚙ Applied open", since a row that already moved to
  Interviewing or Rejected still counts), then run `scripts/queue_rank.py <rows.json>
  --target --json`. The target is `ranking.targets.warm_ai_pm_per_week` in
  `data/screens.json`. An unsent ask alone is not warm. Say plainly when the week is behind.
- **Warm share:** of the applications in "⚙ Applied open" with a Date Applied in the last 7
  days, how many were warm (a sent or received referral: referral state `hold` or `hold_due`,
  `resolved` with a `sent` value, a `Referral received` line, Source = Referral, or a `Known
  contact:` line). Target is at
  least half; say plainly when the week is below it. An applied row whose referral state is
  still `ask_owed` is **not** warm, whatever its Source says: count it cold and flag it by
  name ("applied with the ask never sent").
- **Outreach owed** ("⚙ Outreach owed" view): applications with no outreach recorded,
  leaving out rows whose Notes carry `Outreach skipped`.
- **Top 3 to apply** from the "⚙ Ranked queue" view (already floor-gated and sorted AI PM
  track first, Manager and plain PM titles ahead of Senior-level titles, newest first, then
  Priority). Run `scripts/queue_rank.py` over the page and skip rows it marks
  `packet_eligible: false`, naming them once as "track-only: cold Enablement, no warm path".
  Then the ≥ 70% tier.
- **Follow-ups due** from "⚙ Applied open": Follow Up Date on or before today, split into
  rows that already had their final nudge (`Final nudge drafted` in Notes) and rows still owed
  one; and Applied rows 30+ days silent with no Interview Date and no open hold (ghost
  candidates, low confidence; the daily sweep checks Gmail and does the writing). Run
  `scripts/hygiene.py` for both lists. Read-only here.
- **Mock rounds owed:** Interviewing rows with a future Interview Date and no `Mock round
  run` line (`hygiene.py` `mock_owed`).
- Counts by Status (To Apply / Applied / Interviewing / Offer / Rejected / Withdrawn /
  Ghosted / Aged Out) if a single SQL aggregate is affordable; otherwise skip the counts
  rather than paging views for them. Group by track as well as Status
  (`GROUP BY CASE WHEN "Track"='Side Gig' THEN 'retail' ELSE 'pm' END, Status`) so the
  PM counts leave Side Gig rows out.
- **Side Gig** (added 2026-11-18): every list above is PM-only. `notion_rows.py` drops
  Track = "Side Gig" rows by default and its output says how many it dropped; never pass
  `--include-side-tracks` here. Give those rows one closing line of their own ("Side Gig: N applied", plus any that moved to Interviewing or Rejected), taken from the dropped
  count on the "⚙ Applied open" pull or the SQL aggregate. Rules: `context/notion-schema.md`,
  "Side tracks".

Read-only: change nothing from this command. To act on anything, hand off to
`apply-assist` (or `apply-prep`), `daily-sweep`, or `referral-match`. For asks owed, offer to
set them up for the candidate to send (apply-assist step 5a, "Put the ask in front of the candidate").
