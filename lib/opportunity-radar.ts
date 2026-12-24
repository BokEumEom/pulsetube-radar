/** Opportunity Radar uses bounded, synchronous cohorts and never extrapolates
 * an observed chart absence into actual audience demand or future growth. */
export const REGIONS = ["KR", "JP", "US"] as const;
export const SCOPES = ["all", "category:10", "category:20", "category:24", "category:25", "category:17", "category:1", "category:28", "category:23"] as const;
export type Region = typeof REGIONS[number];
export type OpportunityObservation = {
  id: string; region: Region; scope: string; title: string; channel: string;
  rank: number; views: number; velocity: number; acceleration: number;
  sampleCount: number; momentum: number; breakout: string;
  category: string; durationSeconds: number; publishedAt: number | null;
};
export type OpportunityCohort = {
  bucket: number; capturedAt: number;
  scopes: { region: Region; scope: string; itemCount: number }[];
  rows: OpportunityObservation[];
};
type Options = {now: number; intervalSeconds: number; maxAgeSeconds: number};
export type SubscriberCounts = Record<string, number | null>;
type Idea = OpportunityObservation & {regions: Region[]};
type Overseas = Idea & {kind: "foreign-only" | "observed-before-kr"; foreignRegions: Region[]; observedGapSeconds: number | null};
type Band = "under-3m" | "over-3m" | "unknown";
type Movement = {region: Region; category: string; durationBand: Band; count: number; previousCount: number; delta: number};
export type OpportunityResult = {
  status: "ready" | "waiting" | "stale";
  capturedAt: number | null; previousCapturedAt: number | null;
  intervalSeconds: number; coverage: number; uniqueVideos: number;
  enrichmentCandidates: number; enrichmentKnown: number;
  ideas: Idea[]; smallChannels: (Idea & { subscriberCount: number })[];
  overseas: Overseas[]; movements: Movement[];
};
const scopeKeys = new Set(REGIONS.flatMap(region=>SCOPES.map(scope=>`${region}:${scope}`)));
const key = (r: {region:Region;scope:string}) => `${r.region}:${r.scope}`;
export function validateCohort(c: OpportunityCohort | null): c is OpportunityCohort {
  if (!c || !Number.isFinite(c.capturedAt) || c.scopes.length !== 27) return false;
  const expected = new Map<string,number>();
  for (const scope of c.scopes) {
    const k=key(scope);
    if (!scopeKeys.has(k) || expected.has(k) || !Number.isInteger(scope.itemCount) || scope.itemCount<1 || scope.itemCount>25) return false;
    expected.set(k, scope.itemCount);
  }
  const counts = new Map<string,number>();
  const members = new Set<string>();
  for (const row of c.rows) {
    const k=key(row), member=`${k}:${row.id}`;
    if (!expected.has(k) || !row.id || members.has(member)) return false;
    members.add(member); counts.set(k,(counts.get(k)??0)+1);
  }
  return [...expected].every(([k,n])=>counts.get(k)===n);
}
const qualifies = (v: OpportunityObservation) =>
  v.sampleCount>=3 && v.velocity>0 && v.acceleration>0 && (v.breakout==="EARLY" || v.breakout==="BREAKOUT");
const signalWeight=(v:OpportunityObservation)=>v.breakout==="EARLY"?2:v.breakout==="BREAKOUT"?1:0;
const bySignal=(a:OpportunityObservation,b:OpportunityObservation)=>signalWeight(b)-signalWeight(a)||b.momentum-a.momentum||b.velocity-a.velocity||a.rank-b.rank||a.id.localeCompare(b.id);

/** Same video may be in 'all' and category scopes; one per region. Keep the
 * best measured signal, never add duplicate views or rank across scopes. */
