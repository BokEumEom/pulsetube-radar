import test from 'node:test';import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';import {readFileSync} from 'node:fs';
import {splitSignalVideos,storePackedSignalFeed,readPackedSignalFeed} from '../worker/packed-signal-feed.ts';
test('packed feed chunks preserve Unicode and bound total bytes per D1 row',()=>{
 const videos=Array.from({length:7},(_,n)=>({id:String(n),title:'영상🌏'.repeat(10)}));
 const chunks=splitSignalVideos(videos,200);
 assert.ok(chunks.length>1);assert.deepEqual(chunks.flatMap(x=>JSON.parse(x)),videos);
 for(const chunk of chunks)assert.ok(Buffer.byteLength(chunk)<=200);
});
test('read feed picks recent full cohort over partial, uses one indexed header+chunk lookup, expires stale',async()=>{
 const sqlite=new DatabaseSync(':memory:');sqlite.exec('PRAGMA foreign_keys=ON');sqlite.exec(readFileSync(new URL('../db/compact-schema.sql',import.meta.url),'utf8'));
 const queries=[];const db={prepare(sql){let args=[];const st={bind(...a){args=a;return st;},async first(){queries.push(sql);return sqlite.prepare(sql).get(...args)??null;},async all(){queries.push(sql);return {results:sqlite.prepare(sql).all(...args)};},runSync(){return sqlite.prepare(sql).run(...args);}};return st;},async batch(sts){sqlite.exec('BEGIN');try{for(const st of sts)st.runSync();sqlite.exec('COMMIT');}catch(e){sqlite.exec('ROLLBACK');throw e;}}};
 const at=1_800_000;const older={capturedAt:new Date(at*1000).toISOString(),scopeCount:9,analysisCount:1,videos:[{id:'older'}]},newer={capturedAt:new Date((at+900)*1000).toISOString(),scopeCount:4,analysisCount:1,videos:[{id:'partial'}]};
 await storePackedSignalFeed(db,'KR',older);await storePackedSignalFeed(db,'KR',newer);queries.length=0;
 assert.deepEqual(await readPackedSignalFeed(db,'KR',at-1),older);
 assert.equal(queries.length,2);assert.ok(queries.every(x=>!x.includes('youtube_rankings')));
 assert.deepEqual(await readPackedSignalFeed(db,'KR',at+1),newer);
 assert.equal(await readPackedSignalFeed(db,'KR',at+901),null);
 sqlite.close();
});
