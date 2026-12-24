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
