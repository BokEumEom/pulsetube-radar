// Additive packed-v2 retention path; enabled only after its migration is verified.
// A persisted hour cursor makes steady-state cleanup independent of 30-day size.
const HOUR=3600, DAY=24*HOUR;
const SWEEP_HOURS=24;
const MAX_EXPIRED=27, MAX_RUNS=12, MAX_DUPLICATES=108;
export const EXPIRY_SQL="SELECT id FROM youtube_snapshots INDEXED BY youtube_snapshots_captured_id_idx WHERE captured_at < ? ORDER BY captured_at,id LIMIT ?";
export const PACKED_LAST_SUCCESS_SQL=`SELECT completed_at FROM youtube_collector_runs INDEXED BY youtube_collector_runs_success_completed_idx
 WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1`;
export const DUPLICATE_CANDIDATES_SQL=`SELECT older.id FROM youtube_snapshots older INDEXED BY youtube_snapshots_captured_id_idx
 WHERE older.captured_at>=? AND older.captured_at<? AND EXISTS (
  SELECT 1 FROM youtube_snapshots newer
  WHERE newer.region=older.region AND newer.scope=older.scope
    AND newer.captured_at>older.captured_at
    AND newer.captured_at<(CAST(older.captured_at/3600 AS INTEGER)+1)*3600
 ) ORDER BY older.captured_at,older.id LIMIT ?`;
const hourFloor=(n:number)=>Math.floor(n/HOUR)*HOUR;
export async function prunePackedV2(db:D1Database,now:number,retentionDays=30) {
 const cutoff=now-retentionDays*DAY;
 // Only fully closed UTC hours whose newest possible timestamp is over 24h old.
 const detailEnd=hourFloor(now-DAY);
 const row=await db.prepare("SELECT next_hour FROM youtube_packed_retention_cursor WHERE id=1").first<{next_hour:number}>();
 if(!row)throw new Error("Packed retention migration required");
 const from=Math.min(detailEnd,Math.max(row.next_hour,hourFloor(cutoff)));
 const until=Math.min(detailEnd,from+SWEEP_HOURS*HOUR);
 const statements=[
  db.prepare(`DELETE FROM youtube_snapshots WHERE id IN (${EXPIRY_SQL})`).bind(cutoff,MAX_EXPIRED),
  db.prepare("DELETE FROM youtube_collector_runs WHERE id IN (SELECT id FROM youtube_collector_runs WHERE started_at < ? ORDER BY started_at ASC LIMIT ?)").bind(cutoff,MAX_RUNS),
  db.prepare(`DELETE FROM youtube_video_metadata WHERE id IN (
   SELECT id FROM youtube_video_metadata WHERE seen_day <
    (SELECT CAST(MIN(captured_at)/86400 AS INTEGER)-1 FROM youtube_snapshots)
   ORDER BY seen_day LIMIT 100)`)
 ];
 if(from<until){
  // A single D1 transaction makes deletion and cursor advancement atomic. A
  // concurrent rewind between reading the cursor and starting the batch
  // invalidates this pass. Re-run safely on the next scheduled collection.
  statements.push(db.prepare(`DELETE FROM youtube_snapshots WHERE id IN (${DUPLICATE_CANDIDATES_SQL})
   AND EXISTS(SELECT 1 FROM youtube_packed_retention_cursor WHERE id=1 AND next_hour=?)`)
    .bind(from,until,MAX_DUPLICATES,row.next_hour));
  statements.push(db.prepare(`UPDATE youtube_packed_retention_cursor SET next_hour=?
   WHERE id=1 AND next_hour=? AND NOT EXISTS (${DUPLICATE_CANDIDATES_SQL})`)
    .bind(until,row.next_hour,from,until,1));
 }
 await db.batch(statements);
}
