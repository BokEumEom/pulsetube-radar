import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
const page=readFileSync(new URL('../app/page.tsx',import.meta.url),'utf8');
const css=readFileSync(new URL('../app/globals.css',import.meta.url),'utf8');

test('one discovery disclosure in the masthead exposes all four real link destinations',()=>{
  const start=page.indexOf('<header className="topbar radar-header">');
  const end=page.indexOf('</header>',start);
  assert.ok(start>=0&&end>start);
  const head=page.slice(start,end);
  assert.equal(page.match(/className="radar-discovery-trigger"/g)?.length,1);
  assert.equal(page.match(/DISCOVERY_SECTIONS\.map\(/g)?.length,1);
  assert.match(head,/<PopoverTrigger asChild>/);
  assert.match(head,/aria-label="콘텐츠 탐색 유형"/);
  assert.match(head,/href=\{discoveryHref\(item\.id\)\}/);
  assert.doesNotMatch(page,/className="(?:discovery-launch|top-discovery|opp-home-entry|discovery-shortcuts)"/);
  assert.doesNotMatch(css,/\.(?:discovery-launch|top-discovery|opp-home-entry|discovery-shortcuts)\b/);
  assert.match(head,/className="radar-header-controls"/);
  assert.match(head,/className="radar-context-row"/);
  assert.match(head,/className="radar-market-control"/);
  assert.ok(head.indexOf('className="radar-context-row"')<head.indexOf('<nav className="primary-nav radar-service-nav"'));
  assert.match(head,/RADAR_HOME_TABS\.map/);
  assert.match(head,/DataStatusControl/);
});

test('navigation pins discovery and only the tabs scroll on small screens',()=>{
  const mobile=css.slice(css.indexOf('@media(max-width:1100px){\n .trend-app .radar-header'));
  assert.match(mobile,/\.radar-context-row\{[^}]*min-height:54px/);
  assert.match(mobile,/\.radar-header \.radar-service-nav\{[^}]*grid-template-columns:minmax\(0,1fr\) auto/);
  assert.match(css,/\.radar-header \.radar-service-nav \.top-tabs\{[^}]*overflow-x:auto/);
  assert.match(mobile,/\.radar-header \.radar-discovery-trigger\{justify-self:end/);
});

test('lead video keeps the original full-width poster and retains facts, actions, trust notice and metrics',()=>{
  const start=page.indexOf('<section className="hero">');
  const end=page.indexOf('</section>',start);
  const hero=page.slice(start,end);
  assert.ok(start>=0&&end>start);
  for(const phrase of ['video.title','video.description','video.aiNote','video.channel','fmt(video.views)','fmt(video.likes)','velocityText(video, true)','video.id','className="hero-image"','className="hero-wash"','className="primary-action"'])assert.ok(hero.includes(phrase),phrase);
  assert.doesNotMatch(hero,/editorial-hero|hero-visual/);
  assert.doesNotMatch(css,/\.editorial-hero/);
  // The production feature visual stays at least 450px on desktop and 440px on phones.
  assert.match(css,/\.trend-app \.hero\{min-height:450px\}/);
  assert.match(css,/\.trend-app \.hero\{min-height:440px\}/);
  assert.match(css,/\.hero-image\{inset:0!important;width:100%!important/);
  assert.match(css,/\.trend-app \.hero-image\{height:64%\}/);
  assert.ok(page.includes('<DataStatusAlert freshness={dataFreshness}'));
  assert.ok(page.includes('className="snapshot-brief"'));
});


test('five navigation labels use readable type and retain 44px touch targets when scrolled',()=>{
  const desktop=css.match(/\.radar-header \.radar-service-nav \.top-tabs button\{([^}]+)\}/)?.[1]??"";
  assert.match(desktop,/flex:0 0 auto!important/);
  assert.match(desktop,/white-space:nowrap/);
  assert.match(desktop,/min-width:44px!important/);
  assert.match(desktop,/min-height:44px!important/);
  assert.match(desktop,/font-size:14px!important/);
  assert.match(desktop,/font-weight:650!important/);
  const mobile=css.slice(css.indexOf('@media(max-width:780px){\n .trend-app .radar-header'));
  assert.match(mobile,/\.radar-header \.radar-service-nav \.top-tabs button\{font-size:13px!important\}/);
  assert.match(css,/\.radar-header \.radar-service-nav \.top-tabs\{[^}]*overflow-x:auto/);
  assert.match(css,/\.radar-header \.radar-service-nav \.top-tabs button\[data-state="active"\]\{font-weight:750!important\}/);
});


test('market context and tools remain distinct and visible with 44px controls on phones',()=>{
  const regionOrder=page.slice(page.indexOf('const TREND_REGIONS:'),page.indexOf('type TrendingApiResponse'));
  assert.match(regionOrder,/code: "KR", label: "대한민국", shortLabel: "한국"[\s\S]*code: "US", label: "미국", shortLabel: "미국"[\s\S]*code: "JP", label: "일본", shortLabel: "일본"/);
  assert.match(page,/aria-pressed=\{region === item\.code\}[^\n]*>\{item\.shortLabel\}/);
  assert.match(page,/role="group" aria-label="데이터 상태 및 화면 도구"/);
  assert.match(page,/<span>새로고침<\/span>/);
  assert.match(page,/<span>테마<\/span>/);
  const mobile=css.slice(css.indexOf('@media(max-width:780px){\n .trend-app .radar-header'));
  assert.match(mobile,/\.radar-market-control \.region-switch button\{[^}]*min-width:44px;min-height:44px/);
  assert.match(mobile,/\.radar-header-controls \.data-status-trigger\{[^}]*width:44px;min-height:44px/);
  assert.match(mobile,/\.radar-header-controls \.data-status-trigger span\{display:block/);
  assert.match(mobile,/\.radar-header-controls \.top-actions button\{[^}]*min-width:44px;min-height:44px/);
  assert.match(mobile,/\.radar-header-controls \.top-actions button span\{display:block/);
  assert.match(mobile,/grid-template-areas:"identity tools" "market market"/);
  assert.match(css,/\.radar-market-control \.region-switch button\.active\{[^}]*border-bottom-color:var\(--accent\)/);
});
