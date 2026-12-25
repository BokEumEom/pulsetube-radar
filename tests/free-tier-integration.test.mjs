import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { COLLECTION_INTERVAL_SECONDS, COLLECTION_CRON, isCollectionSlot, normalizeCollectorRunStatus } from "../worker/free-tier-policy.ts";
const { default: worker } = await import(new URL("../dist/server/index.js", import.meta.url).href);

function setup(packed = false) {
  const sqlite = new DatabaseSync(":memory:");
  sqlite.exec("PRAGMA foreign_keys=ON");
  if (packed) sqlite.exec(readFileSync(new URL("../db/compact-schema.sql", import.meta.url), "utf8"));
  else for (const migration of ["0000_sweet_invaders.sql", "0001_rich_overlord.sql", "0002_hesitant_songbird.sql"]) {
    sqlite.exec(readFileSync(new URL(`../drizzle/${migration}`, import.meta.url), "utf8"));
  }
  let writeStatements = 0;
  const prepare = (sql) => {
    let params = [];
    const stmt = {
      bind(...values) { params = values; return stmt; },
      async first() { return sqlite.prepare(sql).get(...params) ?? null; },
      async all() { return { results: sqlite.prepare(sql).all(...params) }; },
      runSync() { writeStatements++; return { success: true, meta: sqlite.prepare(sql).run(...params) }; },
      async run() { return stmt.runSync(); },
    };
    return stmt;
  };
  const db = { prepare, async batch(stmts) { sqlite.exec("BEGIN"); try { const results = []; for (const stmt of stmts) results.push(stmt.runSync()); sqlite.exec("COMMIT"); return results; } catch (error) { sqlite.exec("ROLLBACK"); throw error; } } };
  return { sqlite, db, get writes() { return writeStatements; } };
}
const env = (db) => ({ DB: db, YT_API_KEY: "unit-test-only" });
const context = () => { const pending = []; return { pending, waitUntil(promise) { pending.push(promise); }, passThroughOnException() {} }; };
const fakeVideo = { id: "examplevideo1", snippet: { title: "Test", channelTitle: "Channel", categoryId: "10", publishedAt: "2026-01-01T00:00:00Z", tags: ["test"], description: "Sample" }, statistics: { viewCount: "1000", likeCount: "50" }, contentDetails: { duration: "PT3M" } };
async function withUpstream(fn) {
  const originalFetch = globalThis.fetch; const oldCaches = globalThis.caches;
  const calls = [];
  globalThis.fetch = async (url) => { const u = new URL(url); assert.equal(u.hostname, "www.googleapis.com"); calls.push(u); return Response.json({ items: [fakeVideo] }); };
  globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };
  try { await fn(calls); } finally { globalThis.fetch = originalFetch; globalThis.caches = oldCaches; }
}

test("2h UTC cadence and stale-run classification", () => {
  assert.equal(COLLECTION_CRON, "0 */2 * * *");
  assert.equal(COLLECTION_INTERVAL_SECONDS, 7200);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T08:00:00Z")), true);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T08:15:00Z")), false);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T09:00:00Z")), false);
  assert.equal(normalizeCollectorRunStatus("running", 0, 1799), "running");
  assert.equal(normalizeCollectorRunStatus("running", 0, 1800), "failed");
  assert.equal(normalizeCollectorRunStatus("success", 0, 9999), "success");
});

test("expired or missing D1 snapshot fetches current YouTube data without any writes", async () => {
  const fixture = setup();
  await withUpstream(async (calls) => {
    const ctx = context();
    const response = await worker.fetch(new Request("http://localhost/api/youtube/trending?region=KR"), env(fixture.db), ctx);
    const result = await response.json();
    assert.equal(response.status, 200); assert.equal(result.dataOrigin, "youtube_api");
    assert.equal(result.historyEnabled, false); assert.equal(result.videos.length, 1);
    assert.equal(fixture.writes, 0); assert.equal(calls.length, 1);
    await Promise.all(ctx.pending);
  });
  fixture.sqlite.close();
});

