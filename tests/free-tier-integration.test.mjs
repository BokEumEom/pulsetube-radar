import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { COLLECTION_INTERVAL_SECONDS, COLLECTION_CRON, isCollectionSlot, normalizeCollectorRunStatus } from "../worker/free-tier-policy.ts";
const { default: worker } = await import(new URL("../dist/server/index.js", import.meta.url).href);

function setup(packed = false) {
  const sqlite = new DatabaseSync(":memory:");
  sqlite.exec("PRAGMA foreign_keys=ON");
  if (packed) sqlite.exec(readFileSync(new URL("../db/compact-schema.sql", import.meta.url), "utf8"));
  else for (const migration of ["0000_sweet_invaders.sql", "0001_rich_overlord.sql", "0002_hesitant_songbird.sql"]) {
    sqlite.exec(readFileSync(new URL(`../drizzle/${migration}`, import.meta.url), "utf8"));
  }
  let writeStatements = 0;
  const prepare = (sql) => {
    let params = [];
    const stmt = {
      bind(...values) { params = values; return stmt; },
      async first() { return sqlite.prepare(sql).get(...params) ?? null; },
      async all() { return { results: sqlite.prepare(sql).all(...params) }; },
      runSync() { writeStatements++; return { success: true, meta: sqlite.prepare(sql).run(...params) }; },
      async run() { return stmt.runSync(); },
    };
    return stmt;
  };
  const db = { prepare, async batch(stmts) { sqlite.exec("BEGIN"); try { const results = []; for (const stmt of stmts) results.push(stmt.runSync()); sqlite.exec("COMMIT"); return results; } catch (error) { sqlite.exec("ROLLBACK"); throw error; } } };
  return { sqlite, db, get writes() { return writeStatements; } };
}
const env = (db) => ({ DB: db, YT_API_KEY: "unit-test-only" });
const context = () => { const pending = []; return { pending, waitUntil(promise) { pending.push(promise); }, passThroughOnException() {} }; };
const fakeVideo = { id: "examplevideo1", snippet: { title: "Test", channelTitle: "Channel", categoryId: "10", publishedAt: "2026-01-01T00:00:00Z", tags: ["test"], description: "Sample" }, statistics: { viewCount: "1000", likeCount: "50" }, contentDetails: { duration: "PT3M" } };
async function withUpstream(fn) {
  const originalFetch = globalThis.fetch; const oldCaches = globalThis.caches;
  const calls = [];
  globalThis.fetch = async (url) => { const u = new URL(url); assert.equal(u.hostname, "www.googleapis.com"); calls.push(u); return Response.json({ items: [fakeVideo] }); };
  globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };
  try { await fn(calls); } finally { globalThis.fetch = originalFetch; globalThis.caches = oldCaches; }
}

test("2h UTC cadence and stale-run classification", () => {
  assert.equal(COLLECTION_CRON, "0 */2 * * *");
  assert.equal(COLLECTION_INTERVAL_SECONDS, 7200);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T08:00:00Z")), true);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T08:15:00Z")), false);
  assert.equal(isCollectionSlot(Date.parse("2026-12-24T09:00:00Z")), false);
  assert.equal(normalizeCollectorRunStatus("running", 0, 1799), "running");
  assert.equal(normalizeCollectorRunStatus("running", 0, 1800), "failed");
  assert.equal(normalizeCollectorRunStatus("success", 0, 9999), "success");
});

test("expired or missing D1 snapshot fetches current YouTube data without any writes", async () => {
  const fixture = setup();
  await withUpstream(async (calls) => {
    const ctx = context();
    const response = await worker.fetch(new Request("http://localhost/api/youtube/trending?region=KR"), env(fixture.db), ctx);
    const result = await response.json();
    assert.equal(response.status, 200); assert.equal(result.dataOrigin, "youtube_api");
    assert.equal(result.historyEnabled, false); assert.equal(result.videos.length, 1);
    assert.equal(fixture.writes, 0); assert.equal(calls.length, 1);
    await Promise.all(ctx.pending);
  });
  fixture.sqlite.close();
});

