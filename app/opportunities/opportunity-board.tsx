"use client";
import {useEffect,useState} from "react";
import {ArrowUpRight,ChevronRight,RefreshCw,TrendingUp,ImageIcon} from "lucide-react";
import {Tabs,TabsContent,TabsList,TabsTrigger} from "@/components/ui/tabs";
import {DISCOVERY_SECTIONS,discoverySection,RADAR_HOME_TABS,type DiscoverySection} from "@/lib/discovery-sections";
import {filterDiscoveryVideos,RAW_CATEGORY_OPTIONS,type DurationFilter,type RawDiscoveryResponse,type RawDiscoveryVideo,type RawRegion} from "@/lib/discovery-raw";
import {themes} from "@/app/trend-data";
import {SiteFooter} from "@/components/site-footer";
import "./opportunities.css";

const labels:Record<RawRegion,string>={KR:"한국",US:"미국",JP:"일본"};
const formatCount=(n:number|null)=>n===null?"미공개":new Intl.NumberFormat("ko-KR").format(n);
const dateTime=(value:string|null)=>value===null?"—":new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}).format(new Date(value));
const categoryName=(id:string|null)=>RAW_CATEGORY_OPTIONS.find(c=>c[0]===id)?.[1]??(id?"카테고리 "+id:"미확인");
const durationText=(n:number|null)=>n===null?"미확인":Math.floor(n/60)+"분 "+Math.floor(n%60)+"초";
const OPTIONS:readonly RawRegion[]=["KR","US","JP"];
const durationOptions:[DurationFilter,string][]=[["all","전체 길이"],["under-3m","3분 이하"],["over-3m","3분 초과"],["unknown","미확인"]];

function VideoList({videos,small}:{videos:RawDiscoveryVideo[];small:boolean}){
 return <div className="opp-results" role="table" aria-label="YouTube 인기 영상 원본 데이터">
  <div className={"opp-table-head opp-raw-row"+(small?" opp-raw-small":"")} role="row">
   <span role="columnheader">영상</span><span role="columnheader">공개 시각 (KST)</span><span role="columnheader">공개 조회수</span><span role="columnheader">영상 길이</span>{small&&<span role="columnheader">공개 구독자</span>}
  </div>
  {videos.map(v=><div className={"opp-result-row opp-raw-row"+(small?" opp-raw-small":"")} role="row" key={v.id}>
   <div role="cell" className="opp-video">
    {v.thumbnail?<img src={v.thumbnail} alt="" loading="lazy" className="opp-thumb"/>:<div className="opp-thumb placeholder"><ImageIcon aria-hidden="true"/><span>이미지 없음</span></div>}
    <div className="opp-video-text"><h3><a href={"https://www.youtube.com/watch?v="+v.id} target="_blank" rel="noreferrer">{v.title}<ArrowUpRight aria-hidden="true"/></a></h3><p>{v.channel??"채널 미확인"} · {categoryName(v.categoryId)}</p></div>
   </div>
   <div role="cell" data-label="공개 시각 (KST)" className="opp-number">{dateTime(v.publishedAt)}</div>
   <div role="cell" data-label="공개 조회수" className="opp-number"><strong>{formatCount(v.views)}</strong></div>
   <div role="cell" data-label="영상 길이" className="opp-number">{durationText(v.durationSeconds)}</div>
   {small&&<div role="cell" data-label="공개 구독자" className="opp-number"><strong>{formatCount(v.subscriberCount)}명</strong></div>}
  </div>)}
 </div>;
}

