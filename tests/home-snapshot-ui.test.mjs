import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const page = readFileSync(new URL('../app/page.tsx', import.meta.url), 'utf8');
const css = readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');

test('home snapshot is a single editorial readout inside the ranking column', () => {
  const row = page.indexOf('className="rows-area"');
  const brief = page.indexOf('className="snapshot-brief"');
  const ranking = page.indexOf('<ChannelStrip videos={allVideos}');
  assert.ok(row >= 0 && row < brief && brief < ranking);
  assert.equal(page.match(/className="snapshot-brief"/g)?.length, 1);
  assert.ok(!page.includes('className="insight-band"'));
  assert.ok(!css.includes('.insight-band'));
});

test('home snapshot keeps the actual four metric formulas and coverage disclosure', () => {
  const brief = page.slice(page.indexOf('className="snapshot-brief"'), page.indexOf('<ChannelStrip videos={allVideos}'));
  for (const expression of [
    '음악 비중', 'musicShare', '최대 조회 가속', '조회 속도', 'accelerationText(fastestAcceleration)',
    'fmt(fastest.velocity)', '가장 많은 분야', 'dominantCategory', '현재 분석 대상',
    '통합 신호 분석', 'signalFeed?.analysisCount??metricVideos.length', 'signalFeed.scopeCount',
    '현재 피드'
  ]) assert.ok(brief.includes(expression), expression);
  assert.match(brief, /aria-labelledby="snapshot-brief-title"/);
  assert.match(brief, /<dl className="snapshot-brief-details">/);
  assert.match(brief, /aria-hidden="true" className="snapshot-share-track"/);
});

test('home snapshot has a mobile layout without hiding metric coverage', () => {
  assert.match(css, /\.snapshot-brief\{[^}]*grid-template-columns:minmax\(175px,1fr\) minmax\(0,2\.45fr\)/);
  const mobile = css.slice(css.lastIndexOf('@media(max-width:640px)'));
  assert.match(mobile, /\.snapshot-brief\{display:block/);
  assert.match(mobile, /\.snapshot-brief-primary\{display:flex/);
  assert.match(mobile, /\.snapshot-brief-details\{grid-template-columns:minmax\(0,.86fr\)/);
  assert.doesNotMatch(mobile, /\.snapshot-brief[^{}]*\{[^}]*display:none/);
});