test("old 15-minute delivery is ignored; full 27 scopes share a bucket and cleanup is bounded", async () => {
  const fixture = setup(); const now = Math.floor(Date.now() / 1000);
  const insert = fixture.sqlite.prepare("INSERT INTO youtube_snapshots VALUES (?,?,?,?,?,?,?)");
  for (let i = 0; i < 40; i++) insert.run(`old${i}`, "KR", "all", null, now - 31*86400 - i*900, -100-i, 0);
  insert.run("within30days", "JP", "all", null, now - 29*86400, -1000, 0);
  await withUpstream(async (calls) => {
    const slot = Math.floor(Date.now()/7_200_000)*7_200_000;
    const skipped = context(); await worker.scheduled({ scheduledTime: slot + 900_000, cron: "*/15 * * * *" }, env(fixture.db), skipped);
    assert.equal(skipped.pending.length, 0); assert.equal(calls.length, 0);
    const ctx = context(); await worker.scheduled({ scheduledTime: slot, cron: COLLECTION_CRON }, env(fixture.db), ctx); await Promise.all(ctx.pending);
    assert.equal(calls.length, 27);
    assert.equal(new Set(calls.map(u=>`${u.searchParams.get("regionCode")}:${u.searchParams.get("videoCategoryId")}`)).size, 27);
    const counts=fixture.sqlite.prepare("SELECT COUNT(*) AS n, COUNT(DISTINCT captured_bucket) AS bucket_count FROM youtube_snapshots WHERE captured_at = ?").get(slot/1000);
    assert.equal(counts.n,27); assert.equal(counts.bucket_count,1);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshots WHERE id LIKE 'old%'").get().n,13);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshots WHERE id='within30days'").get().n,1);
    const status=fixture.sqlite.prepare("SELECT status,scopes_succeeded FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1").get();
    assert.equal(status.status,"success"); assert.equal(status.scopes_succeeded,27);
    const sig=await worker.fetch(new Request("http://localhost/api/youtube/signals?region=KR"), env(fixture.db), context());
    const body=await sig.json(); assert.equal(sig.status,200); assert.equal(body.scopeCount,9); assert.equal(body.analysisCount,1);
  });
  fixture.sqlite.close();
});

test("long-running collector status is reported as incomplete, not perpetual running", async () => {
  const fixture=setup(); const now=Math.floor(Date.now()/1000);
  fixture.sqlite.prepare("INSERT INTO youtube_collector_runs(id,trigger,status,started_at,scopes_total) VALUES(?,?,?,?,?)").run("oldrun","cron","running",now-3600,27);
  const r=await worker.fetch(new Request("http://localhost/api/youtube/collector-status"),env(fixture.db),context());
  const body=await r.json(); assert.equal(body.latestRun.status,"failed"); assert.equal(body.latestRun.completedAt,null); assert.match(body.latestRun.errorSummary,/completion unconfirmed/);
  fixture.sqlite.close();
});


test("packed D1 path retains all 27 scopes and exposes historical metrics without duplicate metadata", async () => {
  const fixture = setup(true); const flags = {...env(fixture.db), RADAR_STORAGE_LAYOUT:"packed-v1"};
  await withUpstream(async (calls) => {
    const slot = Math.floor(Date.now()/7_200_000)*7_200_000;
    for (const time of [slot-7_200_000, slot]) {
      const ctx=context(); await worker.scheduled({scheduledTime:time,cron:COLLECTION_CRON},flags,ctx); await Promise.all(ctx.pending);
    }
    assert.equal(calls.length,54);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshot_payloads").get().n,54);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_video_metadata").get().n,1);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_rankings").get().n,54);
    const count=fixture.sqlite.prepare("SELECT scopes_succeeded AS n FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1").get().n;
    assert.equal(count,27);
    for(const path of ["history?videoId=examplevideo1&hours=720&region=KR","category-trends?hours=168&region=KR","churn?hours=168&region=KR","signals?region=KR","rising-keywords?hours=24&region=KR","signal-validation?region=KR"]) {
      const response=await worker.fetch(new Request(`http://localhost/api/youtube/${path}`),flags,context());
      assert.equal(response.status,200,path);
      const body=await response.json();
      if(path.startsWith("history")) {assert.equal(body.points.length,2);assert.equal(body.points[0].views,1000);}
      if(path.startsWith("signals")) assert.equal(body.scopeCount,9);
    }
  });
  fixture.sqlite.close();
});

