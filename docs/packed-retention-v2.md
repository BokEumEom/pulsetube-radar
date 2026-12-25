# Packed retention v2 rollout (draft)
 
The 11:00 KST Dec 25 collection reached 27/27. Its observed eight-minute
D1 window was 73,312 reads / 299 writes (includes HTTP and verification).
The two empty cleanup SELECT equivalents independently read 19,450 and
9,557 rows; last-success lookup read 954. The sampled baseline estimate
misled: a direct KR A/B found 2,477 vs 2,495 rows with identical 189
results, so this PR leaves baseline refresh unchanged.

## Changes
- Index global timestamp/id for exact, oldest-first 30-day expiry (27/run),
  and partially index successful completion timestamps for exact status
  lookup even when runs complete out of order.
- Sweep only fully closed UTC hours beyond 24h, conserving more detail at
  the boundary (up to 59 minutes), and only up to 24 hours at a time.
  Persist the next unprocessed hour; delete at most 108 duplicate
  snapshots per invocation. Keep newest actual observation for every
  region/scope/hour, including incomplete cohorts. No data synthesis.
  15-minute steady-state duplicate arrivals are 81/hour; cleanup can
  clear 108/run, while oldest expiry (27/run) exceeds steady hourly
  expiration. The cursor commits in the same atomic D1 batch as deletes,
  advances only when the window contains no remaining duplicates, and
  guarded SQL won't advance after an intervening rewind.
- A trigger rewinds the cursor for inserts or changes to captured_at behind
  it so old delayed writes are not lost. Old hours before the 30-day cutoff
  are left to exact bounded expiry. Initial cursor is earliest existing
  data; the sweep catches up in bounded passes.
- Runtime flag defaults to zero; legacy and unrelated UI/API behavior,
  derived-metrics approval gate, existing cadence and original DB remain
  untouched. Flag is effective only for packed-v1.

## Stage and verify before deployment
1. Use a *separate* packed staging DB with representative history, not the
   existing preview shared with production. Verify source and target
   distinct, and check free daily write headroom before building indexes.
   Apply only `db/packed-retention-v2.sql` (additive, idempotent; no deletes).
   Confirm D1 supports its triggers, expected indexes, cursor and query
   plans. Do not run on the original or production DB during draft testing.
2. Enable flag in staging only, verify no read/write failures, compare
   actual old/new D1 per-statement rows_read/written. Verify all 27 scopes,
   exact latest per hourly scope, retained recent detail and 30-day charts,
   delayed/partial captures and failed/retried cleanup. At 2h cadence the
   initial 24h windows can take multiple cycles. Measure cursor lag and
   drain backlog; no unlimited cleanup or silent skipping. Observe
   representative 15m collections in isolated staging or a controlled
   safe trial, including daily rollover; measure actual account-wide
   resource use and storage growth, with headroom for HTTP/API traffic.
3. Before production, confirm safe daily remaining quota for one-time
   index writes, original DB retained and rollback. Deploy schema first
   against exact packed target at idle, verify plans and then enable flag
   with build config, keeping current 2h schedule. Rollback flag to zero
   restores prior runtime. Do not remove additive indexes/triggers until
   a separate reviewed cleanup.
4. 15m schedule is a separate change only after evidence; goal ~40k
   reads / 800 writes or better per slot at 96 runs/day, including
   account-wide margin and realistic 30-day steady size <500MB.
   Do not raise subscription. Continue to count YouTube API quota
   including public discovery and fallback traffic.

## Isolated local D1 evidence
`node scripts/bench-packed-retention-v2.mjs` executes against local Miniflare
D1 (no remote credentials). With a synthetic 21,303-snapshot, 950-run
30-day fixture, D1 meta reported expiry 21,304 → 1 read, an empty closed-hour
dedup 40,096 → 55 reads, last-success 1,900 → 1 read; all returned the same
results. The idle cleanup batch read 52 rows (including expiration of
collector logs); a simulated 2-hour advancement deleted 108 old snapshots
(27 expired + 81 hourly duplicates) with a 1,080-read / 229-write batch,
excluding a single cursor lookup. The synthetic fixture has tiny payloads;
these measurements validate the query/transaction path, not full prod
storage or collector quota. New index creation billed 21,304 + 951 local
writes in this fixture; measure target size and real free quota first.
The test script does not contact YouTube or Cloudflare production.

No claim of actual production D1 cost reduction until isolated staging and
a controlled live validation measure it.
