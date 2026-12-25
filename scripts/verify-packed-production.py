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
old="WITH observations AS MATERIALIZED (\n SELECT s.scope,r.video_id,s.captured_at,r.rank,r.momentum_score,r.breakout_status\n FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id\n WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?\n ),signal_candidates AS (\n SELECT scope,video_id,captured_at AS signal_at,rank AS signal_rank,momentum_score,\n ROW_NUMBER() OVER(PARTITION BY scope,video_id ORDER BY captured_at ASC) signal_priority\n FROM observations WHERE captured_at<=? AND breakout_status IN ('EARLY','BREAKOUT')\n ),signals AS (\n SELECT scope,video_id,signal_at,signal_rank,momentum_score FROM signal_candidates WHERE signal_priority=1\n ),outcomes AS (\n SELECT signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score,\n MIN(later.rank) best_rank,\n MIN(CASE WHEN later.rank<=10 THEN later.captured_at END) top10_at\n FROM signals signal LEFT JOIN observations later\n ON later.scope=signal.scope AND later.video_id=signal.video_id\n AND later.captured_at>signal.signal_at AND later.captured_at<=signal.signal_at+?\n GROUP BY signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score\n )\n SELECT COUNT(*) observed_signals,\n SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) top10_hits,\n SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank-best_rank>=3 THEN 1 ELSE 0 END) rising_hits,\n AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at-signal_at)/3600.0 END) average_lead_hours\n FROM outcomes"
new="WITH raw AS MATERIALIZED (\n SELECT s.scope,s.captured_at,json_extract(j.value,'$[0]') metadata_id,\n json_extract(j.value,'$[1]') rank,json_extract(j.value,'$[13]') momentum_score,\n json_extract(j.value,'$[14]') breakout_status\n FROM youtube_snapshots s JOIN youtube_snapshot_payloads p ON p.snapshot_id=s.id\n JOIN json_each(p.rows_json) j WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?\n ),signal_candidates AS (\n SELECT r.scope,json_extract(m.metadata_json,'$[0]') video_id,r.captured_at signal_at,r.rank signal_rank,r.momentum_score,\n ROW_NUMBER() OVER(PARTITION BY r.scope,json_extract(m.metadata_json,'$[0]') ORDER BY r.captured_at ASC) signal_priority\n FROM raw r JOIN youtube_video_metadata m ON m.id=r.metadata_id\n WHERE r.captured_at<=? AND r.breakout_status IN ('EARLY','BREAKOUT')\n ),signals AS MATERIALIZED (\n SELECT scope,video_id,signal_at,signal_rank,momentum_score FROM signal_candidates WHERE signal_priority=1\n ),candidate_metadata AS MATERIALIZED (\n SELECT DISTINCT signal.video_id,m.id metadata_id\n FROM signals signal JOIN youtube_video_metadata m ON json_extract(m.metadata_json,'$[0]')=signal.video_id\n ),observations AS MATERIALIZED (\n SELECT r.scope,m.video_id,r.captured_at,r.rank\n FROM raw r JOIN candidate_metadata m ON m.metadata_id=r.metadata_id\n ),outcomes AS (\n SELECT signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score,\n MIN(later.rank) best_rank,MIN(CASE WHEN later.rank<=10 THEN later.captured_at END) top10_at\n FROM signals signal LEFT JOIN observations later ON later.scope=signal.scope AND later.video_id=signal.video_id\n AND later.captured_at>signal.signal_at AND later.captured_at<=signal.signal_at+?\n GROUP BY signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score\n )\n SELECT COUNT(*) observed_signals,SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) top10_hits,\n SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank-best_rank>=3 THEN 1 ELSE 0 END) rising_hits,\n AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at-signal_at)/3600.0 END) average_lead_hours FROM outcomes"
def test(q,p):
 r=api("POST",f"/d1/database/{target}/query",{"sql":q,"params":list(p)})[0]
 assert r.get("success")
 m=r.get("meta") or {}
 return r.get("results"),{k:m.get(k) for k in ("rows_read","rows_written","duration")}
now=1798178423
params=("KR",now-7*86400,now,now-12*3600,12*3600)
a,ma=test(old,params);b,mb=test(new,params)
same=all((abs(a[0][k]-b[0][k])<0.000001 if isinstance(a[0][k],(int,float)) and isinstance(b[0][k],(int,float)) else a[0][k]==b[0][k]) for k in a[0])
print("VALIDATION_COMPARISON",json.dumps({"same":same,"old":ma,"new":mb,"observed":a[0]["observed_signals"]}),flush=True)
assert same
