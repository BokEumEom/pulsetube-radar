import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import { readPackedHistoryRows } from '../worker/packed-history-lookup.ts';
const sqlite=new DatabaseSync(':memory:');
sqlite.exec(readFileSync(new URL('../db/compact-schema.sql',import.meta.url),'utf8'));
const statements=[];
const db={prepare(sql){let args=[];const stmt={bind(...a){args=a;return stmt;},async all(){statements.push({sql,args});return {results:sqlite.prepare(sql).all(...args)};}};return stmt;}};
function add(at,scope,meta,video,velocity,rank){
 const id='KR:'+scope+':'+at;
 sqlite.prepare('INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)').run(id,'KR',scope,null,at,Math.floor(at/900),1);
 sqlite.prepare('INSERT OR IGNORE INTO youtube_video_metadata VALUES(?,?,?)').run(meta,JSON.stringify([video,'title','A',null,'Music','','','[]',null]),0);
 sqlite.prepare('INSERT INTO youtube_snapshot_payloads VALUES (?,?)').run(id,JSON.stringify([[meta,rank,null,null,0,100,2,velocity,0,0,1,90,50,50,'EARLY',30,'SHORTS',1]]));
}
const now=2_000_000;
test('packed history filters stable video metadata before expanding payloads and retains old versions',async()=>{
 add(now-1800,'all','aaaa','video000001',10,2);
 add(now-1800,'10','bbbb','video000001',900,1);
 add(now-900,'all','cccc','video000001',25,4);
 add(now,'all','dddd','video000002',70,1);
 const r=await readPackedHistoryRows(db,'KR','video000001',now-3600);
 assert.deepEqual(r.map(x=>[x.captured_at,x.rank,x.views_per_hour]),[[now-1800,2,10],[now-900,4,25]]);
 const plan=sqlite.prepare("EXPLAIN QUERY PLAN SELECT id FROM youtube_video_metadata WHERE json_extract(metadata_json,'$[0]')=?").all('video000001');
 assert.ok(plan.some(x=>x.detail.includes('youtube_video_metadata_video_id_idx')));
 statements.length=0;
 assert.deepEqual(await readPackedHistoryRows(db,'KR','missing-video',now-3600),[]);
 assert.equal(statements.length,1,'unknown video ID never scans snapshots');
 sqlite.close();
});
