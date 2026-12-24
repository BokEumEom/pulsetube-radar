import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const page = await readFile(new URL("../app/page.tsx", import.meta.url), "utf8");
const worker = await readFile(new URL("../worker/index.ts", import.meta.url), "utf8");
const css = await readFile(new URL("../app/globals.css", import.meta.url), "utf8");

test("keeps freshness compact and exposes detailed provenance on demand", () => {
  assert.match(page, /aria-label="데이터 신뢰 정보"/);
  assert.match(page, /data-status-trigger/);
  assert.match(page, /DataStatusAlert/);
  assert.match(page, /YouTube Data API v3/);
  assert.match(page, /분석 범위/);
  assert.match(page, /스냅샷 기준 시각/);
  assert.match(page, /D1 이력 저장 활성/);
  assert.match(page, /ageMinutes <= 30/);
  assert.match(page, /ageMinutes <= 120/);
  assert.match(css, /\.data-status-popover/);
  assert.match(css, /\.data-status-trigger/);
  assert.match(css, /position:fixed!important/);
  assert.doesNotMatch(css, /\.data-trust/);
});

test("labels whether trending data came directly from YouTube or a D1 snapshot", () => {
  assert.match(worker, /dataOrigin: "youtube_api" \| "d1_snapshot"/);
  assert.match(worker, /"d1_snapshot"/);
  assert.match(worker, /"youtube_api"/);
});

test("single discovery entry and the four snapshot metrics never use negative margin", () => {
  const insightRules = [...css.matchAll(/\.snapshot-brief(?:-[^\s{]+)?(?:[^{}]*)\{([^}]+)\}/g)].map(match => match[1]);
  assert.ok(insightRules.length >= 2);
  for (const rule of insightRules) {
    assert.doesNotMatch(rule, /(?:^|;)\s*margin(?:-top)?\s*:\s*-/);
  }
  assert.match(css, /\.snapshot-brief\{[^}]*margin:0 0 24px/);
  assert.match(css, /\.snapshot-brief\{[^}]*margin-bottom:21px/);
  const entry = css.match(/\.radar-header \.radar-discovery-trigger\{([^}]+)\}/)?.[1] ?? "";
  assert.ok(entry);
  assert.doesNotMatch(entry, /(?:^|;)\s*margin(?:-top)?\s*:\s*-/);
  assert.match(entry, /background:none/);
  assert.match(css, /\.snapshot-brief-details>div\{[^}]*border-inline-start:1px solid var\(--border\)/);
  assert.match(page, /className="radar-discovery-trigger"/);
  assert.doesNotMatch(page, /className="(?:opp-home-entry|discovery-launch|top-discovery)"/);
});
