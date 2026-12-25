#!/usr/bin/env python3
"""Bounded synthetic staging test only. No production database writes."""
import datetime,json,os,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
STAGE_NAME="pulsetube-radar-retention-stage-20261225"
PROD={"05302800-b34f-4aa9-874b-f91c83fcf194","da5757c0-a026-409d-baf4-81f14836d41e"}
def api(method,path,body=None):
 req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,
 headers={"Authorization":"Bearer "+os.environ["CLOUDFLARE_D1_RECOVERY_TOKEN"],"Content-Type":"application/json","Accept":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=50) as r: result=json.load(r)
 except urllib.error.HTTPError as e: raise RuntimeError(f"Cloudflare HTTP {e.code}") from None
 if not result.get("success"): raise RuntimeError("Cloudflare request unsuccessful")
 return result["result"]
SCHEMA="-- Additive migration; packed database only. Deploy with rollout flag off.\nCREATE TABLE IF NOT EXISTS youtube_packed_validation_rollups (\n region TEXT PRIMARY KEY NOT NULL CHECK(region IN ('KR','US','JP')),\n attempted_slot INTEGER NOT NULL,\n as_of INTEGER,\n result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),\n CHECK((as_of IS NULL) = (result_json IS NULL))\n) WITHOUT ROWID;\n"
AGG="WITH observations AS MATERIALIZED (\n SELECT s.scope,r.video_id,s.captured_at,r.rank,r.momentum_score,r.breakout_status\n FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id\n WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?\n ),signal_candidates AS (\n SELECT scope,video_id,captured_at AS signal_at,rank AS signal_rank,momentum_score,\n ROW_NUMBER() OVER(PARTITION BY scope,video_id ORDER BY captured_at ASC) signal_priority\n FROM observations WHERE captured_at<=? AND breakout_status IN ('EARLY','BREAKOUT')\n ),signals AS (\n SELECT scope,video_id,signal_at,signal_rank,momentum_score FROM signal_candidates WHERE signal_priority=1\n ),outcomes AS (\n SELECT signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score,\n MIN(later.rank) best_rank,\n MIN(CASE WHEN later.rank<=10 THEN later.captured_at END) top10_at\n FROM signals signal LEFT JOIN observations later\n ON later.scope=signal.scope AND later.video_id=signal.video_id\n AND later.captured_at>signal.signal_at AND later.captured_at<=signal.signal_at+?\n GROUP BY signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score\n )\n SELECT COUNT(*) observed_signals,\n SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) top10_hits,\n SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank-best_rank>=3 THEN 1 ELSE 0 END) rising_hits,\n AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at-signal_at)/3600.0 END) average_lead_hours\n FROM outcomes"
LEGACY="WITH signal_candidates AS (\n         SELECT s.scope, r.video_id, s.captured_at AS signal_at,\n                r.rank AS signal_rank, r.momentum_score,\n                ROW_NUMBER() OVER (\n                  PARTITION BY s.scope, r.video_id\n                  ORDER BY s.captured_at ASC\n                ) AS signal_priority\n         FROM youtube_snapshots s\n         JOIN youtube_rankings r ON r.snapshot_id = s.id\n         WHERE s.region = ?\n           AND s.captured_at >= ?\n           AND s.captured_at <= ?\n           AND r.breakout_status IN ('EARLY', 'BREAKOUT')\n       ), signals AS (\n         SELECT scope, video_id, signal_at, signal_rank, momentum_score\n         FROM signal_candidates\n         WHERE signal_priority = 1\n       ), outcomes AS (\n         SELECT signal.scope, signal.video_id, signal.signal_at,\n                signal.signal_rank, signal.momentum_score,\n                MIN(later_rank.rank) AS best_rank,\n                MIN(CASE WHEN later_rank.rank <= 10 THEN later.captured_at END) AS top10_at\n         FROM signals signal\n         LEFT JOIN youtube_snapshots later\n           ON later.region = ?\n          AND later.scope = signal.scope\n          AND later.captured_at > signal.signal_at\n          AND later.captured_at <= signal.signal_at + ?\n         LEFT JOIN youtube_rankings later_rank\n           ON later_rank.snapshot_id = later.id\n          AND later_rank.video_id = signal.video_id\n         GROUP BY signal.scope, signal.video_id, signal.signal_at,\n                  signal.signal_rank, signal.momentum_score\n       )\n       SELECT COUNT(*) AS observed_signals,\n              SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) AS top10_hits,\n              SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank - best_rank >= 3 THEN 1 ELSE 0 END) AS rising_hits,\n              AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at - signal_at) / 3600.0 END) AS average_lead_hours\n       FROM outcomes"
CLAIM="INSERT INTO youtube_packed_validation_rollups(region,attempted_slot) VALUES(?,?)\n     ON CONFLICT(region) DO UPDATE SET attempted_slot=excluded.attempted_slot\n     WHERE attempted_slot < excluded.attempted_slot"
PUBLISH="UPDATE youtube_packed_validation_rollups SET as_of=?,result_json=?\n     WHERE region=? AND attempted_slot=? AND (as_of IS NULL OR as_of < ?)"