function uniqueRegionRows(c:OpportunityCohort) {
  const result = new Map<string,OpportunityObservation>();
  for (const r of c.rows) {
    const k=`${r.region}:${r.id}`, before=result.get(k);
    if (!before || bySignal(r,before)<0 || (bySignal(r,before)===0 && r.scope==="all")) result.set(k,r);
  }
  return [...result.values()];
}
function uniqueIdeas(rows:OpportunityObservation[]):Idea[] {
  const allById=new Map<string,Region[]>();
  for (const r of rows) allById.set(r.id,[...(allById.get(r.id)??[]),r.region]);
  const output = new Map<string,Idea>();
  for (const r of rows.filter(qualifies).sort(bySignal)) {
    if(!output.has(r.id)) output.set(r.id,{...r,regions:REGIONS.filter(x=>allById.get(r.id)?.includes(x))});
  }
  return [...output.values()];
}
const MAX_ENRICH=24;
export const SMALL_CHANNEL_MAX=50_000;
export function selectEnrichmentIds(c:OpportunityCohort):string[] {
  if(!validateCohort(c))return [];
  const rows=uniqueRegionRows(c).filter(qualifies);
  const lists=REGIONS.map(region=>rows.filter(r=>r.region===region).sort(bySignal));
  const selected=new Set<string>();
  for(let i=0;i<Math.max(...lists.map(list=>list.length))&&selected.size<MAX_ENRICH;i++){
    for(const list of lists){if(list[i])selected.add(list[i].id);if(selected.size>=MAX_ENRICH)break;}
  }
  return [...selected];
}
function band(durationSeconds:number):Band {
  return durationSeconds>0?durationSeconds<=180?"under-3m":"over-3m":"unknown";
}
function movements(current:OpportunityObservation[],previous:OpportunityObservation[]):Movement[] {
  const makeCounts=(arr:OpportunityObservation[])=>{
    const m=new Map<string,Omit<Movement,"previousCount"|"delta">>();
    for(const r of arr){const durationBand=band(r.durationSeconds),k=JSON.stringify([r.region,r.category,durationBand]);
      const existing=m.get(k);m.set(k,{region:r.region,category:r.category,durationBand,count:(existing?.count??0)+1});}
    return m;
  };
  const cur=makeCounts(current),old=makeCounts(previous),keys=new Set([...cur.keys(),...old.keys()]);
  return [...keys].map(k=>{const a=cur.get(k),b=old.get(k),count=a?.count??0,previousCount=b?.count??0;
    return {...(a??b)!,count,previousCount,delta:count-previousCount};})
    .filter(m=>m.delta!==0).sort((a,b)=>b.delta-a.delta||b.count-a.count||a.category.localeCompare(b.category));
}
export function buildOpportunityRadar(latest:OpportunityCohort|null, previous:OpportunityCohort|null, subscriberCounts:SubscriberCounts, options:Options):OpportunityResult {
  const initial:OpportunityResult={status:"waiting",capturedAt:null,previousCapturedAt:null,intervalSeconds:options.intervalSeconds,coverage:0,uniqueVideos:0,enrichmentCandidates:0,enrichmentKnown:0,ideas:[],smallChannels:[],overseas:[],movements:[]};
  if(!validateCohort(latest))return initial;
  if(latest.capturedAt>options.now+60||options.now-latest.capturedAt>options.maxAgeSeconds)return {...initial,status:"stale",capturedAt:latest.capturedAt,coverage:27};
  const comparable=validateCohort(previous)&&latest.capturedAt-previous.capturedAt>0&&Math.abs(latest.capturedAt-previous.capturedAt-options.intervalSeconds)<=60;
  const current=uniqueRegionRows(latest);
  const prior=comparable?uniqueRegionRows(previous):[];
  const currentKr=new Set(current.filter(x=>x.region==="KR").map(x=>x.id));
  const priorKr=new Set(prior.filter(x=>x.region==="KR").map(x=>x.id));
  const ideas=uniqueIdeas(current);
  const enrichIds=selectEnrichmentIds(latest);
  const known=new Set(enrichIds.filter(id=>Number.isFinite(subscriberCounts[id])&&(subscriberCounts[id]??-1)>=0));
  const smallChannels=ideas.filter(x=>known.has(x.id)&&(subscriberCounts[x.id]??Infinity)<=SMALL_CHANNEL_MAX).map(x=>({...x,subscriberCount:subscriberCounts[x.id]!}));
  const overseas:Overseas[]=[];
  const foreign=current.filter(x=>x.region!=="KR");
  const priorForeign=prior.filter(x=>x.region!=="KR"&&qualifies(x));
  for(const idea of uniqueIdeas(foreign)) {
    const foreignRegions=REGIONS.filter(region=>region!=="KR"&&foreign.some(r=>r.id===idea.id&&r.region===region));
    if(!currentKr.has(idea.id)&&!priorKr.has(idea.id)) overseas.push({...idea,kind:"foreign-only",foreignRegions,observedGapSeconds:null});
    else if(comparable&&!priorKr.has(idea.id)&&priorForeign.some(r=>r.id===idea.id))
      overseas.push({...idea,kind:"observed-before-kr",foreignRegions:REGIONS.filter(region=>region!=="KR"&&priorForeign.some(r=>r.id===idea.id&&r.region===region)),observedGapSeconds:latest.capturedAt-previous.capturedAt});
  }
  // A video may stop accelerating overseas just as Korea notices it. Retain the observed event.
  if(comparable)for(const idea of uniqueIdeas(priorForeign)){
    if(currentKr.has(idea.id)&&!priorKr.has(idea.id)&&!overseas.some(x=>x.id===idea.id)){
      const foreignRegions=REGIONS.filter(region=>region!=="KR"&&priorForeign.some(r=>r.id===idea.id&&r.region===region));
      overseas.push({...idea,kind:"observed-before-kr",foreignRegions,observedGapSeconds:latest.capturedAt-previous.capturedAt});
    }
  }
  return {...initial,status:"ready",capturedAt:latest.capturedAt,previousCapturedAt:comparable?previous.capturedAt:null,coverage:27,uniqueVideos:new Set(current.map(r=>r.id)).size,enrichmentCandidates:enrichIds.length,enrichmentKnown:known.size,ideas:ideas.slice(0,12),smallChannels:smallChannels.slice(0,12),overseas:overseas.slice(0,16),movements:comparable?movements(current,prior).slice(0,30):[]};
}
