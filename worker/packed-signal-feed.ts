import type { TrendSnapshotVideo } from "./youtube-store";
type SignalFeed={capturedAt:string;scopeCount:number;analysisCount:number;videos:TrendSnapshotVideo[]};
const KEEP_COHORTS=8, CHUNK_BYTES=580_000;
export function splitSignalVideos<T>(videos:T[],maxBytes=CHUNK_BYTES):string[] {
 const encoder=new TextEncoder();
 const chunks:string[]=[];
 let current:string[]=[],size=2;
 for(const video of videos) {
  const json=JSON.stringify(video);
  const bytes=encoder.encode(json).byteLength;
  if(bytes+2>maxBytes)throw new Error("Signal video exceeds D1 chunk budget");
  if(current.length&&size+bytes+1>maxBytes) {
   chunks.push("["+current.join(",")+"]");
   current=[];size=2;
  }
  size+=bytes+(current.length?1:0);current.push(json);
 }
 if(current.length||!chunks.length)chunks.push("["+current.join(",")+"]");
 return chunks;
}
export async function storePackedSignalFeed(db:D1Database,region:string,feed:SignalFeed) {
 const at=Math.floor(Date.parse(feed.capturedAt)/1000),bucket=Math.floor(at/900);
 const chunks=splitSignalVideos(feed.videos);
 if(!Number.isFinite(at)||feed.videos.length!==feed.analysisCount||chunks.length>10)throw new Error("Invalid signal feed");
 await db.batch([
  db.prepare(`DELETE FROM youtube_packed_signal_feed_chunks WHERE region=? AND captured_bucket=?`).bind(region,bucket),
  db.prepare(`INSERT INTO youtube_packed_signal_feeds(region,captured_bucket,captured_at,scope_count,analysis_count,chunk_count)
   VALUES(?,?,?,?,?,?) ON CONFLICT(region,captured_bucket) DO UPDATE SET captured_at=excluded.captured_at,
   scope_count=excluded.scope_count,analysis_count=excluded.analysis_count,chunk_count=excluded.chunk_count`)
   .bind(region,bucket,at,feed.scopeCount,feed.analysisCount,chunks.length),
  ...chunks.map((value,seq)=>db.prepare(`INSERT INTO youtube_packed_signal_feed_chunks(region,captured_bucket,seq,payload_json) VALUES(?,?,?,?)`)
   .bind(region,bucket,seq,value)),
  db.prepare(`DELETE FROM youtube_packed_signal_feeds WHERE region=? AND captured_bucket NOT IN
   (SELECT captured_bucket FROM youtube_packed_signal_feeds WHERE region=? ORDER BY captured_bucket DESC LIMIT ?)`)
   .bind(region,region,KEEP_COHORTS)
 ]);
}
export async function readPackedSignalFeed(db:D1Database,region:string,minimumCapturedAt:number):Promise<SignalFeed|null> {
 const row=await db.prepare(`SELECT captured_bucket,captured_at,scope_count,analysis_count,chunk_count
 FROM youtube_packed_signal_feeds WHERE region=? AND captured_at>=?
 ORDER BY CASE WHEN scope_count=9 THEN 0 ELSE 1 END,captured_bucket DESC LIMIT 1`)
 .bind(region,minimumCapturedAt).first<{captured_bucket:number;captured_at:number;scope_count:number;analysis_count:number;chunk_count:number}>();
 if(!row)return null;
 const chunks=await db.prepare(`SELECT seq,payload_json FROM youtube_packed_signal_feed_chunks WHERE region=? AND captured_bucket=? ORDER BY seq ASC`)
 .bind(region,row.captured_bucket).all<{seq:number;payload_json:string}>();
 if(chunks.results.length!==row.chunk_count||chunks.results.some((x,i)=>x.seq!==i))throw new Error("Packed signal feed incomplete");
 const videos=chunks.results.flatMap(x=>JSON.parse(x.payload_json) as TrendSnapshotVideo[]);
 if(videos.length!==row.analysis_count)throw new Error("Packed signal feed count mismatch");
 return {capturedAt:new Date(row.captured_at*1000).toISOString(),scopeCount:row.scope_count,analysisCount:row.analysis_count,videos};
}
