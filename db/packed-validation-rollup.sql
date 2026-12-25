-- Additive migration; packed database only. Deploy with rollout flag off.
CREATE TABLE IF NOT EXISTS youtube_packed_validation_rollups (
 region TEXT PRIMARY KEY NOT NULL CHECK(region IN ('KR','US','JP')),
 attempted_slot INTEGER NOT NULL,
 as_of INTEGER,
 result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),
 CHECK((as_of IS NULL) = (result_json IS NULL))
) WITHOUT ROWID;
