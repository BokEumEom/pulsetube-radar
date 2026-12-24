// Resolve the stable video ID to all content-addressed metadata versions
// first. Only matching packed payloads are expanded; random video IDs do
// not cause any 30-day scan and metadata changes retain their history.
export const PACKED_VIDEO_ID_SQL="SELECT id FROM youtube_video_metadata WHERE json_extract(metadata_json,'$[0]')=?";
export const PACKED_HISTORY_SQL=`WITH candidates AS MATERIALIZED (
 SELECT s.captured_at,s.scope,p.rows_json FROM youtube_snapshots s
 JOIN youtube_snapshot_payloads p ON p.snapshot_id=s.id
 WHERE s.region=? AND s.captured_at>=?
 AND EXISTS(SELECT 1 FROM json_each(?) ids WHERE instr(p.rows_json,'"'||ids.value||'"')>0)
 ), ranked_points AS (
 SELECT c.captured_at, json_extract(j.value,'$[1]') rank,
 json_extract(j.value,'$[5]') views,json_extract(j.value,'$[6]') likes,
 json_extract(j.value,'$[7]') views_per_hour,json_extract(j.value,'$[9]') view_acceleration,
 ROW_NUMBER() OVER(PARTITION BY c.captured_at ORDER BY CASE WHEN c.scope='all' THEN 0 ELSE 1 END,c.scope ASC) scope_priority
 FROM candidates c JOIN json_each(c.rows_json) j
 JOIN json_each(?) ids ON ids.value=json_extract(j.value,'$[0]')
 ) SELECT captured_at,rank,views,likes,views_per_hour,view_acceleration
 FROM ranked_points WHERE scope_priority=1 ORDER BY captured_at ASC`;
export type HistoryRow={captured_at:number;rank:number;views:number;likes:number;views_per_hour:number;view_acceleration:number};
export async function readPackedHistoryRows(db:D1Database,region:string,videoId:string,from:number):Promise<HistoryRow[]> {
 const matching=await db.prepare(PACKED_VIDEO_ID_SQL).bind(videoId).all<{id:string}>();
 if(!matching.results.length)return [];
 const ids=JSON.stringify(matching.results.map(x=>x.id));
 const query=await db.prepare(PACKED_HISTORY_SQL).bind(region,from,ids,ids).all<HistoryRow>();
 return query.results;
}
