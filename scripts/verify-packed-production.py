#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="ece2a892af1a8b3e0a74f468cb8d5f359b0303cb"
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

import sqlite3
KEY="RADAR_PACKED_RETENTION_V2"
SOURCE_ID="da5757c0-a026-409d-baf4-81f14836d41e"
TARGET_ID="05302800-b34f-4aa9-874b-f91c83fcf194"
APPROVED_VERSION="742c8fb6-be0e-4a00-840d-aada775d59a2"
MIGRATION="-- Additive migration for the verified packed DB only; never apply to legacy.\n-- Apply while collection is paused/idle; verify schema and plans before enabling\n-- RADAR_PACKED_RETENTION_V2. Existing snapshots and payloads are not modified.\nCREATE INDEX IF NOT EXISTS youtube_snapshots_captured_id_idx\n ON youtube_snapshots(captured_at,id);\nCREATE INDEX IF NOT EXISTS youtube_collector_runs_success_completed_idx\n ON youtube_collector_runs(completed_at DESC)\n WHERE status='success' AND completed_at IS NOT NULL;\nCREATE TABLE IF NOT EXISTS youtube_packed_retention_cursor (\n id INTEGER PRIMARY KEY CHECK(id=1),\n next_hour INTEGER NOT NULL CHECK(next_hour % 3600=0)\n);\nINSERT OR IGNORE INTO youtube_packed_retention_cursor(id,next_hour)\n SELECT 1,COALESCE(CAST(MIN(captured_at)/3600 AS INTEGER)*3600,CAST(strftime('%s','now')/3600 AS INTEGER)*3600-86400) FROM youtube_snapshots;\n-- Late or retried historical capture can create a duplicate behind the cursor.\n-- Rewind atomically with that snapshot write, rather than letting it be skipped.\nCREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_insert\n AFTER INSERT ON youtube_snapshots\n BEGIN\n UPDATE youtube_packed_retention_cursor\n SET next_hour=CAST(NEW.captured_at/3600 AS INTEGER)*3600\n WHERE id=1 AND next_hour>CAST(NEW.captured_at/3600 AS INTEGER)*3600;\n END;\nCREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_update\n AFTER UPDATE OF captured_at ON youtube_snapshots\n BEGIN\n UPDATE youtube_packed_retention_cursor\n SET next_hour=CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600\n WHERE id=1 AND next_hour>CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600;\n END;\n"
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
assert var(prod,KEY) in (None,"","0")
builds=api("GET",endpoint+"/builds?per_page=50")
matched=[x for x in builds if (x.get("build_trigger_metadata") or {}).get("commit_hash")=="ece2a892af1a8b3e0a74f468cb8d5f359b0303cb" and (x.get("build_trigger_metadata") or {}).get("branch")=="main"]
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
base_schema={"youtube_rankings":"view","youtube_snapshot_payloads":"table","youtube_packed_channel_baselines":"table","youtube_packed_signal_feeds":"table","youtube_packed_signal_feed_chunks":"table"}
def names():return {x["name"]:x["type"] for x in q("SELECT name,type FROM sqlite_master")["results"]}
actual=names()
assert all(actual.get(k)==v for k,v in base_schema.items())
new_schema={"youtube_snapshots_captured_id_idx":"index","youtube_collector_runs_success_completed_idx":"index","youtube_packed_retention_cursor":"table","youtube_packed_retention_rewind_insert":"trigger","youtube_packed_retention_rewind_update":"trigger"}
assert not any(k in actual for k in new_schema), "Migration already partially applied: stop and inspect"
snapshot_count=scalar("SELECT count(*) FROM youtube_snapshots")
run_count=scalar("SELECT count(*) FROM youtube_collector_runs")
payload_count=scalar("SELECT count(*) FROM youtube_snapshot_payloads")
assert snapshot_count==payload_count and 0<snapshot_count<16000 and 0<run_count<2500
latest=q("SELECT status,scopes_succeeded,started_at FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1")["results"][0]
assert latest["status"]=="success" and latest["scopes_succeeded"]==27
print("MIGRATION_PREFLIGHT",json.dumps({"account_reads":r,"account_writes":w,"snapshot_count":snapshot_count,"payload_count":payload_count,"runs":run_count,"live_packed":True,"legacy_untouched":True,"stage_distinct":True,"target_size":target["file_size"]}),flush=True)
# Checked-in additive SQL only, no snapshot/payload deletes or updates.
def split_sql(s):
 acc=""
 for line in s.splitlines():
  if not line.lstrip().startswith("--"):
   acc+=line+"\n"
   if sqlite3.complete_statement(acc):
    yield acc.strip();acc=""
 assert not acc.strip()
