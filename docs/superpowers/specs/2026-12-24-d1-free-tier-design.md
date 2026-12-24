# PulseTube Radar Free-tier stabilization

Approved direction: keep free tier and the 30-day chart, restore collection, then reduce storage and write amplification. Never delete operational data without a verified independent export. No account upgrade. Keep 27 scopes in a common sampling cycle, and keep live API reads responsive without writing to D1. Maintain honest provenance and status.

Approaches: a schedule-only patch reduces rows but not current storage; DB sharding gives space but leaves the account-wide write cap; compact snapshots and metadata deduplication reduce writes and storage, with read-query/compatibility verification required. Start with a bounded 2-hour collector and no request-path writes. Prepare compact storage independently of production migration; no destructive schema operation on live data. Target <350 MB per DB and <70k account writes/day after measurement, not guarantees. Retain existing 30-day retention and legacy charts until verified recovery.
