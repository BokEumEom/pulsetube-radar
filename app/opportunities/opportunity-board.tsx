"use client";
import { useEffect, useState } from "react";
import { ArrowUpRight, ChevronRight, RefreshCw, TrendingUp, ImageIcon } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { opportunityDemo } from "@/lib/opportunity-demo";
import type { OpportunityResult, Region } from "@/lib/opportunity-radar";
import { DISCOVERY_SECTIONS, discoverySection, RADAR_HOME_TABS, type DiscoverySection } from "@/lib/discovery-sections";
import { themes } from "@/app/trend-data";
import { SiteFooter } from "@/components/site-footer";
import "./opportunities.css";

const labels: Record<Region,string> = { KR:"한국", JP:"일본", US:"미국" };
const formatCount = (n: number) => new Intl.NumberFormat("ko-KR").format(n);
const time = (n: number|null) => n===null ? "—" : new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(n*1000));
const duration = (seconds: number) => seconds<=0?"길이 미확인":seconds<=180?"3분 이하 후보":"3분 초과";
const gap = (seconds:number) => seconds>=3600?`${(seconds/3600).toFixed(seconds%3600?1:0)}시간`:`${Math.round(seconds/60)}분`;
const bandText = (b:string) => b==="under-3m"?"3분 이하 후보":b==="over-3m"?"3분 초과":"길이 미확인";
type Idea = OpportunityResult["ideas"][number];
type Lead = OpportunityResult["overseas"][number];
type Small = OpportunityResult["smallChannels"][number];
type Movement = OpportunityResult["movements"][number];

