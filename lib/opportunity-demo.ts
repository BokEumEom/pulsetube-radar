import {buildOpportunityRadar,REGIONS,SCOPES,type OpportunityCohort,type OpportunityObservation,type Region} from "./opportunity-radar";
const capturedAt=Date.parse("2026-12-24T09:00:00Z")/1000;
const v=(id:string,region:Region,title:string,channel:string,category:string,overrides:Partial<OpportunityObservation>={}):OpportunityObservation=>({
  id:`demo_${id}`,region,scope:"all",title:`가상 실험: ${title}`,channel:`가상 채널 ${channel}`,category,rank:3,
  views:32000,velocity:5800,acceleration:700,sampleCount:4,momentum:88,breakout:"EARLY",durationSeconds:70,publishedAt:capturedAt-10800,...overrides,
});
function cohort(at:number,rows:OpportunityObservation[]):OpportunityCohort{
  const all=REGIONS.flatMap(region=>SCOPES.map(scope=>({region,scope})));
  const list=[...rows];
  for(const {region,scope} of all){
    if(!list.some(x=>x.region===region&&x.scope===scope))list.push(v(`background_${region}_${scope}`,region,"비교 표본","표본","기타",{scope,breakout:"NONE",velocity:0,acceleration:0,sampleCount:1,momentum:0,durationSeconds:240}));
  }
  return {bucket:Math.floor(at/900),capturedAt:at,rows:list,scopes:all.map(s=>({...s,itemCount:list.filter(r=>r.region===s.region&&r.scope===s.scope).length}))};
}
const before=cohort(capturedAt-900,[
  v("first","JP","10초 정리","노트","노하우·스타일",{rank:2,momentum:89}),
  v("small","KR","생활 속 관찰 기록","하루","인물·블로그",{momentum:86}),
  v("game","US","미니 게임 도전","픽셀","게임",{durationSeconds:360,momentum:82}),
]);
const latest=cohort(capturedAt,[
  v("first","KR","10초 정리","노트","노하우·스타일",{rank:5,momentum:90}),
  v("first","JP","10초 정리","노트","노하우·스타일",{rank:1,momentum:96,velocity:6700}),
  v("tiny","US","한 장으로 설명","프레임","교육",{rank:4,momentum:95,velocity:8200,acceleration:1150,scope:"category:28"}),
  v("tiny","US","한 장으로 설명","프레임","교육",{rank:8,momentum:93,velocity:8200,acceleration:1150}),
  v("small","KR","생활 속 관찰 기록","하루","인물·블로그",{rank:2,momentum:93,velocity:4400}),
  v("new","JP","미니어처 만들기","미니","노하우·스타일",{rank:3,momentum:87,velocity:4900}),
  v("game","US","미니 게임 도전","픽셀","게임",{durationSeconds:360,momentum:85}),
  v("game2","US","오늘의 퍼즐","큐브","게임",{durationSeconds:420,momentum:83}),
  v("tech","KR","한눈에 보는 기술","연구","과학기술",{rank:6,durationSeconds:240,momentum:82}),
]);
export const opportunityDemo=buildOpportunityRadar(latest,before,{demo_first:12000,demo_tiny:3400,demo_small:8600,demo_game:120000,demo_new:42000,demo_game2:null,demo_tech:72000},{now:capturedAt,intervalSeconds:900,maxAgeSeconds:1050});
