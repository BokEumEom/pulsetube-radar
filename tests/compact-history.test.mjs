import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { packRankingRows } from "../worker/compact-history.ts";
const values = (rank = 1) => ["snapshot", "video1", rank, null, null, 0, 1000, 20, 100, 90, 10, 3, 99, 98, 90, "EARLY", 200, "LONG_FORM", 8, "title", "channel", "10", "음악", "url", "description", '["tag"]', 123];

test("packed rows use one payload and deduplicate immutable metadata without changing metrics", async () => {
  const a = await packRankingRows([values(), values(2)]);
  assert.equal(a.metadata.length, 1); assert.equal(a.rows.length, 2);
  assert.equal(a.rows[0][1],1); assert.equal(a.rows[1][1],2);
  assert.equal(a.rows[0][7],100); assert.equal(a.rows[0][0],a.rows[1][0]);
  const modified=values(); modified[19]="new title";
  const b=await packRankingRows([modified]); assert.notEqual(a.rows[0][0],b.rows[0][0]);
});

test("compact schema exposes legacy columns exactly and cascades snapshot deletion", async () => {
  const sql=readFileSync(new URL("../db/compact-schema.sql",import.meta.url),"utf8");
  const db=new DatabaseSync(":memory:"); db.exec("PRAGMA foreign_keys=ON"); db.exec(sql);
  const data=await packRankingRows([values()]); const m=data.metadata[0];
  db.prepare("INSERT INTO youtube_video_metadata(id,metadata_json,seen_day) VALUES(?,?,?)").run(m.id,m.json,0);
  db.prepare("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)").run("snapshot","KR","all",null,100,0,1);
  db.prepare("INSERT INTO youtube_snapshot_payloads VALUES(?,?)").run("snapshot",JSON.stringify(data.rows));
  const row=db.prepare("SELECT snapshot_id,video_id,rank,views,likes,views_per_hour,previous_views_per_hour,view_acceleration,title,category_name,tags_json,published_at FROM youtube_rankings WHERE snapshot_id=?").get("snapshot");
  assert.deepEqual(Object.values(row),["snapshot","video1",1,1000,20,100,90,10,"title","음악",'["tag"]',123]);
  db.prepare("DELETE FROM youtube_snapshots WHERE id=?").run("snapshot");
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM youtube_snapshot_payloads").get().n,0);
  db.close();
});
