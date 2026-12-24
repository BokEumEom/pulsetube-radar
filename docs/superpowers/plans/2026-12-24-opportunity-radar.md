# Opportunity Radar Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task with failing tests before production code.

**Goal:** Four grounded creator workflows with a policy-gated, read-only live endpoint and synthetic preview.
**Architecture:** Pure analysis module; worker query for two complete 27-scope cohorts, bounded metadata enrichment, cache; standalone React board. Existing collection/retention untouched.
**Tech Stack:** TypeScript, SQLite/D1, Cloudflare fetch/cache, React/vinext, Node test.
**Spec:** docs/superpowers/specs/2026-12-24-opportunity-radar-design.md

## Global Constraints
No live activation, no D1 writes, no added cron, no ads on the new page. Complete 27 scopes, no stale or partial claims. Dedupe by video ID, not title. Subscriber count public only. 24 candidate cap.

## Review Focus
- Missing scope/partial row counts: withhold the entire board.
- Stale/gapped cohort: don't present as live or compare category shifts.
- Hidden subscribers and absent enrichment: no size inference.
- Same video across scopes: deduplicate, foreign absence not a prediction.
- Demo data: explicitly labeled, no external links or live fallback.

### Task 1: Analysis module
- [ ] Write tests for complete/partial/stale, dedupe, bounded channel IDs, observed lead, category/duration movements.
- [ ] Run node --test tests/opportunity-radar.test.mjs and confirm expected missing implementation.
- [ ] Implement lib/opportunity-radar.ts: buildOpportunityRadar(latest, previous, subscriberCounts, options).
- [ ] Run focused test.

### Task 2: Worker
- [ ] Add integration tests for default disabled, no writes, exact cohort count, bounded metadata, cache and invalid request.
- [ ] Implement worker/opportunity-store.ts, worker/index.ts route, exclude ads for opportunity page.
- [ ] Run full build and integration tests.

### Task 3: Page
- [ ] Add rendered HTML tests, create standalone route and CSS; demo fixture label with no source links, separate from live. Link home to board.
- [ ] Verify desktop/mobile and disabled/explicit demo states; update DEPLOYMENT.md.
- [ ] Full npm test, lint, type diagnostics baseline, review diff; branch preview, no main merge before approval/ops validation.