test("old 15-minute delivery is ignored; full 27 scopes share a bucket and cleanup is bounded", async () => {
  const fixture = setup(); const now = Math.floor(Date.now() / 1000);
  const insert = fixture.sqlite.prepare("INSERT INTO youtube_snapshots VALUES (?,?,?,?,?,?,?)");
  for (let i = 0; i < 40; i++) insert.run(`old${i}`, "KR", "all", null, now - 31*86400 - i*900, -100-i, 0);
  insert.run("within30days", "JP", "all", null, now - 29*86400, -1000, 0);
  await withUpstream(async (calls) => {
    const slot = Math.floor(Date.now()/7_200_000)*7_200_000;
    const skipped = context(); await worker.scheduled({ scheduledTime: slot + 900_000, cron: "*/15 * * * *" }, env(fixture.db), skipped);
    assert.equal(skipped.pending.length, 0); assert.equal(calls.length, 0);
    const ctx = context(); await worker.scheduled({ scheduledTime: slot, cron: COLLECTION_CRON }, env(fixture.db), ctx); await Promise.all(ctx.pending);
    assert.equal(calls.length, 27);
    assert.equal(new Set(calls.map(u=>`${u.searchParams.get("regionCode")}:${u.searchParams.get("videoCategoryId")}`)).size, 27);
    const counts=fixture.sqlite.prepare("SELECT COUNT(*) AS n, COUNT(DISTINCT captured_bucket) AS bucket_count FROM youtube_snapshots WHERE captured_at = ?").get(slot/1000);
    assert.equal(counts.n,27); assert.equal(counts.bucket_count,1);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshots WHERE id LIKE 'old%'").get().n,13);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshots WHERE id='within30days'").get().n,1);
    const status=fixture.sqlite.prepare("SELECT status,scopes_succeeded FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1").get();
    assert.equal(status.status,"success"); assert.equal(status.scopes_succeeded,27);
    const sig=await worker.fetch(new Request("http://localhost/api/youtube/signals?region=KR"), env(fixture.db), context());
    const body=await sig.json(); assert.equal(sig.status,200); assert.equal(body.scopeCount,9); assert.equal(body.analysisCount,1);
  });
  fixture.sqlite.close();
});

test("long-running collector status is reported as incomplete, not perpetual running", async () => {
  const fixture=setup(); const now=Math.floor(Date.now()/1000);
  fixture.sqlite.prepare("INSERT INTO youtube_collector_runs(id,trigger,status,started_at,scopes_total) VALUES(?,?,?,?,?)").run("oldrun","cron","running",now-3600,27);
  const r=await worker.fetch(new Request("http://localhost/api/youtube/collector-status"),env(fixture.db),context());
  const body=await r.json(); assert.equal(body.latestRun.status,"failed"); assert.equal(body.latestRun.completedAt,null); assert.match(body.latestRun.errorSummary,/completion unconfirmed/);
  fixture.sqlite.close();
});


test("packed D1 path retains all 27 scopes and exposes historical metrics without duplicate metadata", async () => {
  const fixture = setup(true); const flags = {...env(fixture.db), RADAR_STORAGE_LAYOUT:"packed-v1"};
  await withUpstream(async (calls) => {
    const slot = Math.floor(Date.now()/7_200_000)*7_200_000;
    for (const time of [slot-7_200_000, slot]) {
      const ctx=context(); await worker.scheduled({scheduledTime:time,cron:COLLECTION_CRON},flags,ctx); await Promise.all(ctx.pending);
    }
    assert.equal(calls.length,54);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_snapshot_payloads").get().n,54);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_video_metadata").get().n,1);
    assert.equal(fixture.sqlite.prepare("SELECT COUNT(*) AS n FROM youtube_rankings").get().n,54);
    const count=fixture.sqlite.prepare("SELECT scopes_succeeded AS n FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1").get().n;
    assert.equal(count,27);
    for(const path of ["history?videoId=examplevideo1&hours=720&region=KR","category-trends?hours=168&region=KR","churn?hours=168&region=KR","signals?region=KR","rising-keywords?hours=24&region=KR","signal-validation?region=KR"]) {
      const response=await worker.fetch(new Request(`http://localhost/api/youtube/${path}`),flags,context());
      assert.equal(response.status,200,path);
      const body=await response.json();
      if(path.startsWith("history")) {assert.equal(body.points.length,2);assert.equal(body.points[0].views,1000);}
      if(path.startsWith("signals")) assert.equal(body.scopeCount,9);
    }
  });
  fixture.sqlite.close();
});
