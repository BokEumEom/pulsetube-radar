import { REGIONS, SCOPES, selectEnrichmentIds, type OpportunityCohort, type OpportunityObservation, type Region, type SubscriberCounts } from "../lib/opportunity-radar";
import { COLLECTION_INTERVAL_SECONDS } from "./free-tier-policy";

const scopeArgs=[...REGIONS,...SCOPES];
const filter=`region IN (${REGIONS.map(()=>"?").join(",")}) AND scope IN (${SCOPES.map(()=>"?").join(",")})`;
type ReadOnlyD1 = {prepare(sql:string):{bind(...values:(string|number)[]):{all<T>():Promise<{results:T[]}>}}};
type Snapshot = { id:string; region:Region; scope:string; captured_bucket:number; captured_at:number; item_count:number };
type Ranking = { snapshot_id:string; video_id:string; title:string; channel:string; rank:number; views:number; views_per_hour:number; view_acceleration:number; sample_count:number; momentum_score:number; breakout_status:string; category_name:string; duration_seconds:number; published_at:number|null };
/** Two exact complete cohorts only. No writes or 30-day history scans. */
export async function readOpportunityCohorts(db:ReadOnlyD1,now:number) {
  const from=now-Math.max(12*3600,COLLECTION_INTERVAL_SECONDS*3);
  const buckets=await db.prepare(`SELECT captured_bucket, MAX(captured_at) AS captured_at
    FROM youtube_snapshots WHERE ${filter} AND captured_at >= ? AND captured_at <= ?
    GROUP BY captured_bucket
    HAVING COUNT(*)=27 AND COUNT(DISTINCT region || ':' || scope)=27
      AND MIN(item_count)>=1 AND MAX(item_count)<=25 AND MAX(captured_at)-MIN(captured_at)<=60
    ORDER BY captured_bucket DESC LIMIT 2`).bind(...scopeArgs,from,now+60).all<{captured_bucket:number;captured_at:number}>();
  if(!buckets.results.length)return {latest:null,previous:null};
  const ids=buckets.results.map(r=>r.captured_bucket);
  const snapshots=await db.prepare(`SELECT id,region,scope,captured_bucket,captured_at,item_count
    FROM youtube_snapshots WHERE ${filter} AND captured_bucket IN (${ids.map(()=>"?").join(",")})`)
    .bind(...scopeArgs,...ids).all<Snapshot>();
  if(!snapshots.results.length)return {latest:null,previous:null};
  const snapIds=snapshots.results.map(r=>r.id);
  // 54 IDs <= D1's 100 bound parameters. Use the legacy ranking table or
  // packed compatibility view via the same exact snapshot identifiers.
  const rankings=await db.prepare(`SELECT snapshot_id,video_id,title,channel,rank,views,views_per_hour,
    view_acceleration,sample_count,momentum_score,breakout_status,category_name,duration_seconds,published_at
    FROM youtube_rankings WHERE snapshot_id IN (${snapIds.map(()=>"?").join(",")})`)
    .bind(...snapIds).all<Ranking>();
  const bySnap=new Map(snapshots.results.map(s=>[s.id,s]));
  const cohorts=buckets.results.map(b=>{
    const scopes=snapshots.results.filter(s=>s.captured_bucket===b.captured_bucket);
    const rows=rankings.results.flatMap((r):OpportunityObservation[]=>{
      const s=bySnap.get(r.snapshot_id);
      if(s?.captured_bucket!==b.captured_bucket)return [];
      return [{id:r.video_id,region:s.region,scope:s.scope,title:r.title,channel:r.channel,rank:r.rank,views:r.views,
        velocity:r.views_per_hour,acceleration:r.view_acceleration,sampleCount:r.sample_count,momentum:r.momentum_score,breakout:r.breakout_status,
        category:r.category_name,durationSeconds:r.duration_seconds,publishedAt:r.published_at}];
    });
    return {bucket:b.captured_bucket,capturedAt:b.captured_at,scopes:scopes.map(s=>({region:s.region,scope:s.scope,itemCount:s.item_count})),rows} satisfies OpportunityCohort;
  });
  return {latest:cohorts[0],previous:cohorts[1]??null};
}
type VideoMeta={id?:string;snippet?:{channelId?:string}};
type ChannelMeta={id?:string;statistics?:{subscriberCount?:string;hiddenSubscriberCount?:boolean}};
const validVideoId=(id:string)=>/^[A-Za-z0-9_-]{6,32}$/.test(id);
const validChannelId=(id:string)=>/^UC[A-Za-z0-9_-]{10,40}$/.test(id);
async function items<T>(endpoint:"videos"|"channels",part:string,ids:string[],key:string):Promise<T[]>{
  if(!ids.length)return [];
  const url=new URL(`https://www.googleapis.com/youtube/v3/${endpoint}`);
  url.search=new URLSearchParams({part,id:ids.join(","),key}).toString();
  try{
    const r=await fetch(url,{headers:{Accept:"application/json"}});
    if(!r.ok){console.warn("Opportunity metadata request failed",endpoint,r.status);return [];}
    const data=await r.json() as {items?:T[]};return Array.isArray(data.items)?data.items:[];
  }catch{console.warn("Opportunity metadata request unavailable",endpoint);return [];}
}
/** Bounded, exact ID matching; no cache writes to D1. Unknown remains unknown. */
export async function readOpportunitySubscribers(cohort:OpportunityCohort,key:string|undefined):Promise<SubscriberCounts>{
  if(!key)return {};
  const ids=selectEnrichmentIds(cohort).filter(validVideoId);
  if(!ids.length)return {};
  const videos=await items<VideoMeta>("videos","snippet",ids,key);
  const videoChannels=new Map<string,string>();
  const allowed=new Set(ids);
  for(const v of videos){
    const channel=v.snippet?.channelId;
    if(v.id&&allowed.has(v.id)&&channel&&validChannelId(channel))videoChannels.set(v.id,channel);
  }
  const channels=await items<ChannelMeta>("channels","statistics",[...new Set(videoChannels.values())],key);
  const counts=new Map<string,number>();
  for(const c of channels){
    const s=c.statistics;
    if(!c.id||!s||s.hiddenSubscriberCount!==false||!/^\d+$/.test(s.subscriberCount??""))continue;
    const n=Number(s.subscriberCount);
    if(Number.isSafeInteger(n)&&n>=0)counts.set(c.id,n);
  }
  const result:SubscriberCounts={};
  for(const [id,channel] of videoChannels)result[id]=counts.get(channel)??null;
  return result;
}
