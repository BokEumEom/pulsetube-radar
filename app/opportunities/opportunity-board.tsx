"use client";
import { useEffect, useState } from "react";
import { ArrowLeft, ArrowUpRight, BarChart3, Clock3, Compass, Globe2, Lightbulb, Radio, RefreshCw, Users } from "lucide-react";
import { opportunityDemo } from "@/lib/opportunity-demo";
import type { OpportunityResult, Region } from "@/lib/opportunity-radar";
import { SiteFooter } from "@/components/site-footer";
import "./opportunities.css";

const labels:Record<Region,string>={KR:"한국",JP:"일본",US:"미국"};
const regionEmoji:Record<Region,string>={KR:"🇰🇷",JP:"🇯🇵",US:"🇺🇸"};
const formatCount=(n:number)=>new Intl.NumberFormat("ko-KR").format(n);
const time=(n:number|null)=>n===null?"—":new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(n*1000));
const duration=(seconds:number)=>seconds<=0?"길이 미확인":seconds<=180?"3분 이하 후보":"3분 초과";
const gap=(seconds:number)=>seconds>=3600?`${(seconds/3600).toFixed(seconds%3600?1:0)}시간`:`${Math.round(seconds/60)}분`;
type Idea=OpportunityResult["ideas"][number];
function Example({item,demo,detail}:{item:Idea;demo:boolean;detail?:string}){
  const href=!demo&&/^[A-Za-z0-9_-]{6,32}$/.test(item.id)?`https://www.youtube.com/watch?v=${item.id}`:null;
  return <article className="opp-example">
    <div className="opp-example-top"><span className="opp-tag">{item.breakout==="EARLY"?"초기 신호":"급상승 관측"}</span><span>{item.regions.map(r=>regionEmoji[r]).join(" ")} · {duration(item.durationSeconds)}</span></div>
    <h3>{href?<a href={href} target="_blank" rel="noreferrer">{item.title}<ArrowUpRight aria-hidden="true"/></a>:item.title}</h3>
    <p>{item.channel} · {item.category}</p>
    <div className="opp-example-metrics"><div><small>시간당 조회 증가</small><strong>{formatCount(item.velocity)}</strong></div><div><small>관측 횟수</small><strong>{item.sampleCount}회</strong></div></div>
    {detail&&<div className="opp-example-detail">{detail}</div>}
  </article>;
}
const bandText=(b:string)=>b==="under-3m"?"3분 이하 후보":b==="over-3m"?"3분 초과":"길이 미확인";
const empty=(title:string,body:string)=><div className="opp-empty"><Radio aria-hidden="true"/><strong>{title}</strong><p>{body}</p></div>;
export function OpportunityBoard({initialDemo}:{initialDemo:boolean}){
  const [demo,setDemo]=useState(initialDemo);
  const [live,setLive]=useState<OpportunityResult|null>(null);
  const [state,setState]=useState<"loading"|"ready"|"disabled"|"unavailable">("loading");
  const [reload,setReload]=useState(0);
  const [region,setRegion]=useState<"ALL"|Region>("ALL");
  useEffect(()=>{
    if(demo)return;
    const controller=new AbortController();
    const load=async()=>{
      try{
        const res=await fetch("/api/youtube/opportunities",{signal:controller.signal});
        if(res.status===403){setState("disabled");return;}
        if(!res.ok)throw new Error("data unavailable");
        const result=await res.json() as OpportunityResult;
        if(!["ready","waiting","stale"].includes(result.status))throw new Error("invalid status");
        setLive(result);setState("ready");
      }catch(e){if(!(e instanceof DOMException&&e.name==="AbortError"))setState("unavailable");}
    };
    void load();
    return()=>controller.abort();
  },[demo,reload]);
  const data=demo?opportunityDemo:live;
  const ready=data?.status==="ready";
  const visible=(item:Idea)=>region==="ALL"||item.regions.includes(region);
  const ideas=ready?data.ideas.filter(visible):[];
  const small=ready?data.smallChannels.filter(visible):[];
  const overseas=ready?data.overseas.filter(x=>region==="ALL"||region==="KR"||x.foreignRegions.includes(region)):[];
  const movement=ready?data.movements.filter(x=>region==="ALL"||x.region===region):[];
  function toggleMode(){setState("loading");setLive(null);setDemo(!demo);}
  function retry(){setState("loading");setLive(null);setReload(x=>x+1);}
  return <div className="trend-app opp-app" data-theme="neon">
    {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- Full navigation isolates the ad-free board from the home ad script. */}
    <header className="opp-header"><a href="/" className="opp-home"><ArrowLeft aria-hidden="true"/> Radar 홈</a><span className="opp-brand"><Compass aria-hidden="true"/> PULSETUBE / OPPORTUNITIES</span><button onClick={toggleMode} className="opp-mode">{demo?"실데이터 상태 보기":"가상 데이터 보기"}</button></header>
    <main className="opp-main">
      <section className="opp-hero"><div><span className="opp-kicker">CREATOR OPPORTUNITY RADAR</span><h1>무엇을 만들지,<br/><em>신호부터 확인하세요.</em></h1><p>한·미·일에서 포착한 상승 영상과 비교 표본을 모아 콘텐츠 기회를 탐색합니다. 실제 성과나 국내 흥행을 보장하지 않습니다.</p></div>
        <div className="opp-summary"><div><span>실험 방식</span><b>{demo?"가상 데이터":ready?"동일 수집 구간":"검증 대기"}</b></div><div><span>관측 범위</span><b>{data?.coverage??0} / 27</b></div><div><span>수집 간격</span><b>{data?gap(data.intervalSeconds):"—"}</b></div><div><span>{demo?"가상 기준 시각":"마지막 완전 수집"}</span><b>{time(data?.capturedAt??null)}</b></div></div>
      </section>
      {demo?<div className="opp-notice demo" role="status"><strong>가상 데이터 · 기능 시연 전용</strong><span>모든 영상 제목·채널·수치가 제작된 예시이며 실제 유튜브 트렌드가 아닙니다.</span></div>:
        <div className="opp-notice" role="status"><strong>{state==="disabled"?"운영 분석 승인 확인 필요":state==="loading"?"데이터 연결 확인 중":state==="unavailable"?"운영 데이터에 연결할 수 없음":data?.status==="stale"?"완전 수집 데이터가 오래되었습니다":ready?"완전한 27개 범위 기준":"완전한 비교 수집 준비 중"}</strong><span>{ready?"YouTube Data API · Radar 자체 계산 · 기준 시각을 확인하세요.":"새 파생 분석은 YouTube 승인 및 운영 검증 후 활성화됩니다. 미확인 수치는 표시하지 않습니다."}</span><button onClick={retry}><RefreshCw aria-hidden="true"/> 다시 확인</button></div>}
      <div className="opp-toolbar"><div><span className="opp-kicker">DISCOVERY WORKSPACE</span><h2>콘텐츠 기회 4가지</h2></div><div className="opp-filters" aria-label="국가별 필터">{(["ALL","KR","JP","US"] as const).map(r=><button key={r} aria-pressed={region===r} onClick={()=>setRegion(r)}>{r==="ALL"?"전체":labels[r]}</button>)}</div></div>
      <section className="opp-panel opp-primary">
        <div className="opp-panel-head"><span className="opp-icon"><Globe2/></span><div><span className="opp-kicker">01 / OVERSEAS LEAD</span><h2>해외 선행 관측</h2><p>같은 영상 ID가 해외와 국내 표본에 포착된 시점을 비교합니다.</p></div></div>
        {overseas.length?<div className="opp-overseas-grid">{overseas.map(o=><article className="opp-lead" key={o.id}>
          <div className="opp-lead-head"><span className="opp-tag">{o.kind==="observed-before-kr"?"해외 먼저 관측":"해외 관측 · 국내 표본 미관측"}</span><span>{o.foreignRegions.map(r=>regionEmoji[r]).join(" ")}</span></div>
          <h3>{!demo&&/^[A-Za-z0-9_-]{6,32}$/.test(o.id)?<a href={`https://www.youtube.com/watch?v=${o.id}`} target="_blank" rel="noreferrer">{o.title}<ArrowUpRight/></a>:o.title}</h3><p>{o.category} · {duration(o.durationSeconds)}</p>
          <div className="opp-timeline"><div><small>해외 표본</small><strong>{o.foreignRegions.map(r=>labels[r]).join(" · ")}</strong></div><i aria-hidden="true">→</i><div><small>한국 표본</small><strong>{o.kind==="observed-before-kr"?"다음 구간에 관측":"현재 표본 미관측"}</strong></div></div>
          <div className="opp-example-detail">{o.observedGapSeconds!==null?`확인된 수집 구간 차이 ${gap(o.observedGapSeconds)} · 최초 발생 시각 아님`:"국내 전체 조회수 또는 향후 상승 가능성을 뜻하지 않습니다."}</div>
        </article>)}</div>:empty("검증 가능한 해외 신호 대기","동일한 27개 범위의 완전 수집과 측정 신호가 있어야 합니다.")}
      </section>
      <div className="opp-two">
        <section className="opp-panel"><div className="opp-panel-head"><span className="opp-icon"><Lightbulb/></span><div><span className="opp-kicker">02 / CONTENT IDEAS</span><h2>지금 참고할 소재</h2><p>세 번 이상 측정된 상승 영상입니다. 제목을 복제하는 대신 소재를 참고하세요.</p></div></div>
          {ideas.length?<div className="opp-list">{ideas.map(item=><Example item={item} key={item.id} demo={demo}/>)}</div>:empty("측정된 소재 후보 대기","누적 조회수만으로 급상승을 판단하지 않습니다.")}</section>
        <section className="opp-panel"><div className="opp-panel-head"><span className="opp-icon"><Users/></span><div><span className="opp-kicker">03 / SMALL CREATORS</span><h2>소규모 채널의 상승</h2><p>공개 구독자 5만 이하인 측정 신호만 표시합니다.</p></div></div>
          {ready&&<div className="opp-coverage"><b>{data.enrichmentKnown}/{data.enrichmentCandidates}</b>개 후보 구독자 수 확인 · 비공개·누락 수치는 제외</div>}
          {small.length?<div className="opp-list">{small.map(item=><Example key={item.id} item={item} demo={demo} detail={`공개 구독자 ${formatCount(item.subscriberCount)}명 (API 제공 반올림 수치)`}/>)}</div>:empty("소규모 채널 확인 대기","채널명이나 조회수만으로 규모를 추정하지 않습니다.")}</section>
      </div>
      <section className="opp-panel"><div className="opp-panel-head"><span className="opp-icon"><BarChart3/></span><div><span className="opp-kicker">04 / CATEGORY & DURATION</span><h2>카테고리·포맷 흐름</h2><p>같은 수집 범위의 이전 구간과 현재 구간에 등장한 영상 수를 비교합니다. 조회수 점유율이 아닙니다.</p></div></div>
        {movement.length?<div className="opp-movement" role="table" aria-label="카테고리별 관측 영상 수 변화"><div className="opp-movement-row heading" role="row"><span role="columnheader">국가 / 카테고리</span><span role="columnheader">길이</span><span role="columnheader">이전 → 현재</span><span role="columnheader">변화</span></div>{movement.map(m=><div className="opp-movement-row" role="row" key={`${m.region}:${m.category}:${m.durationBand}`}><span role="cell">{regionEmoji[m.region]} {m.category}</span><span role="cell">{bandText(m.durationBand)}</span><span role="cell">{m.previousCount} → {m.count}</span><b role="cell" className={m.delta>0?"opp-positive":"opp-negative"}>{m.delta>0?"+":""}{m.delta}</b></div>)}</div>:empty("인접 구간 비교 대기","이전 및 현재 구간 모두 완전하고 수집 간격이 일치해야 합니다.")}
      </section>
      <aside className="opp-limit"><Clock3 aria-hidden="true"/><div><strong>관측 방법과 한계</strong><p>독립적인 Radar 분석입니다. 국가별 YouTube 인기 목록 표본만 사용하며 전체 유튜브를 검색하는 서비스가 아닙니다. 조회수 변화는 영상 전체 공개 통계이며 해당 국가 시청자 수가 아닙니다. 3분 이하 분류는 영상 길이 기준의 후보이며 실제 Shorts 여부를 보장하지 않습니다. 동일 영상을 범위별로 중복 집계하지 않습니다. {demo?"현재는 가상 시연 데이터만 표시합니다.":"실데이터 분석은 정책 승인과 비용 검증을 전제로 합니다."}</p></div></aside>
    </main><SiteFooter status={demo?"가상 데이터 · 실제 영상 아님":"YouTube Data API v3 · 별도 분석 정책 적용 필요"}/>
  </div>;
}
