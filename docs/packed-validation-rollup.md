# Bounded shared 7-day retrospective validation
The early signal list and 2-hour live collector, all markets, 27 scopes, and retention are unchanged. This is a draft; schema and rollout require explicit production approval.

## Choices
A per-edge cache cannot bound scans across locations. Exact SQL rewriting was measured on existing data and used more rows. Use one durable rollup row per market, scheduled at a UTC 4-hour boundary (KR 00/12, US 04/16, JP 08/20), independently of the future 15-minute collector cadence.

- Preserve the original seven-day window and 12-hour maturity math using the exact scheduled epoch as the calculation cutoff. Publish its ISO timestamp, not live ranking freshness.
- Only refresh when the selected market's current nine scopes completed; failures of other markets do not block it. A durable monotonic claim limits aggregate attempts to one per market per slot, even duplicate cron deliveries. Failed claims or computations never replace the last good result; retries wait for next scheduled slot. A backdated result cannot supersede a newer attempt.
- Rollup readers use one primary-key lookup. Missing row or uninitialized claim is gathering (null values), not zero. A real complete computation with no observed signals is legitimately zero. On missing schema return honest storage error; never execute a raw scan on the HTTP path.
- Default rollout off, packed only; separate canonical edge cache key; old packed/legacy path unchanged. Migration additive, no destructive changes. Don't apply to shared preview DB or live source before approval.
- Test source query exact equivalence and row-preserving failure with representative packed data; validate scheduler, HTTP route and default/legacy behavior through the built Worker, measure staged D1 later. Existing live 2h cadence cannot be increased without measured full budget.

## Local budget result
A local Miniflare D1 fixture with one country, 9 scopes, 25 rankings, 6 days hourly + 24 hours 15-minute detail (2,160 snapshots) matched the legacy result exactly. Direct scan: 251,659 reads; shared lookup: 1 read. The initially considered six-hour per-market schedule would use ~3.02M reads/day just for validation; prefer 12-hour per-market, ~1.51M/day on this synthetic density. Together with PR #10 estimated collector 1.50M/day, ~3.01M/day before other HTTP, maintenance, metadata rollover, and account-wide usage. Not a production forecast. No 15-minute rollout until measured safely.
