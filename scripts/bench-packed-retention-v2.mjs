// Local-only workerd D1 synthetic fixture. No external APIs or production DB.
import { Miniflare } from "miniflare";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { prunePackedV2, EXPIRY_SQL, DUPLICATE_CANDIDATES_SQL, PACKED_LAST_SUCCESS_SQL } from "../worker/packed-retention.ts";

const mf=new Miniflare({modules:true,script:'export default {fetch(){return new Response("local benchmark")}}',d1Databases:{DB:"local-retention-only"}});
const db=await mf.getD1Database("DB");
const now=1800000000,H=3600,D=86400;
function sqlFile(path){
 // The checked-in SQL has trigger statements with interior semicolons;
 // split only at top-level statement boundaries, not inside BEGIN/END.
 return readFileSync(new URL(path,import.meta.url),"utf8").replace(/^--.*$/gm,"")
  .split(/;\s*(?=CREATE|INSERT|$)/i).map(x=>x.trim()).filter(Boolean);
}
const run=(q,...p)=>db.prepare(q).bind(...p).run();
const all=(q,...p)=>db.prepare(q).bind(...p).all();
const summary=r=>({read:r.meta.rows_read,write:r.meta.rows_written,returned:r.results.length});
try {
 for(const q of sqlFile("../db/compact-schema.sql"))await run(q);
 await run(`WITH RECURSIVE hours(h) AS (SELECT 1 UNION ALL SELECT h+1 FROM hours WHERE h<720),
 scopes(s) AS (SELECT 0 UNION ALL SELECT s+1 FROM scopes WHERE s<26),
 offsets(o) AS (VALUES(0),(900),(1800),(2700))
 INSERT INTO youtube_snapshots
 SELECT printf('%d:%d:%d',h,s,o),CASE WHEN s<9 THEN 'KR' WHEN s<18 THEN 'US' ELSE 'JP' END,
 CAST(s%9 AS TEXT),NULL,?-h*3600+o,(?-h*3600+o)/900,25
 FROM hours CROSS JOIN scopes CROSS JOIN offsets WHERE h<24 OR o=0`,now,now);
 await run("INSERT INTO youtube_snapshot_payloads SELECT id,'[]' FROM youtube_snapshots");
 await run(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<950)
 INSERT INTO youtube_collector_runs SELECT CAST(i AS TEXT),'cron','success',i,i+1,27,27,0,0,NULL FROM n`);
 const oldExpiry="SELECT id FROM youtube_snapshots WHERE captured_at<? ORDER BY captured_at LIMIT ?";
 const oldDuplicate=`SELECT older.id FROM youtube_snapshots older WHERE older.captured_at<? AND EXISTS(
 SELECT 1 FROM youtube_snapshots newer WHERE newer.region=older.region AND newer.scope=older.scope
 AND newer.captured_at>older.captured_at AND newer.captured_at<(CAST(older.captured_at/3600 AS INTEGER)+1)*3600)
 ORDER BY older.captured_at LIMIT ?`;
 const oldStatus="SELECT completed_at FROM youtube_collector_runs WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1";
 const old={expiry:await all(oldExpiry,now-30*D,27),dedup:await all(oldDuplicate,now-D,27),status:await all(oldStatus)};
 const migration=[];for(const q of sqlFile("../db/packed-retention-v2.sql"))migration.push(summary(await run(q)));
 const current={expiry:await all(EXPIRY_SQL,now-30*D,27),dedup:await all(DUPLICATE_CANDIDATES_SQL,now-D-H,now-D,108),status:await all(PACKED_LAST_SUCCESS_SQL)};
 assert.deepEqual(old.expiry.results,current.expiry.results);assert.deepEqual(old.dedup.results,current.dedup.results);assert.deepEqual(old.status.results,current.status.results);
 let batches=[];
 const tracked={prepare:db.prepare.bind(db),async batch(stmts){const r=await db.batch(stmts);batches.push(r.map(summary));return r;}};
 // Set only the isolated fixture's cursor to represent a completed historic sweep.
 await run("UPDATE youtube_packed_retention_cursor SET next_hour=? WHERE id=1",now-D);
 await prunePackedV2(tracked,now);
 const idle=batches.pop();
 // At the next two hours 81 duplicates from a now-eligible 15-minute cohort
 // are deleted; every scope retains the latest and cascade removes payload.
 const before=(await all("SELECT count(*) n FROM youtube_snapshots")).results[0].n;
 await prunePackedV2(tracked,now+2*H);
 const compact=batches.pop();
 const after=(await all("SELECT count(*) n FROM youtube_snapshots")).results[0].n;
 // This fixture has 3 expired hourly cohorts as time advances (bounded to 27).
 assert.equal(before-after,108);
 const leftovers=await all(DUPLICATE_CANDIDATES_SQL,now-D,now-D+2*H,108);
 assert.equal(leftovers.results.length,0);
 const cursor=(await all("SELECT next_hour FROM youtube_packed_retention_cursor")).results[0].next_hour;
 assert.equal(cursor,now-D+2*H);
 console.log(JSON.stringify({engine:"local miniflare D1",syntheticSnapshots:before,old:Object.fromEntries(Object.entries(old).map(([k,v])=>[k,summary(v)])),optimized:Object.fromEntries(Object.entries(current).map(([k,v])=>[k,summary(v)])),migration,steadyIdleBatch:idle,compactionBatch:compact,deleted:before-after,cursor},null,2));
}finally{await mf.dispose()}
