import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { prunePackedV2, PACKED_LAST_SUCCESS_SQL, EXPIRY_SQL, DUPLICATE_CANDIDATES_SQL } from "../worker/packed-retention.ts";

const hour=3600, day=86400, now=1800000000;
function fixture() {
 const sqlite=new DatabaseSync(":memory:");
 sqlite.exec("PRAGMA foreign_keys=ON");
 sqlite.exec(readFileSync(new URL("../db/compact-schema.sql",import.meta.url),"utf8"));
 let failBatch=false,beforeBatch;
 const db={
  prepare(sql) {
   let bindings=[];
   const stmt={bind(...values){bindings=values;return stmt;},
    async first(){return sqlite.prepare(sql).get(...bindings)??null;},
    sync(){return {success:true,meta:sqlite.prepare(sql).run(...bindings)};},
    async run(){return stmt.sync();}};
   return stmt;
  },
  async batch(stmts){if(beforeBatch){const fn=beforeBatch;beforeBatch=undefined;fn();}sqlite.exec("BEGIN");try{const out=[];for(const [i,s] of stmts.entries()){out.push(s.sync());if(failBatch&&i===3)throw Error("injected batch failure");}sqlite.exec("COMMIT");return out;}catch(e){sqlite.exec("ROLLBACK");throw e;}}
 };
 return {sqlite,db,fail(){failBatch=true;},recover(){failBatch=false;},beforeBatch(fn){beforeBatch=fn;}};
}
function insert(f,region,scope,at) {
 const id=region+":"+scope+":"+at;
 f.sqlite.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)").run(id,region,scope,null,at,Math.floor(at/900),1);
 f.sqlite.prepare("INSERT INTO youtube_snapshot_payloads VALUES(?,?)").run(id,"[]");
 return id;
}
function migrate(f){f.sqlite.exec(readFileSync(new URL("../db/packed-retention-v2.sql",import.meta.url),"utf8"));}
function ids(f){return f.sqlite.prepare("SELECT id FROM youtube_snapshots ORDER BY id").all().map(x=>x.id);}
function cursor(f){return f.sqlite.prepare("SELECT next_hour FROM youtube_packed_retention_cursor WHERE id=1").get().next_hour;}
test("hourly compaction matches exhaustive newest-per-scope retention, keeps recent and partial scopes",async()=>{
 const f=fixture(),old=now-29*day;
 for(const region of ["KR","US","JP"])for(let s=0;s<9;s++)for(const offset of [0,900,1800,2700])insert(f,region,String(s),old+offset);
 for(const offset of [0,900,2700])insert(f,"KR","partial",now-2*day+offset);
 for(const offset of [0,900,1800,2700])insert(f,"KR","recent",now-hour+offset);
 const boundary=now-day-hour;
 insert(f,"JP","boundary",boundary+2700);
 insert(f,"JP","boundary",boundary+1800);
 insert(f,"US","single",old+900);
 // Expired data remains subject to the separate 30-day delete.
 insert(f,"US","expired",now-31*day);
 const expected=f.sqlite.prepare(`SELECT id FROM youtube_snapshots a WHERE captured_at>=? AND NOT (a.captured_at<? AND EXISTS(
 SELECT 1 FROM youtube_snapshots b WHERE a.region=b.region AND a.scope=b.scope AND b.captured_at>a.captured_at
 AND b.captured_at<(CAST(a.captured_at / 3600 AS INTEGER)+1)*3600)) ORDER BY id`).all(now-30*day,now-day).map(r=>r.id);
 migrate(f);
 for(let i=0;i<200;i++)await prunePackedV2(f.db,now);
 assert.deepEqual(ids(f),expected);
 assert.equal(cursor(f),now-day);
 assert.equal(f.sqlite.prepare("SELECT count(*) n FROM youtube_snapshot_payloads").get().n,expected.length);
 // Repeated idle runs don't move the watermark or remove more.
 await prunePackedV2(f.db,now);assert.deepEqual(ids(f),expected);
});
test("late historical insert rewinds cursor; failed deletion batch is atomic and resumes",async()=>{
 const f=fixture(),base=now-3*day;
 const kept=insert(f,"KR","all",base+2700);
 migrate(f);
 for(let i=0;i<30;i++)await prunePackedV2(f.db,now);
 assert.equal(cursor(f),now-day);
 const late=insert(f,"KR","all",base+900);
 assert.equal(cursor(f),base);
 f.fail();await assert.rejects(prunePackedV2(f.db,now),/injected/);
 assert.ok(ids(f).includes(late));assert.equal(cursor(f),base);
 f.recover();await prunePackedV2(f.db,now);
 assert.deepEqual(ids(f),[kept]);
});
test("bounded cleanup cannot skip an hour when more than its delete cap is eligible",async()=>{
 const f=fixture(),base=now-3*day;
 for(let s=0;s<50;s++)for(const off of [0,900,1800,2700])insert(f,"KR",String(s),base+off);
 migrate(f);
 await prunePackedV2(f.db,now);
 assert.equal(cursor(f),base);assert.ok(ids(f).length>50);
 await prunePackedV2(f.db,now);
 assert.equal(ids(f).length,50);assert.ok(cursor(f)>base);
});
test("covering index and exact last-success query avoid full scans on packed schema",()=>{
 const f=fixture();migrate(f);
 const sql=f.sqlite.prepare("INSERT INTO youtube_collector_runs(id,trigger,status,started_at,completed_at,scopes_total) VALUES(?, 'cron',?,?,?,27)");
 sql.run("later-start","success",20,25);sql.run("later-finish","success",10,30);
 sql.run("partial","partial",40,45);sql.run("unfinished","success",50,null);
 assert.equal(f.sqlite.prepare(PACKED_LAST_SUCCESS_SQL).get().completed_at,30);
 const plan=(q,...args)=>f.sqlite.prepare("EXPLAIN QUERY PLAN "+q).all(...args).map(x=>x.detail).join("\n");
 assert.match(plan(PACKED_LAST_SUCCESS_SQL),/youtube_collector_runs_success_completed_idx/);
 assert.match(plan(EXPIRY_SQL,now-30*day,27),/SEARCH.+youtube_snapshots_captured_id_idx/);
 assert.match(plan(DUPLICATE_CANDIDATES_SQL,now-2*day,now-day,108),/SEARCH older.+youtube_snapshots_captured_id_idx/);
});

