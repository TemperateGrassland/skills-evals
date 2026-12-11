Write an incident summary for engineering leadership from the notes below. Return only the summary, in Markdown.

On-call notes:
- 2026-11-30 14:02 UTC alerts fire, checkout API 5xx rate 38%
- 14:09 IC paged, suspect DB, CPU on primary at 97%
- 14:21 found new nightly reporting job (deployed that morning) running full table scan on orders, no index on created_at
- 14:26 killed job, 5xx back under 1% by 14:31
- ~2,300 failed checkouts, est revenue at risk $61k, most customers retried
- action items: add index, move reporting to read replica, add query timeout, deploy review checklist for scheduled jobs
