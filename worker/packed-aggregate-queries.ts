// Materialize the bounded packed observations once rather than repeatedly
// expanding the same JSON payload for every candidate and correlated join.
export const PACKED_CHURN_SQL=`WITH hour_candidates AS (
 SELECT id,captured_at,ROW_NUMBER() OVER(PARTITION BY CAST(captured_at/3600 AS INTEGER) ORDER BY captured_at DESC) hour_priority
 FROM youtube_snapshots WHERE region=? AND scope='all' AND captured_at>=?
 ), hourly AS (SELECT id,captured_at FROM hour_candidates WHERE hour_priority=1)
 SELECT h.captured_at,json_group_array(json_extract(m.metadata_json,'$[0]'))
 FILTER (WHERE m.id IS NOT NULL) AS video_ids
 FROM hourly h JOIN youtube_snapshot_payloads p ON p.snapshot_id=h.id
 LEFT JOIN json_each(p.rows_json) j ON 1
 LEFT JOIN youtube_video_metadata m ON m.id=json_extract(j.value,'$[0]')
 GROUP BY h.id,h.captured_at ORDER BY h.captured_at ASC`;

export function calculatePackedChurn(rows:{captured_at:number;video_ids:string}[]) {
 const result:{captured_at:number;entered:number;exited:number}[]=[];
 let prev:Set<string>|null=null;
 for(const row of rows) {
  const current=new Set<string>(JSON.parse(row.video_ids));
  if(prev) {
   let entered=0,exited=0;
   for(const id of current)if(!prev.has(id))entered++;
   for(const id of prev)if(!current.has(id))exited++;
   result.push({captured_at:row.captured_at,entered,exited});
  }
  prev=current;
 }
 return result;
}

export const PACKED_VALIDATION_SQL=`WITH observations AS MATERIALIZED (
 SELECT s.scope,r.video_id,s.captured_at,r.rank,r.momentum_score,r.breakout_status
 FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
 WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
 ),signal_candidates AS (
 SELECT scope,video_id,captured_at AS signal_at,rank AS signal_rank,momentum_score,
 ROW_NUMBER() OVER(PARTITION BY scope,video_id ORDER BY captured_at ASC) signal_priority
 FROM observations WHERE captured_at<=? AND breakout_status IN ('EARLY','BREAKOUT')
 ),signals AS (
 SELECT scope,video_id,signal_at,signal_rank,momentum_score FROM signal_candidates WHERE signal_priority=1
 ),outcomes AS (
 SELECT signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score,
 MIN(later.rank) best_rank,
 MIN(CASE WHEN later.rank<=10 THEN later.captured_at END) top10_at
 FROM signals signal LEFT JOIN observations later
 ON later.scope=signal.scope AND later.video_id=signal.video_id
 AND later.captured_at>signal.signal_at AND later.captured_at<=signal.signal_at+?
 GROUP BY signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score
 )
 SELECT COUNT(*) observed_signals,
 SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) top10_hits,
 SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank-best_rank>=3 THEN 1 ELSE 0 END) rising_hits,
 AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at-signal_at)/3600.0 END) average_lead_hours
 FROM outcomes`;
