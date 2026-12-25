import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
const lib=await import('../lib/discovery-raw.ts');
const fixture={id:'abcdefghijk',snippet:{title:'Original title',channelTitle:'Actual channel',channelId:'UC1234567890123456789012',categoryId:'20',publishedAt:'2026-12-25T00:00:00Z',thumbnails:{medium:{url:'https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg'}}},statistics:{viewCount:'12345'},contentDetails:{duration:'PT2M10S'}};
test('raw projection omits derived and unreported values; keeps source metadata',()=>{
 const x=lib.projectDiscoveryVideo({...fixture,velocity:99,momentumScore:100});
 assert.equal(x.views,12345);assert.equal(x.likes,null);assert.equal(x.durationSeconds,130);assert.equal(x.publishedAt,fixture.snippet.publishedAt);
 assert.equal(x.channelId,fixture.snippet.channelId);assert.ok(!('velocity' in x));assert.ok(!('momentumScore' in x));
 assert.equal(lib.projectDiscoveryVideo({id:'abcdefghijk',snippet:{title:'Title'}}).publishedAt,null);
 assert.equal(lib.projectDiscoveryVideo({id:'bad',snippet:{title:'Title'}}),null);
});
test('publication, duration, and known public subscribers are filters only, keeping original order',()=>{
 const now=Date.parse('2026-12-25T01:00:00Z');const first=lib.projectDiscoveryVideo(fixture), second={...first,id:'secondvideo',publishedAt:'2026-12-20T00:00:00Z',durationSeconds:181,subscriberCount:50000};const third={...first,id:'thirdvideo',publishedAt:null,durationSeconds:null,subscriberCount:499};
 const rows=[{...first,subscriberCount:null},second,third];
 assert.deepEqual(lib.filterDiscoveryVideos(rows,'ideas','all',now).map(x=>x.id),['abcdefghijk']);
 assert.deepEqual(lib.filterDiscoveryVideos(rows,'small','all',now).map(x=>x.id),['secondvideo','thirdvideo']);
 assert.deepEqual(lib.filterDiscoveryVideos(rows,'categories','under-3m',now).map(x=>x.id),['abcdefghijk']);
 assert.deepEqual(lib.filterDiscoveryVideos(rows,'categories','unknown',now).map(x=>x.id),['thirdvideo']);
});
test('public counts use the exact channel ID and exclude hidden/malformed values',()=>{
 const base=[lib.projectDiscoveryVideo(fixture)];const valid={id:fixture.snippet.channelId,statistics:{hiddenSubscriberCount:false,subscriberCount:'49900'}};
 assert.equal(lib.withPublicSubscribers(base,[valid])[0].subscriberCount,49900);
 assert.equal(lib.withPublicSubscribers(base,[{...valid,statistics:{...valid.statistics,hiddenSubscriberCount:true}}])[0].subscriberCount,null);
 assert.equal(lib.withPublicSubscribers(base,[{...valid,id:'UCotherchannel0000000000'}])[0].subscriberCount,null);
});
test('no simulated dataset or toggle is exposed and no approved analytics call from discovery',()=>{
 const page=readFileSync(new URL('../app/opportunities/page.tsx',import.meta.url),'utf8'),board=readFileSync(new URL('../app/opportunities/opportunity-board.tsx',import.meta.url),'utf8');
 assert.doesNotMatch(page,/initialDemo|demo===/);assert.doesNotMatch(board,/opportunityDemo|가상 데이터|\/api\/youtube\/opportunities["']/);assert.match(board,/\/api\/youtube\/discovery/);
});
test('raw endpoint validates bounded region/category, shares chart cache and enriches only small-channel mode',async()=>{
 const {default:worker}=await import(new URL('../dist/server/index.js',import.meta.url).href);const orig=globalThis.fetch,old=globalThis.caches;const calls=[],map=new Map();
 globalThis.fetch=async url=>{const u=new URL(url);calls.push(u);return Response.json({items:u.pathname.endsWith('/channels')?[{id:fixture.snippet.channelId,statistics:{subscriberCount:'12300',hiddenSubscriberCount:false}}]:[fixture]});};
 globalThis.caches={default:{match:async r=>map.get(r.url)?.clone(),put:async(r,v)=>{map.set(r.url,v.clone());}}};
 const pending=[];const ctx={waitUntil(p){pending.push(p)}};
 const req=path=>worker.fetch(new Request('https://radar.test/api/youtube/discovery'+path),{YT_API_KEY:'test-key',DB:{prepare(){throw Error('must not access D1')}}},ctx);
 try{
  assert.equal((await req('?region=GB')).status,400);
  assert.equal((await req('?region=KR&category=999')).status,400);
  assert.equal((await req('?region=KR&category=20&small=1')).status,400);
  assert.equal(calls.length,0);
  const first=await req('?region=KR&noise=1');assert.equal(first.status,200);assert.equal((await first.json()).videos[0].views,12345);
  await Promise.all(pending);assert.equal(calls.length,1);
  // A subscriber cache must not extend the age of the underlying chart.
  const chartKey=[...map.keys()][0];const older=await map.get(chartKey).json();older.capturedAt=new Date(Date.now()-3500*1000).toISOString();map.set(chartKey,Response.json(older));
  const small=await req('?small=1&region=KR');assert.equal(small.status,200);assert.equal((await small.json()).videos[0].subscriberCount,12300);assert.ok(Number(small.headers.get("cache-control").match(/s-maxage=(\d+)/)[1])<=105);
  await Promise.all(pending);assert.equal(calls.length,2);
  assert.equal((await req('?small=1&region=KR&noise=2')).status,200);assert.equal(calls.length,2);
  globalThis.fetch=async()=>new Response('',{status:403});
  assert.equal((await req('?region=US')).status,502);
 }finally{globalThis.fetch=orig;globalThis.caches=old;}
});
