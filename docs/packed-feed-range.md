# Packed exact feed read reduction

15:00 KST Dec 25 production run: 667 rankings, 27/27 scopes, all 3 public
feeds fresh. Retention v2 reduced equal-window billed reads 73,401 to 34,817
(52.6%), writes 307. The 15-minute cadence is still disabled.

A read-only comparison of the actual KR production cohort (run 51737715972)
validated zero captured_bucket mismatches across all 9,610 rows and exact
identical 183 feed video result rows:
- Feed cohort metadata: 3,267 -> 10 D1 rows read.
- Feed video deduplication: 4,585 -> 1,328 rows read.
- Total 6,514 fewer rows for this market. Approx 19,542/3 markets if
  similar; this is an estimate until actual combined collector is measured.

The packed cron already saves each snapshot using floor(captured_at/900).
Restrict exact-bucket queries with the redundant half-open timestamp range
and explicitly use the existing region/captured_at index. Preserve legacy
queries, real data, same cohort and dedup selection, and current cron.
No schema migration, binding or policy flag change.

Tests: actual SQLite packed schema verifies equivalent metadata and rank rows
across many historical cohorts and 3 markets, half-open range and index
plan; built Worker integration checks the 27-scope scheduled entry point
and its exact bindings.

## Remaining free-tier risk

An observed noncollector 25-minute window used 115,994 D1 rows across ten
queries; one 7-day signal-validation query read 92,154. A direct SQL rewrite
was exact but used more billed reads (91,669 -> 97,753), so don't use it.
Consider a shared durable retrospective validation result with explicit
as-of date and bounded staggered refresh (6-12h, not per visitor), while
preserving the real validation metric and the live early signals.
Re-measure actual combined 15-minute budget including HTTP, metadata
rollover, retention writes and storage. Do not infer steady-state safety
from this query proof alone.
