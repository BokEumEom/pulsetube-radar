#!/usr/bin/env python3
"""Owner-approved packed rollup additive deployment preparation. No source changes."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="ce99a9c05c0cb86710d53b3ea294f401ceba2a29"
SLOT=int(datetime.datetime.fromisoformat("2026-12-25T04:00:00+00:00").timestamp())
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

import math
KEY="RADAR_PACKED_VALIDATION_ROLLUP_V1"
SOURCE_ID="da5757c0-a026-409d-baf4-81f14836d41e"
TARGET_ID="05302800-b34f-4aa9-874b-f91c83fcf194"
APPROVED_VERSION="08076c01-1d8a-4c26-ac56-b09866a8d7b6"
SCHEMA="-- Additive migration; packed database only. Deploy with rollout flag off.\nCREATE TABLE IF NOT EXISTS youtube_packed_validation_rollups (\n region TEXT PRIMARY KEY NOT NULL CHECK(region IN ('KR','US','JP')),\n attempted_slot INTEGER NOT NULL,\n as_of INTEGER,\n result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),\n CHECK((as_of IS NULL) = (result_json IS NULL))\n) WITHOUT ROWID;\n"
AGG="WITH observations AS MATERIALIZED (\n SELECT s.scope,r.video_id,s.captured_at,r.rank,r.momentum_score,r.breakout_status\n FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id\n WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?\n ),signal_candidates AS (\n SELECT scope,video_id,captured_at AS signal_at,rank AS signal_rank,momentum_score,\n ROW_NUMBER() OVER(PARTITION BY scope,video_id ORDER BY captured_at ASC) signal_priority\n FROM observations WHERE captured_at<=? AND breakout_status IN ('EARLY','BREAKOUT')\n ),signals AS (\n SELECT scope,video_id,signal_at,signal_rank,momentum_score FROM signal_candidates WHERE signal_priority=1\n ),outcomes AS (\n SELECT signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score,\n MIN(later.rank) best_rank,\n MIN(CASE WHEN later.rank<=10 THEN later.captured_at END) top10_at\n FROM signals signal LEFT JOIN observations later\n ON later.scope=signal.scope AND later.video_id=signal.video_id\n AND later.captured_at>signal.signal_at AND later.captured_at<=signal.signal_at+?\n GROUP BY signal.scope,signal.video_id,signal.signal_at,signal.signal_rank,signal.momentum_score\n )\n SELECT COUNT(*) observed_signals,\n SUM(CASE WHEN top10_at IS NOT NULL THEN 1 ELSE 0 END) top10_hits,\n SUM(CASE WHEN best_rank IS NOT NULL AND signal_rank-best_rank>=3 THEN 1 ELSE 0 END) rising_hits,\n AVG(CASE WHEN top10_at IS NOT NULL THEN (top10_at-signal_at)/3600.0 END) average_lead_hours\n FROM outcomes"
def exact(rows,name,uid=None):
 matches=[x for x in rows if x.get("name")==name]
 assert len(matches)==1 and (uid is None or matches[0].get("uuid")==uid)
 return matches[0]
def active():
 versions=api("GET",f"/workers/scripts/{NAME}/deployments")["deployments"][0]["versions"]
 assert len(versions)==1 and versions[0].get("percentage")==100
 v=api("GET",f"/workers/scripts/{NAME}/versions/"+versions[0]["version_id"])
 return versions[0]["version_id"],(v.get("resources") or {}).get("bindings") or []
def bind_id(b):
 return b.get("database_id") or b.get("id")
def live_ok(version,bs):
 assert version==APPROVED_VERSION
 assert [bind_id(b) for b in bs if b.get("name")=="DB" and b.get("type")=="d1"]==[TARGET_ID]
 assert any(b.get("name")=="RADAR_STORAGE_LAYOUT" and b.get("text")=="packed-v1" for b in bs)
 assert any(b.get("name")=="YT_API_KEY" and b.get("type")=="secret_text" for b in bs)
 assert not any(b.get("name") in ("RADAR_OPPORTUNITY_ANALYTICS_APPROVED",KEY) and b.get("text")=="1" for b in bs)
 assert any(b.get("name")=="RADAR_PACKED_RETENTION_V2" and b.get("text")=="1" for b in bs)
def var(cfg,k):
 v=(cfg.get("environment_variables") or {}).get(k)
 return v.get("value") if isinstance(v,dict) else v
def without_flag(cfg):
 c=dict(cfg or {});env=dict(c.get("environment_variables") or {});env.pop(KEY,None);c["environment_variables"]=env
 return c
def headroom():
 t=datetime.datetime.now(datetime.timezone.utc);day=t.replace(hour=0,minute=0,second=0,microsecond=0)
 # Wait outside the collection slot and reserve at least ten minutes before next 2h cron.
 minute=t.hour*60+t.minute
 assert 8 < (minute%120) < 108, "Not enough time outside collection slot"
 qs=urllib.parse.urlencode({"since":day.isoformat(timespec="seconds"),"until":t.isoformat(timespec="seconds"),"limit":1000})
 data=api("GET","/d1/insights/databases?"+qs)
 r=sum(x.get("rows_read") or 0 for x in data);w=sum(x.get("rows_written") or 0 for x in data)
 assert r<2000000 and w<45000,"Insufficient conservative free-tier headroom"
 return r,w
rows=api("GET","/d1/database?per_page=100")
source=exact(rows,"pulsetube-radar-history",SOURCE_ID)
target=exact(rows,"pulsetube-radar-history-packed-recovery-20261224",TARGET_ID)
stage=exact(rows,"pulsetube-radar-retention-stage-20261225")
assert len({source["uuid"],target["uuid"],stage["uuid"]})==3
assert 0<target["file_size"]<350000000
version,bs=active();live_ok(version,bs)
workers=api("GET","/workers/scripts");w=[x for x in workers if x.get("id")==NAME];assert len(w)==1 and w[0].get("tag")
endpoint="/builds/workers/"+w[0]["tag"]
cfg=api("GET",endpoint)
prod=cfg.get("production_settings") or {};preview=cfg.get("previews_base_config") or {}
assert (cfg.get("git_repository") or {}).get("branch")=="main"
assert var(prod,"D1_DATABASE_ID")==SOURCE_ID and var(prod,"RADAR_PACKED_D1_DATABASE_ID")==TARGET_ID
assert var(preview,"RADAR_PACKED_D1_DATABASE_ID")==TARGET_ID and var(preview,KEY)!="1"
assert var(prod,"RADAR_PACKED_RETENTION_V2")=="1" and var(prod,KEY) in (None,"","0")
builds=api("GET",endpoint+"/builds?per_page=50")
matched=[x for x in builds if (x.get("build_trigger_metadata") or {}).get("commit_hash")==COMMIT and (x.get("build_trigger_metadata") or {}).get("branch")=="main"]
assert matched and matched[0].get("build_outcome")=="success"
r,w=headroom()
def batch(stmts):
 res=api("POST","/d1/database/"+TARGET_ID+"/query",{"batch":[{"sql":q,"params":list(p)} for q,p in stmts]})
 assert len(res)==len(stmts) and all(x.get("success") is True for x in res)
 return res
def q(sql,params=()):
 assert sql.lstrip().upper().startswith(("SELECT","WITH","EXPLAIN"))
 return batch([(sql,params)])[0]
def scalar(sql,params=()):
 return next(iter(q(sql,params)["results"][0].values()))
def metrics(res):
 m=res.get("meta") or {};return {"read":m.get("rows_read"),"write":m.get("rows_written"),"size":m.get("size_after"),"returned":len(res.get("results") or [])}
def names():return {x["name"]:x["type"] for x in q("SELECT name,type FROM sqlite_master")["results"]}
actual=names()
assert actual.get("youtube_rankings")=="view" and actual.get("youtube_snapshot_payloads")=="table" and actual.get("youtube_packed_retention_cursor")=="table"
assert "youtube_packed_validation_rollups" not in actual,"Rollout table already exists: inspect before continuing"
snapshot_count=scalar("SELECT count(*) FROM youtube_snapshots")
run_count=scalar("SELECT count(*) FROM youtube_collector_runs")
payload_count=scalar("SELECT count(*) FROM youtube_snapshot_payloads")
assert snapshot_count==payload_count and 0<snapshot_count<16000 and 0<run_count<2500
latest=q("SELECT status,scopes_succeeded,started_at FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1")["results"][0]
assert latest["status"]=="success" and latest["scopes_succeeded"]==27
print("ROLLUP_PREFLIGHT",json.dumps({"account_reads":r,"account_writes":w,"snapshot_count":snapshot_count,"payload_count":payload_count,"runs":run_count,"live_packed":True,"legacy_untouched":True,"stage_distinct":True}),flush=True)
migration=batch([(SCHEMA,())])[0]
assert names().get("youtube_packed_validation_rollups")=="table"
assert scalar("SELECT count(*) FROM youtube_packed_validation_rollups")==0
asof=int(time.time())
total_reads=0
def jsround(x):return math.floor(x+0.5)
for region in ("KR","US","JP"):
 direct=q(AGG,(region,asof-7*86400,asof,asof-12*3600,12*3600))
 result=direct["results"];assert len(result)==1
 vals=result[0];n=vals["observed_signals"];top=vals.get("top10_hits") or 0;rise=vals.get("rising_hits") or 0;lead=vals.get("average_lead_hours")
 assert isinstance(n,int) and 0<=top<=n and 0<=rise<=n
 obj={"horizonHours":12,"observedSignals":n,"top10Hits":top,"top10Rate":jsround(top/n*100) if n else 0,"risingHits":rise,"risingRate":jsround(rise/n*100) if n else 0,"averageLeadHours":None if lead is None else jsround(lead*10)/10}
 dm=metrics(direct);assert dm["write"]==0;total_reads+=dm["read"]
 assert total_reads<450000,"Seed query exceeds conservative read budget; leave flag off"
 ins=batch([("INSERT INTO youtube_packed_validation_rollups(region,attempted_slot,as_of,result_json) VALUES(?,?,?,?)",(region,asof,asof,json.dumps(obj,separators=(",",":"))))])[0]
 stored=q("SELECT as_of,result_json FROM youtube_packed_validation_rollups WHERE region=?",(region,))
 row=stored["results"][0]
 assert row["as_of"]==asof and json.loads(row["result_json"])==obj and metrics(stored)["read"]<=2
 print("ROLLUP_REAL_SEED",json.dumps({"region":region,"as_of":asof,"observed":n,"direct":dm,"lookup":metrics(stored),"write":metrics(ins)}),flush=True)
assert scalar("SELECT count(*) FROM youtube_snapshots")==snapshot_count
assert scalar("SELECT count(*) FROM youtube_snapshot_payloads")==payload_count
assert scalar("SELECT count(*) FROM youtube_collector_runs")==run_count
assert scalar("SELECT count(*) FROM youtube_packed_validation_rollups")==3
print("ROLLUP_SCHEMA_AND_REAL_SEEDS",json.dumps({"schema":metrics(migration),"three_regions":True,"snapshots_preserved":True,"payloads_preserved":True,"runs_preserved":True,"seed_reads":total_reads}),flush=True)
version2,bs2=active();live_ok(version2,bs2)
fresh=api("GET",endpoint)
assert fresh.get("production_settings")==cfg.get("production_settings") and fresh.get("previews_base_config")==cfg.get("previews_base_config") and fresh.get("git_repository")==cfg.get("git_repository")
api("PATCH",endpoint,{"production_settings":{"environment_variables":{KEY:{"value":"1","is_secret":False}}}})
after=api("GET",endpoint)
version3,bs3=active();live_ok(version3,bs3)
checks={"flag_enabled_for_next_production_build":var(after.get("production_settings") or {},KEY)=="1","other_prod_settings_unchanged":without_flag(prod)==without_flag(after.get("production_settings")),"preview_and_repo_unchanged":preview==after.get("previews_base_config") and cfg.get("git_repository")==after.get("git_repository") and cfg.get("previews_enabled")==after.get("previews_enabled"),"active_version_unchanged":version3==version,"source_and_stage_unchanged":api("GET","/d1/database/"+SOURCE_ID).get("file_size")==source["file_size"] and api("GET","/d1/database/"+stage["uuid"]).get("file_size")==stage["file_size"]}
print("ROLLUP_PRODUCTION_BUILD_SETTING",json.dumps(checks),flush=True)
assert all(checks.values())
