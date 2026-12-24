import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
const worker = await readFile(new URL("../worker/index.ts", import.meta.url), "utf8");
const store = await readFile(new URL("../worker/youtube-store.ts", import.meta.url), "utf8");
const vite = await readFile(new URL("../vite.config.ts", import.meta.url), "utf8");

test("uses a shared 2-hour cron and guards old 15-minute trigger deliveries", () => {
  assert.match(vite, /crons: \[COLLECTION_CRON\]/);
  assert.match(worker, /isCollectionSlot\(_controller\.scheduledTime\)/);
});

test("the live HTTP fallback is read-only and scheduled collection is the sole writer", () => {
  const handler = worker.slice(worker.indexOf("async function handleYouTubeTrending"), worker.indexOf("const requestedHours"));
  assert.match(handler, /fetchYouTubeTrending\(env, region, categoryId\)/);
  assert.doesNotMatch(handler, /collectScope\(|saveSnapshot\(/);
});

test("the signal freshness horizon follows scheduled cadence", () => {
  assert.match(store, /maxAgeSeconds = SIGNAL_MAX_AGE_SECONDS/);
});

test("retention cleanup remains bounded and keeps 30 days", () => {
  assert.match(store, /retentionDays = 30/);
  assert.match(store, /DELETE FROM youtube_snapshots WHERE id IN\s*\(/);
  assert.match(store, /LIMIT \?/);
});

test("stalled collector runs are no longer reported as running forever", () => {
  assert.match(store, /normalizeCollectorRunStatus\(latest\.status, latest\.started_at/);
});
