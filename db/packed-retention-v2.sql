-- Additive migration for the verified packed DB only; never apply to legacy.
-- Apply while collection is paused/idle; verify schema and plans before enabling
-- RADAR_PACKED_RETENTION_V2. Existing snapshots and payloads are not modified.
CREATE INDEX IF NOT EXISTS youtube_snapshots_captured_id_idx
 ON youtube_snapshots(captured_at,id);
CREATE INDEX IF NOT EXISTS youtube_collector_runs_success_completed_idx
 ON youtube_collector_runs(completed_at DESC)
 WHERE status='success' AND completed_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS youtube_packed_retention_cursor (
 id INTEGER PRIMARY KEY CHECK(id=1),
 next_hour INTEGER NOT NULL CHECK(next_hour % 3600=0)
);
INSERT OR IGNORE INTO youtube_packed_retention_cursor(id,next_hour)
 SELECT 1,COALESCE(CAST(MIN(captured_at)/3600 AS INTEGER)*3600,CAST(strftime('%s','now')/3600 AS INTEGER)*3600-86400) FROM youtube_snapshots;
-- Late or retried historical capture can create a duplicate behind the cursor.
-- Rewind atomically with that snapshot write, rather than letting it be skipped.
CREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_insert
 AFTER INSERT ON youtube_snapshots
 BEGIN
 UPDATE youtube_packed_retention_cursor
 SET next_hour=CAST(NEW.captured_at/3600 AS INTEGER)*3600
 WHERE id=1 AND next_hour>CAST(NEW.captured_at/3600 AS INTEGER)*3600;
 END;
CREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_update
 AFTER UPDATE OF captured_at ON youtube_snapshots
 BEGIN
 UPDATE youtube_packed_retention_cursor
 SET next_hour=CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600
 WHERE id=1 AND next_hour>CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600;
 END;