utc=datetime.datetime.now(datetime.timezone.utc)
qs=urllib.parse.urlencode({"since":utc.replace(hour=0,minute=0,second=0,microsecond=0).isoformat(timespec="seconds"),"until":utc.isoformat(timespec="seconds"),"limit":1000})
usage=api("GET","/d1/insights/databases?"+qs)
reads=sum(x.get("rows_read") or 0 for x in usage);writes=sum(x.get("rows_written") or 0 for x in usage)
assert reads<2000000 and writes<50000,"Insufficient free headroom; stage not changed"
dbs=api("GET","/d1/database?per_page=100")
assert PROD.issubset({x["uuid"] for x in dbs})
stage=[x for x in dbs if x["name"]==STAGE_NAME]
assert len(stage)==1 and stage[0]["uuid"] not in PROD and stage[0]["file_size"]<20000000
sid=stage[0]["uuid"]
assert api("GET","/d1/database/"+sid)["name"]==STAGE_NAME
print("STAGE_PREFLIGHT",json.dumps({"account_reads":reads,"account_writes":writes,"isolated_stage":True}),flush=True)
total_read=total_write=0
def query(sql,params=()):
 global total_read,total_write
 assert sid not in PROD and total_write<100 and total_read<350000
 result=api("POST","/d1/database/"+sid+"/query",{"sql":sql,"params":list(params)})[0]
 assert result.get("success") is True
 m=result["meta"]
 total_read+=m["rows_read"];total_write+=m["rows_written"]
 return result.get("results",[]),{k:m.get(k) for k in ("rows_read","rows_written","changes")}
query(SCHEMA)
mid="validation-stage-only-meta"
slot=1799971200
signal=slot-24*3600
query("INSERT OR IGNORE INTO youtube_video_metadata VALUES(?,?,?)",(mid,json.dumps(["stagevalidation1","Synthetic stage only","Test channel","10","Music","","","[]",None]),signal//86400))
for at,rank,status in [(signal,15,"EARLY"),(signal+7200,7,"STEADY")]:
 snap="validation-stage-only-"+str(at)
 query("INSERT OR IGNORE INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)",(snap,"KR","validation-stage-only",None,at,at//900,1))
 query("INSERT OR IGNORE INTO youtube_snapshot_payloads VALUES(?,?)",(snap,json.dumps([[mid,rank,None,None,0,100,2,10,0,0,3,90,70,80,status,300,"LONG_FORM",8]])))
direct,direct_meta=query(AGG,("KR",slot-7*86400,slot,slot-12*3600,12*3600))
legacy,legacy_meta=query(LEGACY,("KR",slot-7*86400,slot-12*3600,"KR",12*3600))
assert direct==legacy and direct[0]["observed_signals"]==1 and direct[0]["top10_hits"]==1 and direct[0]["average_lead_hours"]==2
# Existing unrelated stage schema/data untouched apart from two new synthetic test snapshots.
_,claim=query(CLAIM,("KR",slot));assert claim["changes"]==1
_,dup=query(CLAIM,("KR",slot));assert dup["changes"]==0
_,publish=query(PUBLISH,(slot,json.dumps(direct[0]),"KR",slot,slot));assert publish["changes"]==1
lookup_sql="SELECT as_of,result_json FROM youtube_packed_validation_rollups WHERE region=?"
result,lookup=query(lookup_sql,("KR",));assert result[0]["as_of"]==slot and json.loads(result[0]["result_json"])==direct[0]
_,new_claim=query(CLAIM,("KR",slot+43200));assert new_claim["changes"]==1
_,old=query(PUBLISH,(slot,json.dumps({"bad":True}),"KR",slot,slot));assert old["changes"]==0
retained,ret_meta=query(lookup_sql,("KR",));assert retained==result
assert total_write<100 and total_read<350000
print("STAGE_VALIDATION_ROLLUP",json.dumps({"exact_aggregate":True,"observed":direct[0]["observed_signals"],"top10_hits":direct[0]["top10_hits"],"average_lead_hours":direct[0]["average_lead_hours"],"direct":direct_meta,"lookup":lookup,"duplicate_claim_skipped":dup["changes"]==0,"failed_newer_claim_preserves_previous":retained==result,"total_stage_reads":total_read,"total_stage_writes":total_write}),flush=True)
