// Exact packed snapshot bucket is floor(captured_at / 900), verified during migration.
// Keep legacy selection unchanged; the packed closed range is a redundant indexed predicate.
export const EXACT_FEED_META_SQL=`SELECT captured_bucket,MAX(captured_at) captured_at,COUNT(DISTINCT scope) scope_count
         FROM youtube_snapshots WHERE region=? AND captured_bucket=? GROUP BY captured_bucket`;
export const PACKED_FEED_META_SQL=`SELECT captured_bucket,MAX(captured_at) captured_at,COUNT(DISTINCT scope) scope_count
         FROM youtube_snapshots INDEXED BY youtube_snapshots_region_captured_idx WHERE region=? AND captured_bucket=? AND captured_at>=? AND captured_at<? GROUP BY captured_bucket`;
export const EXACT_FEED_RANK_SQL=`WITH deduped AS (
         SELECT r.video_id, r.rank, r.previous_rank, r.delta, r.is_new,
                r.views, r.likes, r.views_per_hour, r.view_acceleration,
                r.sample_count, r.velocity_percentile,
                r.acceleration_percentile, r.momentum_score,
                r.breakout_status, r.duration_seconds, r.video_format,
                r.format_population_size, r.title, r.channel, r.category_id,
                r.category_name, r.thumbnail, r.description, r.tags_json,
                r.published_at,
                ROW_NUMBER() OVER (
                  PARTITION BY r.video_id
                  ORDER BY CASE WHEN s.scope = 'all' THEN 0 ELSE 1 END,
                           r.momentum_score DESC,
                           r.rank ASC
                ) AS video_priority
         FROM youtube_snapshots s
         JOIN youtube_rankings r ON r.snapshot_id = s.id
         WHERE s.region = ? AND s.captured_bucket = ?
       )
       SELECT video_id, rank, previous_rank, delta, is_new, views, likes,
              views_per_hour, view_acceleration, sample_count,
              velocity_percentile, acceleration_percentile, momentum_score,
              breakout_status, duration_seconds, video_format,
              format_population_size, title, channel, category_id,
              category_name, thumbnail, description, tags_json, published_at
       FROM deduped
       WHERE video_priority = 1`;
export const PACKED_FEED_RANK_SQL=`WITH deduped AS (
         SELECT r.video_id, r.rank, r.previous_rank, r.delta, r.is_new,
                r.views, r.likes, r.views_per_hour, r.view_acceleration,
                r.sample_count, r.velocity_percentile,
                r.acceleration_percentile, r.momentum_score,
                r.breakout_status, r.duration_seconds, r.video_format,
                r.format_population_size, r.title, r.channel, r.category_id,
                r.category_name, r.thumbnail, r.description, r.tags_json,
                r.published_at,
                ROW_NUMBER() OVER (
                  PARTITION BY r.video_id
                  ORDER BY CASE WHEN s.scope = 'all' THEN 0 ELSE 1 END,
                           r.momentum_score DESC,
                           r.rank ASC
                ) AS video_priority
         FROM youtube_snapshots s INDEXED BY youtube_snapshots_region_captured_idx
         JOIN youtube_rankings r ON r.snapshot_id = s.id
         WHERE s.region = ? AND s.captured_bucket = ? AND s.captured_at>=? AND s.captured_at<?
       )
       SELECT video_id, rank, previous_rank, delta, is_new, views, likes,
              views_per_hour, view_acceleration, sample_count,
              velocity_percentile, acceleration_percentile, momentum_score,
              breakout_status, duration_seconds, video_format,
              format_population_size, title, channel, category_id,
              category_name, thumbnail, description, tags_json, published_at
       FROM deduped
       WHERE video_priority = 1`;
export function packedFeedBounds(bucket:number):[number,number] {
 const start=bucket*15*60;
 return [start,start+15*60];
}
