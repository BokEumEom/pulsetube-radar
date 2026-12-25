// Local-only D1 synthetic benchmark. No external APIs or production DB.
import { Miniflare } from "miniflare";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { PACKED_VALIDATION_SQL } from "../worker/packed-aggregate-queries.ts";
const mf=new Miniflare({modules:true,script:'export default {fetch(){return new Response("local benchmark")}}',d1Databases:{DB:"local-validation-only"}});
const db=await mf.getD1Database("DB");
const now=Math.floor(1800000000/7200)*7200;
const run=(q,...p)=>db.prepare(q).bind(...p).run();
const all=(q,...p)=>db.prepare(q).bind(...p).all();
try {
 const sql=readFileSync(new URL("../db/compact-schema.sql",import.meta.url),"utf8").replace(/^--.*$/gm,"").split(/;\s*(?=CREATE|INSERT|$)/i).map(x=>x.trim()).filter(Boolean);
 for(const q of sql) await run(q);
 // 6 days hourly + 1 day quarter-hourly (9 scopes, 25 rows each). 250
 // rotating IDs per market; sparse real-shaped EARLY/BREAKOUT signals.
 await run(`WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM n WHERE i<249)
 INSERT INTO youtube_video_metadata SELECT printf('meta%d',i),
 json_array(printf('video%09d',i),printf('Video %d',i),'Channel','10','Music','','','[]',null),0 FROM n`);
 await run(`WITH RECURSIVE hours(h) AS (SELECT 1 UNION ALL SELECT h+1 FROM hours WHERE h<=167),
 scopes(s) AS (SELECT 0 UNION ALL SELECT s+1 FROM scopes WHERE s<8),
 offsets(o) AS (VALUES(0),(900),(1800),(2700))
 INSERT INTO youtube_snapshots
 SELECT printf('%d:%d:%d',h,s,o),'KR',CAST(s AS TEXT),NULL,?-h*3600+o,(?-h*3600+o)/900,25
 FROM hours CROSS JOIN scopes CROSS JOIN offsets WHERE h<=24 OR o=0`,now,now);
 await run(`WITH RECURSIVE ranks(r) AS (SELECT 1 UNION ALL SELECT r+1 FROM ranks WHERE r<25)
 INSERT INTO youtube_snapshot_payloads
 SELECT s.id,json_group_array(json_array(
 printf('meta%d',(CAST(s.captured_at/7200 AS INTEGER)+CAST(s.scope AS INTEGER)*13+r)%250),
 r,NULL,NULL,0,10000+r,2,10,0,0,3,90,70,80,CASE WHEN r=15 AND s.captured_bucket%7=0 THEN 'EARLY' WHEN r=12 AND s.captured_bucket%11=0 THEN 'BREAKOUT' ELSE 'STEADY' END,300,'LONG_FORM',25))
 FROM youtube_snapshots s CROSS JOIN ranks GROUP BY s.id`);
 const direct=await all(PACKED_VALIDATION_SQL,"KR",now-7*86400,now,now-12*3600,12*3600);
 const aggregate=direct.results[0];assert.ok(aggregate.observed_signals>0);
 const legacySource=readFileSync(new URL("../worker/youtube-store.ts",import.meta.url),"utf8");
 const legacyStart=legacySource.indexOf("WITH signal_candidates AS (");
 const legacy=legacySource.slice(legacyStart,legacySource.indexOf("`",legacyStart));
 // Source packed SQL and legacy result agree for identical time cutoff.
 const expected=await all(legacy,"KR",now-7*86400,now-12*3600,"KR",12*3600);
 assert.deepEqual(direct.results,expected.results);
 await run("INSERT INTO youtube_packed_validation_rollups VALUES(?,?,?,?)","KR",now,now,JSON.stringify(aggregate));
 const stored=await all("SELECT as_of,result_json FROM youtube_packed_validation_rollups WHERE region=?","KR");
 assert.deepEqual(JSON.parse(stored.results[0].result_json),aggregate);
 console.log(JSON.stringify({engine:"local Miniflare D1, synthetic only",snapshots:(await all("SELECT COUNT(*) n FROM youtube_snapshots")).results[0].n,aggregate,aggregateReads:direct.meta.rows_read,lookupReads:stored.meta.rows_read,projected12RefreshesPerDay:direct.meta.rows_read*12,projected6RefreshesPerDay:direct.meta.rows_read*6},null,2));
}finally {await mf.dispose();}