test("Opportunity Radar defaults to disabled without touching D1 or upstream",async()=>{
  const r=await worker.fetch(new Request("http://localhost/api/youtube/opportunities"),{DB:{prepare(){throw new Error("must not read D1");}}},context());
  assert.equal(r.status,403);
  assert.equal((await r.json()).code,"analytics_approval_required");
  const post=await worker.fetch(new Request("http://localhost/api/youtube/opportunities",{method:"POST"}),{},context());
  assert.equal(post.status,405);
});
for(const packed of [false,true])test(`Opportunity Radar reads complete cohorts without writes or changing cron (packed=${packed})`,async()=>{
  const fixture=setup(packed);
  const flags={...env(fixture.db),RADAR_STORAGE_LAYOUT:packed?"packed-v1":undefined,RADAR_OPPORTUNITY_ANALYTICS_APPROVED:"1"};
  await withUpstream(async calls=>{
    const slot=Math.floor(Date.now()/7_200_000)*7_200_000;
    for(const time of [slot-7_200_000,slot]){
      const ctx=context();await worker.scheduled({scheduledTime:time,cron:COLLECTION_CRON},flags,ctx);await Promise.all(ctx.pending);
    }
    const before=fixture.writes;
    const ctx=context();
    const r=await worker.fetch(new Request("http://localhost/api/youtube/opportunities"),flags,ctx);
    const body=await r.json();
    assert.equal(r.status,200);assert.equal(body.status,"ready");assert.equal(body.coverage,27);assert.equal(body.uniqueVideos,1);
    assert.equal(body.previousCapturedAt,(slot-7_200_000)/1000);assert.equal(body.intervalSeconds,7200);
    assert.equal(fixture.writes,before);assert.equal(calls.length,54);
    await Promise.all(ctx.pending);
    fixture.sqlite.prepare("DELETE FROM youtube_snapshots WHERE region='KR' AND scope='all' AND captured_at=?").run(slot/1000);
    const p=await worker.fetch(new Request("http://localhost/api/youtube/opportunities"),flags,context());
    const partial=await p.json(); assert.notEqual(partial.capturedAt,slot/1000);assert.equal(partial.ideas.length,0);
  });
  fixture.sqlite.close();
});

test("opportunity endpoint reads subscriber count only from actual video-channel ID, excludes hidden, caches by fixed URL",async()=>{
  const fixture=setup(false),slot=Math.floor(Date.now()/7_200_000)*7_200_000;
  const flags={...env(fixture.db),RADAR_OPPORTUNITY_ANALYTICS_APPROVED:"1"};
  await withUpstream(async()=>{
    const ctx=context();await worker.scheduled({scheduledTime:slot,cron:COLLECTION_CRON},flags,ctx);await Promise.all(ctx.pending);
  });
  fixture.sqlite.exec("UPDATE youtube_rankings SET sample_count=3, views_per_hour=100,view_acceleration=20,breakout_status='EARLY',momentum_score=80");
  const original=globalThis.fetch,oldCaches=globalThis.caches;const calls=[],cacheMap=new Map();
  globalThis.fetch=async (url)=>{
    const u=new URL(url);calls.push(u);
    assert.equal(u.hostname,"www.googleapis.com");
    if(u.pathname.endsWith("/videos")){assert.equal(u.searchParams.get("id"),"examplevideo1");return Response.json({items:[{id:"examplevideo1",snippet:{channelId:"UCactualchannel0123456789"}}]});}
    assert.ok(u.pathname.endsWith("/channels"));assert.equal(u.searchParams.get("id"),"UCactualchannel0123456789");
    return Response.json({items:[{id:"UCactualchannel0123456789",statistics:{subscriberCount:"12000",hiddenSubscriberCount:false}}]});
  };
  globalThis.caches={default:{match:async r=>cacheMap.get(r.url)?.clone(),put:async(r,response)=>{cacheMap.set(r.url,response.clone());}}};
  try{
    const before=fixture.writes,ctx=context();
    const first=await worker.fetch(new Request("http://localhost/api/youtube/opportunities"),flags,ctx);
    const result=await first.json(); await Promise.all(ctx.pending);
    assert.equal(result.smallChannels.length,1);assert.equal(result.smallChannels[0].subscriberCount,12000);assert.equal(calls.length,2);assert.equal(fixture.writes,before);
    const second=await worker.fetch(new Request("http://localhost/api/youtube/opportunities?arbitrary=1"),flags,context());
    assert.equal((await second.json()).smallChannels[0].subscriberCount,12000);assert.equal(calls.length,2);
    cacheMap.clear();
    globalThis.fetch=async url=>new URL(url).pathname.endsWith("/videos")?Response.json({items:[{id:"examplevideo1",snippet:{channelId:"UCactualchannel0123456789"}}]}):Response.json({items:[{id:"UCactualchannel0123456789",statistics:{subscriberCount:"1000",hiddenSubscriberCount:true}}]});
    const hidden=await worker.fetch(new Request("http://localhost/api/youtube/opportunities"),flags,context());assert.equal((await hidden.json()).smallChannels.length,0);
  }finally{globalThis.fetch=original;globalThis.caches=oldCaches;fixture.sqlite.close();}
});

