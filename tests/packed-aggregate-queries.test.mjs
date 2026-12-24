import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {PACKED_CHURN_SQL,PACKED_VALIDATION_SQL,calculatePackedChurn} from '../worker/packed-aggregate-queries.ts';
const legacySource=readFileSync(new URL('../worker/youtube-store.ts',import.meta.url),'utf8');
function getLegacy(start){const startIndex=legacySource.indexOf(start);assert.ok(startIndex>=0);return legacySource.slice(startIndex,legacySource.indexOf('`',startIndex));}
test('packed hourly churn and signal outcome SQL match legacy algorithms on real-shaped packed snapshots',()=>{
 const db=new DatabaseSync(':memory:');db.exec(readFileSync(new URL('../db/compact-schema.sql',import.meta.url),'utf8'));
 const base=1_000_000;const videos=['video000001','video000002','video000003'];
 for(const [i,v] of videos.entries())db.prepare('INSERT INTO youtube_video_metadata VALUES(?,?,?)').run('meta'+i,JSON.stringify([v,v,'A',null,'Music','','','[]',null]),0);
 for(const [i,at] of [base,base+900,base+3600,base+7200].entries()){
  for(const scope of ['all','10']){
   const ids=i===0?[0,1]:i===3?[0,2]:[1,2];const payload=ids.map((id,j)=>['meta'+id,(id===0&&i===0)?12:j+1,null,null,0,100+i,2,10,0,0,3,90,70,80,i===0?'EARLY':'STEADY',30,'SHORTS',2]);
   const snap=scope+':'+at;db.prepare('INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)').run(snap,'KR',scope,null,at,Math.floor(at/900),payload.length);db.prepare('INSERT INTO youtube_snapshot_payloads VALUES (?,?)').run(snap,JSON.stringify(payload));
  }
 }
 const oldChurn=getLegacy('WITH hour_candidates AS (');
 assert.deepEqual(calculatePackedChurn(db.prepare(PACKED_CHURN_SQL).all('KR',base)),db.prepare(oldChurn).all('KR',base).map(x=>({...x})));
 const oldValidation=getLegacy('WITH signal_candidates AS (');
 const horizon=12*3600,mature=base+3600;
 assert.deepEqual(db.prepare(PACKED_VALIDATION_SQL).get('KR',base,mature+horizon,mature,horizon),db.prepare(oldValidation).get('KR',base,mature,'KR',horizon));
 db.close();
});
