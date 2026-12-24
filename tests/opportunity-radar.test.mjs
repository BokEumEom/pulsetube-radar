import test from "node:test";
import assert from "node:assert/strict";
import { buildOpportunityRadar, selectEnrichmentIds, validateCohort, REGIONS, SCOPES } from "../lib/opportunity-radar.ts";

const now = 2000000;
const make = (id, region, overrides = {}) => ({id,region,scope:"all",title:id,channel:"Public creator",rank:1,views:10000,velocity:2000,acceleration:100,sampleCount:3,momentum:80,breakout:"EARLY",category:"게임",durationSeconds:90,publishedAt:now-3600,...overrides});
const cohort = (capturedAt, rows) => {
  const all = REGIONS.flatMap(region=>SCOPES.map(scope=>({region,scope,itemCount:1})));
  const existing = new Map(rows.map(row=>[`${row.region}:${row.scope}`,true]));
  const filled = [...rows,...all.filter(s=>!existing.has(`${s.region}:${s.scope}`)).map(s=>make(`background-${s.region}-${s.scope}`,s.region,{scope:s.scope,breakout:"NONE",sampleCount:1,velocity:0,acceleration:0,momentum:0,category:"기타",durationSeconds:0}))];
  return {capturedAt,bucket:capturedAt,scopes:all.map(s=>({...s,itemCount:filled.filter(r=>r.region===s.region&&r.scope===s.scope).length})),rows:filled};
};
const options={now,intervalSeconds:900,maxAgeSeconds:1050};
test("complete cohort checks exact scope and item counts rather than totals",()=>{
  const c=cohort(now,[make("example","KR")]);
  assert.equal(validateCohort(c),true);
  assert.equal(validateCohort({...c,scopes:c.scopes.slice(1)}),false);
  assert.equal(validateCohort({...c,rows:c.rows.slice(1)}),false);
  assert.equal(validateCohort({...c,scopes:[...c.scopes.slice(0,-1),c.scopes[0]]}),false);
});
test("stale or partial data yields no candidate output",()=>{
  const c=cohort(now-2000,[make("stale","JP")]);
  assert.equal(buildOpportunityRadar(c,null,{},options).status,"stale");
  assert.equal(buildOpportunityRadar({...c,scopes:[]},null,{},options).status,"waiting");
  assert.deepEqual(buildOpportunityRadar(c,null,{},options).ideas,[]);
});
test("measured ideas deduplicate IDs and do not infer channel size from a name",()=>{
  const c=cohort(now,[make("a","KR"),make("a","KR",{scope:"category:10"}),make("b","KR",{sampleCount:1}),make("c","US"),make("d","JP")]);
  const r=buildOpportunityRadar(c,null,{a:21000,c:180000,d:null},options);
  assert.deepEqual(r.ideas.map(x=>x.id).sort(),["a","c","d"]);
  assert.deepEqual(r.smallChannels.map(x=>x.id),["a"]);
  assert.equal(r.smallChannels[0].subscriberCount,21000);
});
test("overseas comparison reports sample absence and same-ID observed lead, never a prediction",()=>{
  const prior=cohort(now-900,[make("arrives","JP")]);
  const curr=cohort(now,[make("arrives","KR"),make("arrives","JP"),make("not-yet","US"),make("foreign","US"),make("foreign","KR"),make("not-yet","JP")]);
  const r=buildOpportunityRadar(curr,prior,{},options);
  assert.deepEqual(r.overseas.map(x=>[x.id,x.kind]).sort(),[["arrives","observed-before-kr"],["not-yet","foreign-only"]]);
  assert.equal(r.overseas.find(x=>x.id==="arrives").observedGapSeconds,900);
  assert.equal(r.overseas.find(x=>x.id==="not-yet").observedGapSeconds,null);
  const gapped=buildOpportunityRadar(curr,{...prior,capturedAt:now-5000}, {},options);
  assert.equal(gapped.overseas.some(x=>x.kind==="observed-before-kr"),false);
  assert.deepEqual(gapped.movements,[]);
});
test("category/duration counts use deduped region sample, unknown duration stays distinct",()=>{
  const p=cohort(now-900,[make("a","KR",{category:"게임",durationSeconds:90})]);
  const c=cohort(now,[make("a","KR",{scope:"category:10",category:"게임",durationSeconds:90}),make("a","KR",{category:"게임",durationSeconds:90}),make("b","KR",{category:"게임",durationSeconds:90})]);
  const r=buildOpportunityRadar(c,p,{},options);
  const m=r.movements.find(m=>m.region==="KR"&&m.category==="게임"&&m.durationBand==="under-3m");
  assert.equal(m.count,2);assert.equal(m.previousCount,1);assert.equal(m.delta,1);
  assert.ok(r.movements.every(m=>m.durationBand!=="shorts"));
});
test("enrichment is at most 24 distinct IDs, balanced by region, only measured growth",()=>{
  const c=cohort(now,REGIONS.flatMap(region=>Array.from({length:20},(_,i)=>make(`${region}-${i}`,region,{rank:i+1,scope:"all",momentum:100-i}))));
  const ids=selectEnrichmentIds(c);
  assert.equal(ids.length,24);
  assert.equal(new Set(ids).size,24);
  for (const region of REGIONS) assert.equal(ids.filter(id=>id.startsWith(region)).length,8);
});
test("a video already observed in Korea does not become a foreign lead merely because it exits current KR sample",()=>{
  const prior=cohort(now-900,[make("already","KR")]);
  const latest=cohort(now,[make("already","US")]);
  assert.equal(buildOpportunityRadar(latest,prior,{},options).overseas.some(x=>x.id==="already"),false);
});