test("packed signal cache shares canonical region keys without writing to D1", async()=>{
 const fixture=setup(true), flags={...env(fixture.db),RADAR_STORAGE_LAYOUT:"packed-v1"};
 await withUpstream(async()=>{
  const slot=Math.floor(Date.now()/7_200_000)*7_200_000;
  const ctx=context();await worker.scheduled({scheduledTime:slot,cron:COLLECTION_CRON},flags,ctx);await Promise.all(ctx.pending);
  const map=new Map();globalThis.caches={default:{match:async req=>map.get(req.url)?.clone(),put:async(req,res)=>{map.set(req.url,res.clone());}}};
  let reads=0;const db={...fixture.db,prepare(sql){reads++;return fixture.db.prepare(sql);}};
  const before=fixture.writes;const one=context();
  let r=await worker.fetch(new Request("http://localhost/api/youtube/signals?region=KR&noise=1"),{...flags,DB:db},one);
  assert.equal(r.status,200);assert.equal((await r.json()).scopeCount,9);await Promise.all(one.pending);
  assert.ok(reads>0);reads=0;
  r=await worker.fetch(new Request("http://localhost/api/youtube/signals?noise=2&region=KR"),{...flags,DB:db},context());
  assert.equal(r.status,200);assert.equal((await r.json()).scopeCount,9);
  assert.equal(reads,0,"canonical cache hit must not query D1");
  assert.equal(fixture.writes,before,"HTTP analytics never write to D1");
 });
 fixture.sqlite.close();
});

test("packed retention v2 is explicit, migrated, and preserves live collector/status", async()=>{
 const fixture=setup(true);
 const flags={...env(fixture.db),RADAR_STORAGE_LAYOUT:"packed-v1",RADAR_PACKED_RETENTION_V2:"1"};
 const now=Math.floor(Date.now()/1000),hour=Math.floor((now-3*86400)/3600)*3600;
 const insert=fixture.sqlite.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)");
 insert.run("older","KR","all",null,hour,Math.floor(hour/900),0);
 insert.run("newer","KR","all",null,hour+2700,Math.floor((hour+2700)/900),0);
 fixture.sqlite.exec(readFileSync(new URL("../db/packed-retention-v2.sql",import.meta.url),"utf8"));
 await withUpstream(async calls=>{
  const slot=Math.floor(Date.now()/7_200_000)*7_200_000;
  const ctx=context();await worker.scheduled({scheduledTime:slot,cron:COLLECTION_CRON},flags,ctx);await Promise.all(ctx.pending);
  assert.equal(calls.length,27);assert.equal(fixture.sqlite.prepare("SELECT count(*) n FROM youtube_snapshots WHERE id='older'").get().n,0);
  assert.equal(fixture.sqlite.prepare("SELECT count(*) n FROM youtube_snapshots WHERE id='newer'").get().n,1);
  const status=await worker.fetch(new Request("http://localhost/api/youtube/collector-status"),flags,context());
  assert.equal(status.status,200);const body=await status.json();assert.equal(body.latestRun.scopesSucceeded,27);
  assert.ok(body.lastSuccessAt);
 });
 fixture.sqlite.close();
});

test("packed collector binds exact 15-minute time range for feed build, not the full region history",async()=>{
 const fixture=setup(true);
 const queries=[];
 const wrapped={...fixture.db,prepare(sql){
  const stmt=fixture.db.prepare(sql),bind=stmt.bind;
  stmt.bind=(...values)=>{queries.push({sql,values});return bind.apply(stmt,values);};
  return stmt;
 }};
 const flags={...env(wrapped),RADAR_STORAGE_LAYOUT:"packed-v1"};
 try{
  await withUpstream(async(calls)=>{
   const slot=Math.floor(Date.now()/7_200_000)*7_200_000;
   const ctx=context();await worker.scheduled({scheduledTime:slot,cron:COLLECTION_CRON},flags,ctx);await Promise.all(ctx.pending);
   assert.equal(calls.length,27);
   const selected=queries.filter(x=>x.sql.includes("INDEXED BY youtube_snapshots_region_captured_idx")&&x.sql.includes("captured_bucket"));
   assert.equal(selected.length,6); // metadata and dedup for three markets
   for(const {values} of selected){assert.equal(values.length,4);assert.equal(values[2],slot/1000);assert.equal(values[3],slot/1000+900);}
   const view=await worker.fetch(new Request("http://localhost/api/youtube/signals?region=KR"),flags,context());
   assert.equal(view.status,200);assert.equal((await view.json()).scopeCount,9);
  });
 }finally{fixture.sqlite.close();}
});