function VideoCell({item,demo}:{item:Idea;demo:boolean}) {
  const valid = !demo && /^[A-Za-z0-9_-]{6,32}$/.test(item.id);
  return <div className="opp-video">
    {valid?<img src={`https://i.ytimg.com/vi/${item.id}/mqdefault.jpg`} alt="" loading="lazy" className="opp-thumb"/>:<div className="opp-thumb placeholder"><ImageIcon aria-hidden="true"/><span>{demo?"예시":"이미지 없음"}</span></div>}
    <div className="opp-video-text"><h3>{valid?<a href={`https://www.youtube.com/watch?v=${item.id}`} target="_blank" rel="noreferrer">{item.title}<ArrowUpRight aria-hidden="true"/></a>:item.title}</h3>
      <p>{item.channel} <span>·</span> {item.category} <span>·</span> {duration(item.durationSeconds)}</p>
    </div>
  </div>;
}
function CountryNames({regions}:{regions:Region[]}) {
  return <span className="opp-country-names">{regions.map(r=><span key={r}>{labels[r]}</span>)}</span>;
}
function EmptyState({title,body}:{title:string;body:string}) {
  return <div className="opp-empty"><strong>{title}</strong><p>{body}</p></div>;
}
function SectionHeading({title,description,count,extra}:{title:string;description:string;count:number;extra?:string}) {
  return <div className="opp-section-heading"><div><h2>{title}</h2><p>{description}</p></div><div className="opp-section-count"><strong>{formatCount(count)}개</strong>{extra&&<span>{extra}</span>}</div></div>;
}
function OverseasTable({items,demo}:{items:Lead[];demo:boolean}) {
  return <div className="opp-results" role="table" aria-label="해외 선행 관측">
    <div className="opp-table-head opp-overseas-row" role="row"><span role="columnheader">영상</span><span role="columnheader">해외 표본</span><span role="columnheader">한국 표본</span><span role="columnheader">수집 구간 차이</span></div>
    {items.map(item=><div key={item.id} className="opp-result-row opp-overseas-row" role="row">
      <div role="cell"><VideoCell item={item} demo={demo}/></div>
      <div role="cell" data-label="해외 표본"><CountryNames regions={item.foreignRegions}/></div>
      <div role="cell" data-label="한국 표본"><span className={item.kind==="observed-before-kr"?"opp-observed":"opp-secondary"}>{item.kind==="observed-before-kr"?"다음 구간 관측":"현재 표본 미관측"}</span></div>
      <div role="cell" data-label="수집 구간 차이" className="opp-number">{item.observedGapSeconds===null?<span className="opp-secondary">—</span>:<strong>{gap(item.observedGapSeconds)}</strong>}</div>
    </div>)}
  </div>;
}
function IdeasTable({items,demo,small=false}:{items:(Idea|Small)[];demo:boolean;small?:boolean}) {
  return <div className="opp-results" role="table" aria-label={small?"소규모 채널의 상승":"상승 소재"}>
    <div className={`opp-table-head ${small?"opp-small-row":"opp-idea-row"}`} role="row"><span role="columnheader">영상</span><span role="columnheader">관측 국가</span><span role="columnheader">시간당 조회 증가</span><span role="columnheader">관측 횟수</span>{small&&<span role="columnheader">공개 구독자</span>}</div>
    {items.map(item=><div className={`opp-result-row ${small?"opp-small-row":"opp-idea-row"}`} key={item.id} role="row">
      <div role="cell"><VideoCell item={item} demo={demo}/><span className="opp-signal">{item.breakout==="EARLY"?"초기 신호":"급상승 관측"}</span></div>
      <div role="cell" data-label="관측 국가"><CountryNames regions={item.regions}/></div>
      <div role="cell" data-label="시간당 조회 증가" className="opp-number positive"><strong>+{formatCount(item.velocity)}</strong><small>/시간</small></div>
      <div role="cell" data-label="관측 횟수" className="opp-number">{item.sampleCount}회</div>
      {small&&<div role="cell" data-label="공개 구독자" className="opp-number">{"subscriberCount" in item?formatCount(item.subscriberCount)+"명":"—"}</div>}
    </div>)}
  </div>;
}
function MovementTable({items}:{items:Movement[]}) {
  const maximum=Math.max(1,...items.flatMap(m=>[m.count,m.previousCount]));
  return <div className="opp-results" role="table" aria-label="카테고리별 관측 영상 수 변화">
    <div className="opp-table-head opp-category-row" role="row"><span role="columnheader">국가 / 카테고리</span><span role="columnheader">영상 길이</span><span role="columnheader">이전 → 현재</span><span role="columnheader">변화</span></div>
    {items.map(item=><div className="opp-result-row opp-category-row" role="row" key={`${item.region}:${item.category}:${item.durationBand}`}>
      <div role="cell" className="opp-category-name"><small>{labels[item.region]}</small><strong>{item.category}</strong></div>
      <div role="cell" data-label="영상 길이">{bandText(item.durationBand)}</div>
      <div role="cell" data-label="이전 → 현재" className="opp-compare"><span>{item.previousCount} → {item.count}</span><div className="opp-bar-group" aria-hidden="true"><i style={{width:`${item.previousCount/maximum*100}%`}}/><i style={{width:`${item.count/maximum*100}%`}}/></div></div>
      <div role="cell" data-label="변화" className={`opp-number ${item.delta>0?"positive":item.delta<0?"negative":""}`}><strong>{item.delta>0?"+":""}{item.delta}</strong></div>
    </div>)}
  </div>;
}
export function OpportunityBoard({initialDemo,initialSection}:{initialDemo:boolean;initialSection:DiscoverySection}) {
  const [demo,setDemo]=useState(initialDemo);
  const [section,setSection]=useState(initialSection);
  const [theme,setTheme]=useState("neon");
  const [live,setLive]=useState<OpportunityResult|null>(null);
  const [state,setState]=useState<"loading"|"ready"|"disabled"|"unavailable">("loading");
  const [reload,setReload]=useState(0);
  const [region,setRegion]=useState<"ALL"|Region>("ALL");
  useEffect(()=>{
    const stored=window.localStorage.getItem("yt-trend-theme");
    if(stored&&themes.some(t=>t.id===stored)) window.setTimeout(()=>setTheme(stored),0);
  },[]);
  useEffect(()=>{
    if(demo)return;
    const controller=new AbortController();
    const load=async()=>{
      try{
        const response=await fetch("/api/youtube/opportunities",{signal:controller.signal});
        if(response.status===403){setState("disabled");return;}
        if(!response.ok)throw new Error("data unavailable");
        const result=await response.json() as OpportunityResult;
        if(!["ready","waiting","stale"].includes(result.status))throw new Error("invalid status");
        setLive(result);setState("ready");
      }catch(e){if(!(e instanceof DOMException&&e.name==="AbortError"))setState("unavailable");}
    };
    void load();return()=>controller.abort();
  },[demo,reload]);
  const data=demo?opportunityDemo:live;
  const ready=data?.status==="ready";
  const visible=(item:Idea)=>region==="ALL"||item.regions.includes(region);
  const ideas=ready?data.ideas.filter(visible):[];
  const small=ready?data.smallChannels.filter(visible):[];
  const overseas=ready?data.overseas.filter(x=>region==="ALL"||region==="KR"||x.foreignRegions.includes(region)):[];
  const movement=ready?data.movements.filter(x=>region==="ALL"||x.region===region):[];
  const count={overseas:overseas.length,ideas:ideas.length,small:small.length,categories:movement.length};
  function toggleMode(){setState("loading");setLive(null);setDemo(!demo);}
  function retry(){setState("loading");setLive(null);setReload(x=>x+1);}
  const statusTitle=state==="disabled"?"운영 분석 승인 확인 필요":state==="loading"?"데이터 연결 확인 중":state==="unavailable"?"운영 데이터 연결 안 됨":data?.status==="stale"?"완전 수집 데이터가 오래되었습니다":ready?"완전한 27개 범위 기준":"비교 수집 준비 중";
  return <div className="trend-app opp-app" data-theme={theme}>
    {/* Full navigation preserves the ad-free boundary of the research page. */}
    <header className="opp-header">
      {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
      <a href="/" className="opp-brand" aria-label="PulseTube Radar 홈"><span className="brand-mark"><TrendingUp aria-hidden="true"/></span><span>PulseTube <b>Radar</b></span></a>
      <nav className="opp-global-nav" aria-label="서비스 메뉴">
        {/* Full-navigation anchors intentionally isolate this ad-free page. */}
        {RADAR_HOME_TABS.map(t=><a key={t.id} href={t.id==="home"?"/":`/?tab=${t.id}`}>{t.label}</a>)}
        <span aria-current="page">콘텐츠 탐색</span>
      </nav>
      <button onClick={toggleMode} className="opp-mode">{demo?"실데이터 상태 보기":"가상 데이터 보기"}</button>
    </header>
    <main className="opp-main">
      <div className="opp-breadcrumb">Radar <ChevronRight aria-hidden="true"/> 콘텐츠 탐색</div>
      <div className="opp-title-row"><div><h1>콘텐츠 기회 탐색</h1><p>한국·일본·미국 인기 표본을 비교해 참고할 콘텐츠를 찾습니다.</p></div><div className="opp-source-status"><span>{demo?"시연 기준":"마지막 완전 수집"}</span><b>{time(data?.capturedAt??null)}</b></div></div>
      <div className="opp-status-line"><span><i className={ready?"ok":""}/><strong>{demo?"가상 데이터":ready?"완전 수집":"검증 대기"}</strong></span><span>관측 범위 <b>{data?.coverage??0}/27</b></span><span>수집 간격 <b>{data?gap(data.intervalSeconds):"—"}</b></span></div>
      {demo?<div className="opp-notice demo" role="status"><strong>가상 데이터 · 기능 시연 전용</strong><span>영상 제목·채널·수치는 예시이며 실제 유튜브 트렌드가 아닙니다.</span></div>:<div className="opp-notice" role="status"><strong>{statusTitle}</strong><span>{ready?"YouTube Data API · Radar 자체 계산. 기준 시각을 확인하세요.":"새 파생 분석은 YouTube 승인 및 운영 검증 후 활성화됩니다. 미확인 수치는 표시하지 않습니다."}</span><button onClick={retry}><RefreshCw aria-hidden="true"/> 다시 확인</button></div>}
      <Tabs value={section} onValueChange={value=>setSection(discoverySection(value))} className="opp-workspace">
        <div className="opp-toolbar">
          <TabsList variant="line" className="opp-tabs" aria-label="콘텐츠 탐색 유형">{DISCOVERY_SECTIONS.map(t=><TabsTrigger value={t.id} key={t.id}>{t.label}{ready&&<small aria-hidden="true">{count[t.id]}</small>}</TabsTrigger>)}</TabsList>
          <div className="opp-filters" aria-label="국가별 필터">{(["ALL","KR","JP","US"] as const).map(r=><button key={r} aria-pressed={region===r} onClick={()=>setRegion(r)}>{r==="ALL"?"전체":labels[r]}</button>)}</div>
        </div>
        <TabsContent value="overseas">
          <SectionHeading title={DISCOVERY_SECTIONS[0].title} description={DISCOVERY_SECTIONS[0].description} count={overseas.length}/>
          {overseas.length?<OverseasTable items={overseas} demo={demo}/>:<EmptyState title="검증 가능한 해외 신호 대기" body="동일한 27개 범위의 완전 수집과 측정 신호가 있어야 합니다."/>}
          <p className="opp-method-note">표본에 없는 영상이 국내 전체에서 인기가 없다는 뜻은 아닙니다. 수집 구간의 차이는 최초 발생 시각이 아닙니다.</p>
        </TabsContent>
        <TabsContent value="ideas">
          <SectionHeading title={DISCOVERY_SECTIONS[1].title} description={DISCOVERY_SECTIONS[1].description} count={ideas.length}/>
          {ideas.length?<IdeasTable items={ideas} demo={demo}/>:<EmptyState title="측정된 소재 후보 대기" body="누적 조회수만으로 급상승을 판단하지 않습니다."/>}
          <p className="opp-method-note">제목을 복제하는 대신 소재를 참고하세요. 조회 증가는 영상의 전체 공개 조회수 기준입니다.</p>
        </TabsContent>
        <TabsContent value="small">
          <SectionHeading title={DISCOVERY_SECTIONS[2].title} description={DISCOVERY_SECTIONS[2].description} count={small.length} extra={ready?`${data.enrichmentKnown}/${data.enrichmentCandidates}개 후보 확인`:undefined}/>
          {small.length?<IdeasTable items={small} demo={demo} small/>:<EmptyState title="소규모 채널 확인 대기" body="채널명이나 조회수만으로 규모를 추정하지 않습니다."/>}
          <p className="opp-method-note">구독자 수는 API가 제공한 반올림 수치이며 비공개·누락된 값은 제외합니다.</p>
        </TabsContent>
        <TabsContent value="categories">
          <SectionHeading title={DISCOVERY_SECTIONS[3].title} description={DISCOVERY_SECTIONS[3].description} count={movement.length}/>
          {movement.length?<MovementTable items={movement}/>:<EmptyState title="인접 구간 비교 대기" body="이전 및 현재 구간 모두 완전하고 수집 간격이 일치해야 합니다."/>}
          <p className="opp-method-note">조회수 점유율이 아닌 중복 제거한 관측 영상 수입니다. 3분 이하 후보는 공식 Shorts 분류와 다릅니다.</p>
        </TabsContent>
      </Tabs>
      <details className="opp-limits"><summary>관측 방법과 한계</summary><p>국가별 YouTube 인기 목록 표본만 사용하며 전체 유튜브를 검색하는 서비스가 아닙니다. 조회수 변화는 영상 전체 공개 통계이며 해당 국가 시청자 수가 아닙니다. 영상 길이 기준은 공식 Shorts 여부를 보장하지 않습니다. 동일 영상을 범위별로 중복 집계하지 않습니다. {demo?"현재는 가상 시연 데이터만 표시합니다.":"실데이터 분석은 정책 승인과 비용 검증을 전제로 합니다."}</p></details>
    </main>
    <SiteFooter status={demo?"가상 데이터 · 실제 영상 아님":"YouTube Data API v3 · 별도 분석 정책 적용 필요"}/>
  </div>;
}
