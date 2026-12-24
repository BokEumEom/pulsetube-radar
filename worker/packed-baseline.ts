// Packed D1 read model: one latest real observation per video over 30 days.
// Request handlers never rescan 30 days of expanded rankings. The migration
// seeds a verified cohort once, then the collector incrementally advances it.
export type Observation = [videoId: string, channel: string, velocity: number, capturedAt: number];
export type ChannelBaseline = { channel: string; baseline_velocity: number; baseline_videos: number };
const DAY=86400, BUCKET=900;
const MAX_INCREMENTAL_SNAPSHOTS=216;
const KEEP_COHORTS=8;
type StateRow = { captured_at: number; state_json: string };
export function advanceBaseline(previous: Observation[], recent: Observation[], capturedAt: number) {
 const cutoff=capturedAt-30*DAY;
 const latest=new Map<string,Observation>();
 for(const row of [...previous,...recent]) {
  if(row[3]<cutoff || row[3]>capturedAt) continue;
  const old=latest.get(row[0]);
  if(!old || old[3]<=row[3]) latest.set(row[0],row);
 }
 const sums=new Map<string,{sum:number,count:number}>();
 for(const [,channel,velocity] of latest.values()) {
  const item=sums.get(channel)??{sum:0,count:0};
  item.sum+=velocity; item.count++;
  sums.set(channel,item);
 }
 const channels=[...sums].map(([channel,x])=>({channel,baseline_velocity:x.sum/x.count,baseline_videos:x.count}))
  .sort((a,b)=>a.channel.localeCompare(b.channel));
 return {state:[...latest.values()],channels};
}
function decodeState(json: string): Observation[] {
 const v=JSON.parse(json);
 if(!Array.isArray(v) || v.some((x)=>!Array.isArray(x) || x.length!==4 ||
  typeof x[0]!=='string' || typeof x[1]!=='string' || !Number.isFinite(x[2]) ||
  !Number.isFinite(x[3]))) throw new Error('Invalid packed baseline state');
 return v;
}
export async function readPackedBaseline(db:D1Database,region:string,bucket:number,capturedAt:number):Promise<ChannelBaseline[]> {
 const row=await db.prepare(`SELECT channels_json FROM youtube_packed_channel_baselines
  WHERE region=? AND captured_bucket=? AND captured_at=?`)
  .bind(region,bucket,capturedAt).first<{channels_json:string}>();
 if(!row) throw new Error('Packed baseline for selected cohort not available');
 const channels=JSON.parse(row.channels_json);
 if(!Array.isArray(channels)) throw new Error('Invalid packed baseline channels');
 return channels;
}
export async function rebuildPackedBaseline(db:D1Database,region:string,scheduledAt:number,options:{bootstrap?:boolean}={}) {
 const bucket=Math.floor(scheduledAt/BUCKET);
 const cohort=await db.prepare(`SELECT MAX(captured_at) AS captured_at FROM youtube_snapshots
   WHERE region=? AND captured_bucket=?`).bind(region,bucket).first<{captured_at:number|null}>();
 if(!cohort?.captured_at) return false;
 const at=cohort.captured_at;
 const previous=await db.prepare(`SELECT captured_at,state_json FROM youtube_packed_channel_baselines
 WHERE region=? AND captured_bucket<? ORDER BY captured_bucket DESC LIMIT 1`)
  .bind(region,bucket).first<StateRow>();
 const cutoff=at-30*DAY;
 // Re-read the previous boundary for late/corrected scope data. Tie-breaking
 // in the query is deterministic, matching the bootstrap SQL.
 const from=Math.max(cutoff,previous?.captured_at??cutoff);
 if(!options.bootstrap){
  const size=await db.prepare(`SELECT COUNT(*) AS n FROM youtube_snapshots WHERE region=? AND captured_at>=? AND captured_at<=?`)
   .bind(region,from,at).first<{n:number}>();
  if((size?.n??0)>MAX_INCREMENTAL_SNAPSHOTS) throw new Error('Packed baseline seed required before a large history scan');
  // A small empty/new database may initialize itself; substantial existing
  // history always needs the reviewed D1 migration/seed first.
  if(!previous && (size?.n??0)>72) throw new Error('Packed baseline seed required for existing history');
 }
 const rows=await db.prepare(`WITH latest AS (
    SELECT r.video_id,r.channel,r.views_per_hour,s.captured_at,
      ROW_NUMBER() OVER (PARTITION BY r.video_id ORDER BY s.captured_at DESC,
       CASE WHEN s.scope='all' THEN 0 ELSE 1 END,r.momentum_score DESC,r.rank ASC,s.scope ASC) n
    FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
    WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
  ) SELECT video_id,channel,views_per_hour,captured_at FROM latest WHERE n=1`)
  .bind(region,from,at).all<{video_id:string;channel:string;views_per_hour:number;captured_at:number}>();
 const prior=previous ? decodeState(previous.state_json) : [];
 const values=rows.results.map((r):Observation=>[r.video_id,r.channel,r.views_per_hour,r.captured_at]);
 const {state,channels}=advanceBaseline(prior,values,at);
 const stateJson=JSON.stringify(state),channelsJson=JSON.stringify(channels);
 if(new TextEncoder().encode(stateJson+channelsJson).byteLength>1_800_000) throw new Error('Packed baseline exceeds D1 row budget');
 await db.prepare(`INSERT INTO youtube_packed_channel_baselines(region,captured_bucket,captured_at,state_json,channels_json)
 VALUES(?,?,?,?,?) ON CONFLICT(region,captured_bucket) DO UPDATE SET captured_at=excluded.captured_at,
 state_json=excluded.state_json,channels_json=excluded.channels_json`)
  .bind(region,bucket,at,stateJson,channelsJson).run();
 await db.prepare(`DELETE FROM youtube_packed_channel_baselines WHERE region=? AND captured_bucket NOT IN
  (SELECT captured_bucket FROM youtube_packed_channel_baselines WHERE region=? ORDER BY captured_bucket DESC LIMIT ?)`)
 .bind(region,region,KEEP_COHORTS).run();
 return true;
}