function validationFixture() {
  const f=setup(true);
  f.sqlite.exec("DROP TABLE youtube_packed_validation_rollups");
  f.sqlite.exec(readFileSync(new URL("../db/packed-validation-rollup.sql",import.meta.url),"utf8"));
  const queries=[];
  let failAggregate=false;
  const db={...f.db,prepare(sql){queries.push(sql);if(failAggregate&&sql.includes("WITH observations AS MATERIALIZED"))throw Error("validation aggregate unavailable");return f.db.prepare(sql);}};
  const flags={...env(db),RADAR_STORAGE_LAYOUT:"packed-v1",RADAR_PACKED_VALIDATION_ROLLUP_V1:"1"};
  const slot=Math.floor(Date.now()/43_200_000)*43_200_000;
  const signalAt=slot/1000-2*86400;
  f.sqlite.prepare("INSERT INTO youtube_video_metadata VALUES(?,?,?)").run("rollup-meta",JSON.stringify(["rollupvideo1","Real-shaped test","Channel","10","Music","","","[]",null]),Math.floor(signalAt/86400));
  for(const [at,rank,status] of [[signalAt,15,"EARLY"],[signalAt+7200,7,"STEADY"]]){
    const id="rollup-KR-"+at;
    f.sqlite.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)").run(id,"KR","all",null,at,Math.floor(at/900),1);
    f.sqlite.prepare("INSERT INTO youtube_snapshot_payloads VALUES(?,?)").run(id,JSON.stringify([["rollup-meta",rank,null,null,0,100,2,10,0,0,3,90,70,80,status,300,"LONG_FORM",8]]));
  }
  return {f,flags,slot,queries,fail(){failAggregate=true;}};
}
const validationRequest=(flags,region="KR")=>worker.fetch(new Request("http://localhost/api/youtube/signal-validation?region="+region),flags,context());

test("optimized validation HTTP only uses shared PK result; missing result is not zero; raw flag-off remains exact",async()=>{
  const {f,flags,queries}=validationFixture();
  const before=f.writes;
  const result=await validationRequest(flags);
  const body=await result.json();
  assert.equal(result.status,200);
  assert.equal(body.status,"gathering");assert.equal(body.observedSignals,null);assert.equal(body.asOf,null);
  assert.equal(queries.length,1);assert.match(queries[0],/youtube_packed_validation_rollups/);
  assert.equal(f.writes,before);
  const old=await validationRequest({...flags,RADAR_PACKED_VALIDATION_ROLLUP_V1:"0"});
  const exact=await old.json();assert.equal(exact.observedSignals,1);assert.equal(exact.top10Hits,1);assert.equal(exact.risingHits,1);assert.equal(exact.averageLeadHours,2);
  f.sqlite.close();
});

test("cron materializes exact retrospective result once per market slot, preserving prior result on aggregate failure",async()=>{
  const {f,flags,slot,queries,fail}=validationFixture();
  await withUpstream(async()=>{
    async function collect(time){const c=context();await worker.scheduled({scheduledTime:time,cron:COLLECTION_CRON},flags,c);await Promise.all(c.pending);}
    const count=()=>queries.filter(q=>q.includes("WITH observations AS MATERIALIZED")).length;
    await collect(slot);
    assert.equal(count(),1);
    const r=await validationRequest(flags);const a=await r.json();
    assert.equal(a.status,"ready");assert.equal(a.asOf,new Date(slot).toISOString());
    assert.deepEqual([a.observedSignals,a.top10Hits,a.risingHits,a.averageLeadHours],[1,1,1,2]);
    await collect(slot);assert.equal(count(),1);
    const missing=await validationRequest(flags,"US");assert.equal((await missing.json()).status,"gathering");
    await collect(slot+7_200_000);assert.equal(count(),1);
    await collect(slot+14_400_000);assert.equal(count(),2);assert.equal((await (await validationRequest(flags,"US")).json()).observedSignals,0);
    await collect(slot+28_800_000);assert.equal(count(),3);assert.equal((await (await validationRequest(flags,"JP")).json()).status,"ready");
    fail();await collect(slot+43_200_000);assert.equal(count(),4);
    assert.deepEqual(await (await validationRequest(flags)).json(),a);
    await collect(slot+43_200_000);assert.equal(count(),4);
  });
  f.sqlite.close();
});

