import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { EXACT_FEED_META_SQL, EXACT_FEED_RANK_SQL, PACKED_FEED_META_SQL, PACKED_FEED_RANK_SQL, packedFeedBounds } from "../worker/packed-feed-sql.ts";

const now=1800000000;
function fixture() {
 const db=new DatabaseSync(":memory:");
 db.exec("PRAGMA foreign_keys=ON");
 db.exec(readFileSync(new URL("../db/compact-schema.sql",import.meta.url),"utf8"));
 const save=db.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)");
 const payload=db.prepare("INSERT INTO youtube_snapshot_payloads VALUES(?,?)");
 const put=db.prepare("INSERT INTO youtube_video_metadata VALUES(?,?,?)");
 for(let i=0;i<3;i++) put.run("hash"+i, JSON.stringify(["video"+i,"title"+i,"channel"+i,"10","Music","https://example.invalid/image","description","[]",now-86400]),1);
 const rows=(scope)=>[0,1,2].map(i=>["hash"+i,i+1,null,null,0,100,1,20,0,0,2,50,50,scope==="all"?80:70,"STEADY",120,"SHORT",3]);
 for (const region of ["KR","JP","US"])for(let b=0;b<160;b++)for(const scope of ["all","10","20"]){
  const at=now-b*900+22,id=region+":"+scope+":"+at;
  save.run(id,region,scope,null,at,Math.floor(at/900),3);
  payload.run(id,JSON.stringify(rows(scope)));
 }
 return db;
}
test("packed exact range uses a bounded region-time index and returns identical real-shaped rows",()=>{
 const db=fixture(),bucket=Math.floor(now/900),range=packedFeedBounds(bucket);
 assert.deepEqual(range,[bucket*900,(bucket+1)*900]);
 const oldMeta=db.prepare(EXACT_FEED_META_SQL).get("KR",bucket);
 const newMeta=db.prepare(PACKED_FEED_META_SQL).get("KR",bucket,...range);
 assert.deepEqual(newMeta,oldMeta);
 const oldRanks=db.prepare(EXACT_FEED_RANK_SQL).all("KR",bucket).sort((a,b)=>a.video_id.localeCompare(b.video_id));
 const newRanks=db.prepare(PACKED_FEED_RANK_SQL).all("KR",bucket,...range).sort((a,b)=>a.video_id.localeCompare(b.video_id));
 assert.deepEqual(newRanks,oldRanks);assert.equal(newRanks.length,3);
 for(const q of [PACKED_FEED_META_SQL,PACKED_FEED_RANK_SQL]){
  const plan=db.prepare("EXPLAIN QUERY PLAN "+q).all("KR",bucket,...range).map(x=>x.detail).join("\n");
  assert.match(plan,/SEARCH .+youtube_snapshots_region_captured_idx.+captured_at>\? AND captured_at<\?/);
 }
 db.close();
});
test("packed exact range includes both boundary endpoints correctly without mixing adjacent bucket",()=>{
 const db=fixture(),bucket=Math.floor(now/900);
 const insert=db.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)");
 insert.run("boundary","KR","boundary",null,now+899,bucket,0);
 insert.run("next","KR","boundary",null,now+900,bucket+1,0);
 const exact=db.prepare(PACKED_FEED_META_SQL).get("KR",bucket,...packedFeedBounds(bucket));
 assert.equal(exact.scope_count,4);assert.equal(exact.captured_at,now+899);
 db.close();
});
