-- Apply to the verified packed recovery DB only.
CREATE INDEX IF NOT EXISTS youtube_video_metadata_video_id_idx
ON youtube_video_metadata(json_extract(metadata_json,'$[0]'));