test("missing rollout schema gives storage error instead of expensive fallback",async()=>{
  const f=setup(true);f.sqlite.exec("DROP TABLE youtube_packed_validation_rollups");const queries=[];
  const flags={...env({...f.db,prepare(sql){queries.push(sql);return f.db.prepare(sql);}}),RADAR_STORAGE_LAYOUT:"packed-v1",RADAR_PACKED_VALIDATION_ROLLUP_V1:"1"};
  const response=await validationRequest(flags);
  assert.equal(response.status,503);assert.equal(queries.length,1);assert.match(queries[0],/youtube_packed_validation_rollups/);assert.equal(f.writes,0);
  f.sqlite.close();
});

test("partial selected market preserves rollup; unrelated market failure does not block its refresh",async()=>{
  const {f,flags,slot,queries}=validationFixture();
  await withUpstream(async()=>{
    const upstream=globalThis.fetch;
    let failingMarket="JP";
    globalThis.fetch=async req=>{
      const u=new URL(req);
      if(u.searchParams.get("regionCode")===failingMarket&&u.searchParams.get("videoCategoryId")==="10") throw Error("one scope unavailable");
      return upstream(req);
    };
    const collect=async t=>{const c=context();await worker.scheduled({scheduledTime:t,cron:COLLECTION_CRON},flags,c);await Promise.all(c.pending);};
    try {
      await collect(slot);
      const initial=await (await validationRequest(flags)).json();assert.equal(initial.status,"ready");
      failingMarket="KR";
      await collect(slot+43_200_000);
      assert.deepEqual(await (await validationRequest(flags)).json(),initial);
      assert.equal(queries.filter(q=>q.includes("WITH observations AS MATERIALIZED")).length,1);
    } finally {globalThis.fetch=upstream;}
  });
  f.sqlite.close();
});

test("legacy and rollup cache identities remain distinct; a legacy DB ignores rollup flag",async()=>{
  const {f,flags}=validationFixture();
  const oldCaches=globalThis.caches;
  const cacheMap=new Map();
  globalThis.caches={default:{match:async r=>cacheMap.get(r.url)?.clone(),put:async(r,res)=>{cacheMap.set(r.url,res.clone());}}};
  try {
    const ctx=context(),url=new Request("http://localhost/api/youtube/signal-validation?region=KR");
    const legacyPacked=await worker.fetch(url,{...flags,RADAR_PACKED_VALIDATION_ROLLUP_V1:"0"},ctx);
    await Promise.all(ctx.pending);assert.equal((await legacyPacked.json()).observedSignals,1);
    const rolled=await validationRequest(flags);assert.equal((await rolled.json()).status,"gathering");
    const legacy=setup(); const r=await validationRequest({...env(legacy.db),RADAR_PACKED_VALIDATION_ROLLUP_V1:"1"});
    assert.equal(r.status,200);assert.equal((await r.json()).observedSignals,0);legacy.sqlite.close();
  } finally {globalThis.caches=oldCaches;f.sqlite.close();}
});

test("late cron seconds preserve actual capture but share a single canonical validation slot", async()=>{
  const {f,flags,slot,queries}=validationFixture();
  try {
    await withUpstream(async()=>{
      const collect=async time=>{const c=context();await worker.scheduled({scheduledTime:time,cron:COLLECTION_CRON},flags,c);await Promise.all(c.pending);};
      const count=()=>queries.filter(q=>q.includes("WITH observations AS MATERIALIZED")).length;
      const jp=slot+28_800_000;
      await collect(jp+22_000);
      assert.equal(count(),1);
      const row=f.sqlite.prepare("SELECT attempted_slot,as_of FROM youtube_packed_validation_rollups WHERE region='JP'").get();
      assert.equal(row.attempted_slot,jp/1000);assert.equal(row.as_of,jp/1000);
      assert.equal(f.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshots WHERE captured_at=?").get(jp/1000+22).n,27);
      await collect(jp+59_000);await collect(jp);
      assert.equal(count(),1);
      await collect(jp+60_000);await collect(jp+7_200_000+59_000);
      assert.equal(count(),1);
      await collect(jp+14_400_000+59_000);
      assert.equal(count(),2);
      assert.equal(f.sqlite.prepare("SELECT attempted_slot FROM youtube_packed_validation_rollups WHERE region='KR'").get().attempted_slot,(jp+14_400_000)/1000);
    });
  } finally {f.sqlite.close();}
});