export function OpportunityBoard({initialSection}:{initialSection:DiscoverySection}){
 const [section,setSection]=useState(initialSection),[region,setRegion]=useState<RawRegion>(initialSection==="overseas"?"US":"KR");
 const [theme,setTheme]=useState("neon"),[category,setCategory]=useState(""),[duration,setDuration]=useState<DurationFilter>("all"),[revision,setRevision]=useState(0);
 const [result,setResult]=useState<{key:string;data?:RawDiscoveryResponse;error?:string}|null>(null);
 const currentRegion=section==="overseas"&&region==="KR"?"US":region;
 const small=section==="small";
 const selectedCategory=section==="categories"?category:"";
 const params=new URLSearchParams({region:currentRegion});
 if(selectedCategory)params.set("category",selectedCategory);
 if(small)params.set("small","1");
 const path="/api/youtube/discovery?"+params.toString();
 const requestKey=path+"|"+revision;
 useEffect(()=>{const stored=window.localStorage.getItem("yt-trend-theme");if(stored&&themes.some(t=>t.id===stored))window.setTimeout(()=>setTheme(stored),0);},[]);
 useEffect(()=>{
  const controller=new AbortController();
  void (async()=>{try{
   const response=await fetch(path,{signal:controller.signal});
   if(!response.ok)throw new Error("원본 데이터를 가져오지 못했습니다.");
   const data=await response.json() as RawDiscoveryResponse;
   if(data.source!=="youtube_data_api"||data.region!==currentRegion||!Array.isArray(data.videos)||!Number.isFinite(Date.parse(data.capturedAt)))throw new Error("데이터 응답을 확인할 수 없습니다.");
   if(!controller.signal.aborted)setResult({key:requestKey,data});
  }catch(error){if(!controller.signal.aborted)setResult({key:requestKey,error:error instanceof Error?error.message:"연결 오류"});}})();
  return()=>controller.abort();
 },[path,currentRegion,requestKey]);
 const state=result?.key===requestKey?result:null;
 const data=state?.data;
 const rows=data?filterDiscoveryVideos(data.videos,section,duration,Date.parse(data.capturedAt)):[];
 const selected=DISCOVERY_SECTIONS.find(s=>s.id===section)!;
 const chooseSection=(s:string)=>{const next=discoverySection(s);if(next==="overseas"&&region==="KR")setRegion("US");setSection(next)};
 const refresh=()=>setRevision(n=>n+1);
 return <div className="trend-app opp-app" data-theme={theme}>
  <header className="opp-header">
   {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
   <a href="/" className="opp-brand" aria-label="PulseTube Radar 홈"><span className="brand-mark"><TrendingUp aria-hidden="true"/></span><span>PulseTube <b>Radar</b></span></a>
   <nav className="opp-global-nav" aria-label="서비스 메뉴">
    {RADAR_HOME_TABS.map(t=><a key={t.id} href={t.id==="home"?"/":"/?tab="+t.id}>{t.label}</a>)}<span aria-current="page">콘텐츠 탐색</span>
   </nav>
   <button className="opp-mode" type="button" onClick={refresh}><RefreshCw aria-hidden="true" size={14}/> 다시 확인</button>
  </header>
  <main className="opp-main">
   <div className="opp-breadcrumb">Radar <ChevronRight aria-hidden="true"/> 콘텐츠 탐색</div>
   <div className="opp-title-row"><div><h1>콘텐츠 기회 탐색</h1><p>한국·미국·일본의 YouTube 인기 영상에서 콘텐츠 소재를 찾으세요.</p></div><div className="opp-source-status"><span>원본 조회 기준 (KST)</span><b>{dateTime(data?.capturedAt??null)}</b></div></div>
   <div className="opp-status-line"><span><i className={data?"ok":""}/><strong>{data?"YouTube Data API 원본":state?.error?"연결 오류":"데이터 연결 확인 중"}</strong></span><span>조회 국가 <b>{labels[currentRegion]}</b></span><span>원본 목록 <b>{data?data.videos.length+"개":"—"}</b></span></div>
   <Tabs value={section} onValueChange={chooseSection} className="opp-workspace">
    <div className="opp-toolbar">
     <TabsList variant="line" className="opp-tabs" aria-label="콘텐츠 탐색 유형">{DISCOVERY_SECTIONS.map(t=><TabsTrigger key={t.id} value={t.id}>{t.label}{t.id===section&&data&&<small>{rows.length}</small>}</TabsTrigger>)}</TabsList>
     <div className="opp-filters" role="group" aria-label="인기 영상 국가">{OPTIONS.filter(r=>section!=="overseas"||r!=="KR").map(r=><button key={r} type="button" aria-pressed={currentRegion===r} onClick={()=>setRegion(r)}>{labels[r]}</button>)}</div>
    </div>
    {DISCOVERY_SECTIONS.map(t=><TabsContent key={t.id} value={t.id}>
     <div className="opp-section-heading"><div><h2>{selected.title}</h2><p>{selected.description}</p></div>{data&&<div className="opp-section-count"><strong>{rows.length}개 영상</strong><span>기준 {data.videos.length}개</span></div>}</div>
     {section==="categories"&&<div className="opp-raw-controls"><label>카테고리 <select value={category} onChange={e=>setCategory(e.target.value)}><option value="">전체 분야</option>{RAW_CATEGORY_OPTIONS.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label><label>영상 길이 <select value={duration} onChange={e=>setDuration(e.target.value as DurationFilter)}>{durationOptions.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label></div>}
     {!state?<div className="opp-empty" role="status"><strong>원본 데이터를 불러오는 중입니다.</strong><p>YouTube 인기 목록을 확인하고 있어요.</p></div>:state.error?<div className="opp-empty" role="status"><strong>데이터를 불러오지 못했습니다.</strong><p>{state.error}</p><button type="button" className="opp-mode" onClick={refresh}>다시 확인</button></div>:rows.length?<VideoList videos={rows} small={small}/>:<div className="opp-empty"><strong>현재 조건에 해당하는 영상이 없습니다.</strong><p>{small?"구독자 수가 공개되어 있고 5만 이하인 채널만 표시합니다.":"다른 국가나 필터를 선택해 보세요."}</p></div>}
     {small&&data&&<p className="opp-method-note">구독자 조회 기준: {dateTime(data.subscriberCapturedAt)} KST · YouTube가 제공한 공개 구독자 수만 사용하며, 미공개 수치는 추정하지 않습니다.</p>}
    </TabsContent>)}
   </Tabs>
   <details className="opp-limits"><summary>데이터 기준과 한계</summary><p>YouTube 국가별 인기 차트에서 반환한 영상을 그대로 사용합니다. 전체 영상 검색이나 조회수 성장 예측이 아니며, 조회수는 해당 영상의 전체 공개 통계입니다. 영상 길이 필터는 공식 Shorts 분류가 아닙니다. API 요청을 줄이기 위해 조회 결과를 최대 1시간 캐시하며 기준 시각을 표시합니다.</p></details>
  </main>
  <SiteFooter status="YouTube Data API v3 · 원본 인기 목록"/>
 </div>;
}
