import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { readFileSync } from 'node:fs';
import { advanceBaseline, rebuildPackedBaseline, readPackedBaseline } from '../worker/packed-baseline.ts';

const DAY=86400;
const t=31*DAY;
test('rolling latest-video state is exact: replaces observations, expires entries and aggregates channels', () => {
  const a=advanceBaseline([
    ['old','stale',20,t-30*DAY-1],
    ['switch','before',5,t-900],
    ['keep','current',20,t-100],
  ],[
    ['switch','current',10,t],['new','current',30,t],
  ],t);
  assert.deepEqual(a.state.map(x=>x[0]).sort(),['keep','new','switch']);
  assert.deepEqual(a.channels,[{channel:'current',baseline_velocity:20,baseline_videos:3}]);
});
test('ties from a prior refresh are replaced by authoritative new query result, earlier data cannot override a later observation',()=>{
 const result=advanceBaseline([['x','a',1,t],['y','a',4,t]], [['x','b',8,t],['y','b',1,t-30]],t);
 assert.equal(result.state.find(x=>x[0]==='x')[1],'b');
 assert.equal(result.state.find(x=>x[0]==='y')[1],'a');
});
function setup(){
 const sqlite=new DatabaseSync(':memory:');
 sqlite.exec(readFileSync(new URL('../db/compact-schema.sql',import.meta.url),'utf8'));
 const queried=[];
 const db={prepare(sql){let args=[];const stmt={bind(...a){args=a;return stmt;},async first(){queried.push({sql,args});return sqlite.prepare(sql).get(...args)??null;},async all(){queried.push({sql,args});return {results:sqlite.prepare(sql).all(...args)};},async run(){queried.push({sql,args});return sqlite.prepare(sql).run(...args);}};return stmt;}};
 function add(at,id,region='KR',scope='all',video='video000001',channel='A',velocity=4){
  const meta='m'+video+channel;
  sqlite.prepare('INSERT OR IGNORE INTO youtube_video_metadata VALUES(?,?,?)').run(meta,JSON.stringify([video,'Test',channel,null,'Other','','','[]',null]),0);
  sqlite.prepare('INSERT INTO youtube_snapshots VALUES (?,?,?,?,?,?,?)').run(id,region,scope,null,at,Math.floor(at/900),1);
  sqlite.prepare('INSERT INTO youtube_snapshot_payloads VALUES (?,?)').run(id,JSON.stringify([[meta,1,null,null,0,100,2,velocity,0,0,1,90,50,50,'EARLY',30,'SHORTS',1]]));
 }
 return {sqlite,db,add,queried};
}
test('seed and incremental refresh preserve baseline; public read is one key lookup and no ranking scan',async()=>{
 const f=setup();
 f.add(t-900,'previous','KR','all','video000001','A',10);
 f.add(t-900,'different scope','KR','10','video000001','A',999);
 f.add(t-900,'other','KR','20','video000002','A',20);
 await rebuildPackedBaseline(f.db,'KR',t-900,{bootstrap:true});
 assert.deepEqual(await readPackedBaseline(f.db,'KR',Math.floor((t-900)/900),t-900),[{channel:'A',baseline_velocity:15,baseline_videos:2}]);
 f.add(t,'now','KR','all','video000001','A',40);
 f.queried.length=0;
 await rebuildPackedBaseline(f.db,'KR',t);
 const range=f.queried.find(x=>x.sql.includes('ROW_NUMBER'));
 assert.ok(range.args.includes(t-900),'incremental reads only since prior captured time');
 f.queried.length=0;
 assert.deepEqual(await readPackedBaseline(f.db,'KR',Math.floor(t/900),t),[{channel:'A',baseline_velocity:30,baseline_videos:2}]);
 assert.equal(f.queried.length,1);
 assert.ok(!f.queried[0].sql.includes('youtube_rankings'));
 assert.deepEqual(await readPackedBaseline(f.db,'KR',Math.floor((t-900)/900),t-900),[{channel:'A',baseline_velocity:15,baseline_videos:2}],'older selected complete cohort remains valid');
 f.sqlite.close();
});
test('unseeded substantial history does not cause an accidental full scan; no stale cache is returned',async()=>{
 const f=setup();
 f.add(t-900,'old');
 for(let ix=1;ix<=80;ix++)f.add(t-900*(ix+1),'older'+ix);
 f.add(t,'new');
 await assert.rejects(rebuildPackedBaseline(f.db,'KR',t),/seed/i);
 assert.ok(!f.queried.some(x=>x.sql.includes('ROW_NUMBER')));
 await assert.rejects(readPackedBaseline(f.db,'KR',Math.floor(t/900),t),/baseline/i);
 f.sqlite.close();
});