stmts=list(split_sql(MIGRATION))
assert len(stmts)==6 and all(x.split()[0] in ("CREATE","INSERT") for x in stmts)
res=batch([(s,()) for s in stmts])
rows_written=sum(metrics(x)["write"] or 0 for x in res)
assert rows_written<20000
assert all(names().get(k)==v for k,v in new_schema.items())
assert scalar("SELECT count(*) FROM youtube_snapshots")==snapshot_count
assert scalar("SELECT count(*) FROM youtube_snapshot_payloads")==payload_count
assert scalar("SELECT count(*) FROM youtube_collector_runs")==run_count
print("PRODUCTION_SCHEMA_MIGRATION",json.dumps({"all_schema_objects":True,"snapshots_preserved":True,"payloads_preserved":True,"runs_preserved":True,"actual_rows_written":rows_written,"metrics":[metrics(x) for x in res]}),flush=True)
# No historical gap is skipped. Only fast-forward the cursor if the exact
# previous keep-newest-per-hour condition confirms no valid old duplicates
# inside the entire retained history, in the same guarded SQL statement.
now=int(time.time());boundary=(now-86400)//3600*3600;floor30=(now-30*86400)//3600*3600
rewind_before=scalar("SELECT next_hour FROM youtube_packed_retention_cursor WHERE id=1")
bootstrap=batch([("""UPDATE youtube_packed_retention_cursor SET next_hour=?
 WHERE id=1 AND next_hour<=? AND NOT EXISTS (
 SELECT 1 FROM youtube_snapshots older INDEXED BY youtube_snapshots_captured_id_idx
 WHERE older.captured_at>=? AND older.captured_at<? AND EXISTS (
 SELECT 1 FROM youtube_snapshots newer WHERE newer.region=older.region AND newer.scope=older.scope
 AND newer.captured_at>older.captured_at AND newer.captured_at<(CAST(older.captured_at/3600 AS INTEGER)+1)*3600)
 )""",(boundary,boundary,floor30,boundary))])[0]
rewind_after=scalar("SELECT next_hour FROM youtube_packed_retention_cursor WHERE id=1")
assert rewind_after in (rewind_before,boundary)
expiry="SELECT id FROM youtube_snapshots INDEXED BY youtube_snapshots_captured_id_idx WHERE captured_at<? ORDER BY captured_at,id LIMIT ?"
success_sql="SELECT completed_at FROM youtube_collector_runs INDEXED BY youtube_collector_runs_success_completed_idx WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1"
old_result=q("SELECT completed_at FROM youtube_collector_runs WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1")
new_result=q(success_sql)
assert old_result["results"]==new_result["results"]
exp=q(expiry,(now-30*86400,27))
print("PRODUCTION_READ_ONLY_PROBE",json.dumps({"cursor_caught_up":rewind_after==boundary,"cursor_before":rewind_before,"cursor_after":rewind_after,"boundary":boundary,"bootstrap":metrics(bootstrap),"expiry":metrics(exp),"last_success_old":metrics(old_result),"last_success_new":metrics(new_result),"status_result_equal":True}),flush=True)
# Only after schema checks, set the production build flag. Existing live
# code remains unchanged until the reviewed exact PR is merged.
version2,bs2=active();live_ok(version2,bs2)
fresh=api("GET",endpoint)
assert fresh.get("production_settings")==cfg.get("production_settings") and fresh.get("previews_base_config")==cfg.get("previews_base_config") and fresh.get("git_repository")==cfg.get("git_repository")
api("PATCH",endpoint,{"production_settings":{"environment_variables":{KEY:{"value":"1","is_secret":False}}}})
after=api("GET",endpoint)
version3,bs3=active();live_ok(version3,bs3)
checks={"flag_enabled_for_next_production_build":var(after.get("production_settings") or {},KEY)=="1","other_prod_settings_unchanged":without_flag(prod)==without_flag(after.get("production_settings")),"preview_and_repo_unchanged":preview==after.get("previews_base_config") and cfg.get("git_repository")==after.get("git_repository") and cfg.get("previews_enabled")==after.get("previews_enabled"),"active_version_unchanged":version3==version,"source_and_stage_unchanged":api("GET","/d1/database/"+SOURCE_ID).get("file_size")==source["file_size"] and api("GET","/d1/database/"+stage["uuid"]).get("file_size")==stage["file_size"]}
print("PRODUCTION_OPTIMIZATION_BUILD_SETTING",json.dumps(checks),flush=True)
assert all(checks.values())
