# Opportunity Radar

Goal: make the four creator decisions actionable: ideas now, emerging small creators, overseas-before-Korea observations, and category/duration movement. Keep the 27-scope Radar and existing D1 migration plan intact.

Approaches: (1) generic creator utility, rejected because it is easy to replicate; (2) infer from the current home feed, rejected because missing regions, name collisions, and lifetime views would be misleading; (3) a separate read-only opportunity board using synchronized complete snapshots, selected. This is a branch preview only until YouTube analytics approval, actual database recovery and measured read/API budgets are verified.

Design:
- Require all nine scopes in each KR/JP/US region in the same captured bucket, scope rows intact and fresh; previous cohort must be adjacent. No partial/fallback cohort presented as trend. Two cohorts only; no data mutations or new scheduled tasks. Reuse 2-hour emergency interval; 15-minute restoration remains separate.
- Ideas: measured at least three samples, positive velocity/acceleration and EARLY/BREAKOUT. Show actual video examples and observation evidence, no promise of viral outcomes.
- Smaller creators: batch look up the official video-to-channel ID and public channel subscriber count for up to 24 qualifying examples; <= 50,000 subscribers. Exclude unavailable/hidden counts; never infer from channel name. Clearly mark publicly reported rounded counts and bounded coverage.
- Overseas: same video ID only. A foreign signal currently absent in the complete KR sample means "한국 표본 미관측", not unpopularity. A foreign sample in the prior cohort, absent in KR then present in KR now, establishes observed gap only, not emergence time or future outcome. No cross-language topic matching or invented lead.
- Category/duration count changes compare deduped videos within identical cohort coverage, not viewer share or actual Shorts detection. Duration <= 180 s is explicitly a candidate, unknown durations separate.
- Explicit preview uses fictional fixtures with a non-removable demo label and no external video links. Live API disabled by default; requires RADAR_OPPORTUNITY_ANALYTICS_APPROVED=1, independently verified policy permission and cost measurements. No ads on the new page. No production activation, DB writes, new cron or paid changes.
