#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="ce99a9c05c0cb86710d53b3ea294f401ceba2a29"
SLOT=int(datetime.datetime.fromisoformat("2026-12-25T06:00:00+00:00").timestamp())
BUCKET=SLOT//900
def api(method,path,body=None):
 token=os.environ["CLOUDFLARE_D1_RECOVERY_TOKEN"]
 req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,
 headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=50) as r: result=json.load(r)
 except urllib.error.HTTPError as e:raise RuntimeError(f"Cloudflare HTTP {e.code} for {path.split('/')[1]}") from None
 if not result.get("success"):raise RuntimeError("Cloudflare request unsuccessful")
 return result["result"]

target="05302800-b34f-4aa9-874b-f91c83fcf194"
oldrank="WITH deduped AS (\n         SELECT r.video_id, r.rank, r.previous_rank, r.delta, r.is_new,\n                r.views, r.likes, r.views_per_hour, r.view_acceleration,\n                r.sample_count, r.velocity_percentile,\n                r.acceleration_percentile, r.momentum_score,\n                r.breakout_status, r.duration_seconds, r.video_format,\n                r.format_population_size, r.title, r.channel, r.category_id,\n                r.category_name, r.thumbnail, r.description, r.tags_json,\n                r.published_at,\n                ROW_NUMBER() OVER (\n                  PARTITION BY r.video_id\n                  ORDER BY CASE WHEN s.scope = 'all' THEN 0 ELSE 1 END,\n                           r.momentum_score DESC,\n                           r.rank ASC\n                ) AS video_priority\n         FROM youtube_snapshots s\n         JOIN youtube_rankings r ON r.snapshot_id = s.id\n         WHERE s.region = ? AND s.captured_bucket = ?\n       )\n       SELECT video_id, rank, previous_rank, delta, is_new, views, likes,\n              views_per_hour, view_acceleration, sample_count,\n              velocity_percentile, acceleration_percentile, momentum_score,\n              breakout_status, duration_seconds, video_format,\n              format_population_size, title, channel, category_id,\n              category_name, thumbnail, description, tags_json, published_at\n       FROM deduped\n       WHERE video_priority = 1"
newrank="WITH deduped AS (\n         SELECT r.video_id, r.rank, r.previous_rank, r.delta, r.is_new,\n                r.views, r.likes, r.views_per_hour, r.view_acceleration,\n                r.sample_count, r.velocity_percentile,\n                r.acceleration_percentile, r.momentum_score,\n                r.breakout_status, r.duration_seconds, r.video_format,\n                r.format_population_size, r.title, r.channel, r.category_id,\n                r.category_name, r.thumbnail, r.description, r.tags_json,\n                r.published_at,\n                ROW_NUMBER() OVER (\n                  PARTITION BY r.video_id\n                  ORDER BY CASE WHEN s.scope = 'all' THEN 0 ELSE 1 END,\n                           r.momentum_score DESC,\n                           r.rank ASC\n                ) AS video_priority\n         FROM youtube_snapshots s INDEXED BY youtube_snapshots_region_captured_idx\n         JOIN youtube_rankings r ON r.snapshot_id = s.id\n         WHERE s.region = ? AND s.captured_bucket = ? AND s.captured_at>=? AND s.captured_at<?\n       )\n       SELECT video_id, rank, previous_rank, delta, is_new, views, likes,\n              views_per_hour, view_acceleration, sample_count,\n              velocity_percentile, acceleration_percentile, momentum_score,\n              breakout_status, duration_seconds, video_format,\n              format_population_size, title, channel, category_id,\n              category_name, thumbnail, description, tags_json, published_at\n       FROM deduped\n       WHERE video_priority = 1"
oldmeta="SELECT captured_bucket,MAX(captured_at) captured_at,COUNT(DISTINCT scope) scope_count\n         FROM youtube_snapshots WHERE region=? AND captured_bucket=? GROUP BY captured_bucket"
newmeta="SELECT captured_bucket,MAX(captured_at) captured_at,COUNT(DISTINCT scope) scope_count\n         FROM youtube_snapshots INDEXED BY youtube_snapshots_region_captured_idx WHERE region=? AND captured_bucket=? AND captured_at>=? AND captured_at<? GROUP BY captured_bucket"
def measured(q,p=()):
 assert q.lstrip().upper().startswith(("SELECT","WITH","EXPLAIN"))
 r=api("POST",f"/d1/database/{target}/query",{"sql":q,"params":list(p)})[0]
 assert r.get("success")
 m=r.get("meta") or {}
 return r.get("results"),{k:m.get(k) for k in ("rows_read","rows_written","duration")}
rows,mm=measured("SELECT count(*) n FROM youtube_snapshots WHERE captured_bucket!=CAST(captured_at/900 AS INTEGER)")
assert rows[0]["n"]==0
print("BUCKET_INVARIANT",json.dumps({"violations":0,"meta":mm}),flush=True)
bucket=1798178400//900
for label,a,b in (("feed_metadata",oldmeta,newmeta),("feed_dedup",oldrank,newrank)):
 old,om=measured(a,("KR",bucket));new,nm=measured(b,("KR",bucket,bucket*900,(bucket+1)*900))
 same=sorted(old,key=lambda x:x.get("video_id",""))==sorted(new,key=lambda x:x.get("video_id",""))
 print("FEED_RANGE_COMPARISON",json.dumps({"label":label,"identical":same,"rows":len(old),"old":om,"new":nm}),flush=True)
 assert same
