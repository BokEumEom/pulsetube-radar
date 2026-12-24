// UTC scheduling is intentionally aligned to whole hours so every region and
// scope in a run shares a single existing 15-minute history bucket.
export const COLLECTION_INTERVAL_SECONDS = 2 * 60 * 60;
export const COLLECTION_CRON = "0 */2 * * *";
export const SIGNAL_MAX_AGE_SECONDS = COLLECTION_INTERVAL_SECONDS + 15 * 60;
export const MAX_RUN_DURATION_SECONDS = 30 * 60;
// One cycle's maximum number of scope snapshots. Existing cascades remove
// rankings, so bound each cleanup independently of the backlog size.
export const MAX_PRUNE_SNAPSHOTS = 27;
export const MAX_PRUNE_RUNS = 12;

export function isCollectionSlot(scheduledTimeMs: number): boolean {
  if (!Number.isFinite(scheduledTimeMs)) return false;
  return Math.floor(scheduledTimeMs / 60_000) % (COLLECTION_INTERVAL_SECONDS / 60) === 0;
}

export function normalizeCollectorRunStatus(status: string, startedAtSeconds: number, nowSeconds = Math.floor(Date.now() / 1000)) {
  return status === "running" && nowSeconds - startedAtSeconds >= MAX_RUN_DURATION_SECONDS
    ? "failed"
    : status;
}
