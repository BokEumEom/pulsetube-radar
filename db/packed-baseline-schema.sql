-- Apply to the recovered packed database only. Legacy DB remains unchanged.
CREATE TABLE IF NOT EXISTS youtube_packed_channel_baselines (
 region TEXT NOT NULL,
 captured_bucket INTEGER NOT NULL,
 captured_at INTEGER NOT NULL,
 state_json TEXT NOT NULL CHECK(json_valid(state_json)),
 channels_json TEXT NOT NULL CHECK(json_valid(channels_json)),
 PRIMARY KEY(region,captured_bucket)
) WITHOUT ROWID;