test("concurrent rewind invalidates stale sweep without losing late historical data",async()=>{
 const f=fixture(),early=now-5*day,later=now-3*day;
 insert(f,"KR","all",early+2700);
 insert(f,"KR","all",later+2700);
 migrate(f);for(let i=0;i<30;i++)await prunePackedV2(f.db,now);
 const lateLater=insert(f,"KR","all",later+900);
 f.beforeBatch(()=>insert(f,"KR","all",early+900));
 await prunePackedV2(f.db,now);
 assert.equal(cursor(f),early);
 assert.ok(ids(f).includes(lateLater));
 for(let i=0;i<10;i++)await prunePackedV2(f.db,now);
 assert.equal(cursor(f),now-day);
 assert.equal(ids(f).length,2);
});
test("migration rerun preserves watermark, and new timestamps rewind to oldest affected hour",async()=>{
 const f=fixture(),old=now-4*day;
 const latest=insert(f,"KR","all",old+2700);
 migrate(f);for(let i=0;i<30;i++)await prunePackedV2(f.db,now);
 assert.equal(cursor(f),now-day);migrate(f);assert.equal(cursor(f),now-day);
 f.sqlite.prepare("UPDATE youtube_snapshots SET captured_at=? WHERE id=?").run(old+2699,latest);
 assert.equal(cursor(f),old);
});
