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
  assert.match(head,/RADAR_HOME_TABS\.map/);
  assert.match(head,/DataStatusControl/);
});

test('navigation pins discovery and only the tabs scroll on small screens',()=>{
  const mobile=css.slice(css.indexOf('@media(max-width:1100px){\n .trend-app .radar-header'));
  assert.match(mobile,/grid-template-areas:"brand controls" "menu menu"/);
  assert.match(mobile,/\.radar-header \.radar-service-nav\{[^}]*grid-template-columns:minmax\(0,1fr\) auto/);
  assert.match(css,/\.radar-header \.radar-service-nav \.top-tabs\{[^}]*overflow-x:auto/);
  assert.match(mobile,/\.radar-header \.radar-discovery-trigger\{justify-self:end/);
});

test('lead video uses compact editorial media and retains facts, actions, trust notice and metrics',()=>{
  const start=page.indexOf('<section className="hero editorial-hero">');
  const end=page.indexOf('</section>',start);
  const hero=page.slice(start,end);
  assert.ok(start>=0&&end>start);
  for(const phrase of ['video.title','video.description','video.aiNote','video.channel','fmt(video.views)','fmt(video.likes)','velocityText(video, true)','video.id','className="hero-visual"','className="hero-image"','className="primary-action"'])assert.ok(hero.includes(phrase),phrase);
  assert.doesNotMatch(hero,/hero-wash/);
  assert.match(css,/\.trend-app \.hero\.editorial-hero\{[^}]*grid-template-columns:minmax\(0,1fr\) minmax\(0,1\.05fr\)/);
  assert.match(css,/\.trend-app \.editorial-hero \.hero-visual\{[^}]*aspect-ratio:16\/9/);
  assert.match(css,/\.trend-app \.editorial-hero \.hero-visual\{grid-row:1/);
  assert.ok(page.includes('<DataStatusAlert freshness={dataFreshness}'));
  assert.ok(page.includes('className="snapshot-brief"'));
});
