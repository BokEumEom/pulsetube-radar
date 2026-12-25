-- NEW EMPTY DATABASE ONLY. Never run against the existing production database.
CREATE TABLE youtube_snapshots (
 id TEXT PRIMARY KEY NOT NULL, region TEXT NOT NULL, scope TEXT NOT NULL, category_id TEXT,
 captured_at INTEGER NOT NULL, captured_bucket INTEGER NOT NULL, item_count INTEGER NOT NULL
);
CREATE UNIQUE INDEX youtube_snapshots_region_scope_bucket_uq ON youtube_snapshots(region,scope,captured_bucket);
CREATE INDEX youtube_snapshots_region_captured_idx ON youtube_snapshots(region,captured_at);
CREATE INDEX youtube_snapshots_scope_captured_idx ON youtube_snapshots(scope,captured_at);
CREATE TABLE youtube_collector_runs (
 id TEXT PRIMARY KEY NOT NULL, trigger TEXT NOT NULL, status TEXT NOT NULL, started_at INTEGER NOT NULL,
 completed_at INTEGER, scopes_total INTEGER NOT NULL, scopes_succeeded INTEGER DEFAULT 0 NOT NULL,
 videos_collected INTEGER DEFAULT 0 NOT NULL, quota_units INTEGER DEFAULT 0 NOT NULL, error_summary TEXT
);
CREATE INDEX youtube_collector_runs_started_idx ON youtube_collector_runs(started_at);
CREATE INDEX youtube_collector_runs_status_started_idx ON youtube_collector_runs(status,started_at);
CREATE TABLE youtube_video_metadata (id TEXT PRIMARY KEY NOT NULL, metadata_json TEXT NOT NULL CHECK(json_valid(metadata_json)), seen_day INTEGER NOT NULL);
CREATE INDEX youtube_video_metadata_seen_day_idx ON youtube_video_metadata(seen_day);
CREATE TABLE youtube_snapshot_payloads (
 snapshot_id TEXT PRIMARY KEY NOT NULL REFERENCES youtube_snapshots(id) ON DELETE CASCADE,
 rows_json TEXT NOT NULL CHECK(json_valid(rows_json))
);
-- The read interface mirrors legacy ranking columns. The planner/rows-read
-- budget must be tested on the migrated database before enabling production.
CREATE VIEW youtube_rankings AS SELECT
 p.snapshot_id,
 json_extract(m.metadata_json,'$[0]') AS video_id,
 json_extract(j.value,'$[1]') AS rank,
 json_extract(j.value,'$[2]') AS previous_rank,
 json_extract(j.value,'$[3]') AS delta,
 json_extract(j.value,'$[4]') AS is_new,
 json_extract(j.value,'$[5]') AS views,
 json_extract(j.value,'$[6]') AS likes,
 json_extract(j.value,'$[7]') AS views_per_hour,
 json_extract(j.value,'$[8]') AS previous_views_per_hour,
 json_extract(j.value,'$[9]') AS view_acceleration,
 json_extract(j.value,'$[10]') AS sample_count,
 json_extract(j.value,'$[11]') AS velocity_percentile,
 json_extract(j.value,'$[12]') AS acceleration_percentile,
 json_extract(j.value,'$[13]') AS momentum_score,
 json_extract(j.value,'$[14]') AS breakout_status,
 json_extract(j.value,'$[15]') AS duration_seconds,
 json_extract(j.value,'$[16]') AS video_format,
 json_extract(j.value,'$[17]') AS format_population_size,
 json_extract(m.metadata_json,'$[1]') AS title,
 json_extract(m.metadata_json,'$[2]') AS channel,
 json_extract(m.metadata_json,'$[3]') AS category_id,
 json_extract(m.metadata_json,'$[4]') AS category_name,
 json_extract(m.metadata_json,'$[5]') AS thumbnail,
 json_extract(m.metadata_json,'$[6]') AS description,
 json_extract(m.metadata_json,'$[7]') AS tags_json,
 json_extract(m.metadata_json,'$[8]') AS published_at
FROM youtube_snapshot_payloads p JOIN json_each(p.rows_json) j
JOIN youtube_video_metadata m ON m.id=json_extract(j.value,'$[0]');
-- Apply to the recovered packed database only. Legacy DB remains unchanged.
CREATE TABLE IF NOT EXISTS youtube_packed_channel_baselines (
 region TEXT NOT NULL,
 captured_bucket INTEGER NOT NULL,
 captured_at INTEGER NOT NULL,
 state_json TEXT NOT NULL CHECK(json_valid(state_json)),
 channels_json TEXT NOT NULL CHECK(json_valid(channels_json)),
 PRIMARY KEY(region,captured_bucket)
) WITHOUT ROWID;
-- Apply to the verified packed recovery DB only.
CREATE INDEX IF NOT EXISTS youtube_video_metadata_video_id_idx
ON youtube_video_metadata(json_extract(metadata_json,'$[0]'));
-- Materialized public signal response, only on packed D1.
CREATE TABLE IF NOT EXISTS youtube_packed_signal_feeds (
 region TEXT NOT NULL, captured_bucket INTEGER NOT NULL, captured_at INTEGER NOT NULL,
 scope_count INTEGER NOT NULL, analysis_count INTEGER NOT NULL, chunk_count INTEGER NOT NULL,
 PRIMARY KEY(region,captured_bucket)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS youtube_packed_signal_feed_chunks (
 region TEXT NOT NULL, captured_bucket INTEGER NOT NULL, seq INTEGER NOT NULL,
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
 PRIMARY KEY(region,captured_bucket,seq),
 FOREIGN KEY(region,captured_bucket) REFERENCES youtube_packed_signal_feeds(region,captured_bucket) ON DELETE CASCADE
) WITHOUT ROWID;

-- Additive migration; packed database only. Deploy with rollout flag off.
CREATE TABLE IF NOT EXISTS youtube_packed_validation_rollups (
 region TEXT PRIMARY KEY NOT NULL CHECK(region IN ('KR','US','JP')),
 attempted_slot INTEGER NOT NULL,
 as_of INTEGER,
 result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),
 CHECK((as_of IS NULL) = (result_json IS NULL))
) WITHOUT ROWID;
