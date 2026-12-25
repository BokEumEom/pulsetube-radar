#!/usr/bin/env python3
"""Read-only exact combined deployment and live rollup verification."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="1145501985847d7fab12c79d10fde16dc61698de"
SLOT=int(datetime.datetime.fromisoformat("2026-12-25T08:00:00+00:00").timestamp())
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
def query(db,sql,params=()):
 if not sql.lstrip().upper().startswith(("SELECT","WITH","EXPLAIN")):raise RuntimeError("Read-only verifier rejects SQL")
 res=api("POST",f"/d1/database/{db}/query",{"sql":sql,"params":list(params)})
 if len(res)!=1 or not res[0].get("success"):raise RuntimeError("Target verification query failed")
 return res[0]["results"]
def active():
 deploy=api("GET",f"/workers/scripts/{NAME}/deployments")["deployments"][0]["versions"]
 if len(deploy)!=1 or deploy[0].get("percentage")!=100:raise RuntimeError("Unexpected production version split")
 v=api("GET",f"/workers/scripts/{NAME}/versions/"+deploy[0]["version_id"])
 return v,(v.get("resources") or {}).get("bindings") or []
rows=api("GET","/d1/database?per_page=100")
def exact(name):
 found=[x for x in rows if x.get("name")==name]
 if len(found)!=1:raise RuntimeError("Expected separate DBs not found uniquely")
 return found[0]["uuid"]
source=exact("pulsetube-radar-history")
target=exact("pulsetube-radar-history-packed-recovery-20261224")
if source==target:raise RuntimeError("Target not distinct")
workers=api("GET","/workers/scripts")
w=[x for x in workers if x.get("id")==NAME]
if len(w)!=1:raise RuntimeError("Expected Worker not found")
tag=w[0]["tag"]
got=False
for _ in range(30):
 builds=api("GET",f"/builds/workers/{tag}/builds?per_page=50")
 matches=[x for x in builds if (x.get("build_trigger_metadata") or {}).get("commit_hash")==COMMIT and (x.get("build_trigger_metadata") or {}).get("branch")=="main"]
 if matches:
  b=matches[0]; outcome=b.get("build_outcome")
  print("PRODUCTION_BUILD",json.dumps({"status":b.get("status"),"outcome":outcome}),flush=True)
  if outcome and outcome!="success":raise RuntimeError("Exact approved production build failed")
  if outcome=="success":
   version,bindings=active()
   d=[x for x in bindings if x.get("name")=="DB" and x.get("type")=="d1"]
   layout=next((x.get("text") for x in bindings if x.get("name")=="RADAR_STORAGE_LAYOUT"),None)
   if len(d)==1 and target in (d[0].get("database_id"),d[0].get("id")) and layout=="packed-v1" and version.get("id")=="1f1d1352-ccb1-4b55-8f7d-c88b7c97ddc8" and all(any(x.get("name")==key and x.get("text")=="1" for x in bindings) for key in ("RADAR_PACKED_RETENTION_V2","RADAR_PACKED_VALIDATION_ROLLUP_V1")):
    got=True;break
 time.sleep(10)
if not got:raise RuntimeError("Deployment did not activate the exact packed DB/layout")
yt=any(x.get("name")=="YT_API_KEY" and x.get("type")=="secret_text" for x in bindings)
policy=next((x.get("text") for x in bindings if x.get("name")=="RADAR_OPPORTUNITY_ANALYTICS_APPROVED"),None)
if not yt or policy=="1":raise RuntimeError("YouTube secret or derived-metrics approval gate unexpected")
config=api("GET","/builds/workers/"+tag)
prod=config.get("production_settings") or {}
env=prod.get("environment_variables") or {}
if (config.get("git_repository") or {}).get("branch")!="main" or (env.get("D1_DATABASE_ID") or {}).get("value")!=source or (env.get("RADAR_PACKED_D1_DATABASE_ID") or {}).get("value")!=target:
 raise RuntimeError("Production build config not aligned with the reviewed target/rollback baseline")
if any((env.get(key) or {}).get('value')!='1' for key in ('RADAR_PACKED_RETENTION_V2','RADAR_PACKED_VALIDATION_ROLLUP_V1')):raise RuntimeError('Configured production flag missing')
preview=(config.get('previews_base_config') or {}).get('environment_variables') or {}
assert (preview.get('RADAR_PACKED_VALIDATION_ROLLUP_V1') or {}).get('value')!='1'
details=api("GET","/d1/database/"+target)
print("ACTIVE_PACKED_PRODUCTION",json.dumps({"worker_version":version.get("id"),"original_db_preserved":True,"packed_binding":True,"layout":"packed-v1","youtube_secret_present":yt,"opportunity_gate_disabled":policy!="1","target_size_bytes":details.get("file_size")}),flush=True)
assert source=="da5757c0-a026-409d-baf4-81f14836d41e" and target=="05302800-b34f-4aa9-874b-f91c83fcf194"
print("OPTIMIZED_WORKER_ACTIVE",json.dumps({"flag_enabled":True,"expected_main":COMMIT,"worker_version":version.get("id"),"original_preserved":True,"packed_target":True,"opportunity_gate_disabled":policy!="1"}),flush=True)
try:
 schedules=api("GET",f"/workers/scripts/{NAME}/schedules")
 values=schedules.get("schedules",[]) if isinstance(schedules,dict) else schedules
 crons=[x.get("cron") for x in values]
 print("ACTIVE_SCHEDULE",json.dumps({"crons":crons,"unchanged":crons==["0 */2 * * *"]}),flush=True)
 assert crons==["0 */2 * * *"]
except RuntimeError:
 print("ACTIVE_SCHEDULE",json.dumps({"verified":False,"reason":"API permission or endpoint unavailable"}),flush=True)
# D1 Insights uses billing-level totals, including imports/exports; query
# account aggregate without logging unrelated database names or identifiers.
try:
 now=datetime.datetime.now(datetime.timezone.utc)
 midnight=now.replace(hour=0,minute=0,second=0,microsecond=0)
 def iso(v):return v.isoformat(timespec="seconds").replace("+00:00","Z")
 def usage(since,until):
  q=urllib.parse.urlencode({"since":iso(since),"until":iso(until),"limit":1000})
  return api("GET","/d1/insights/databases?"+q)
 daily=usage(midnight,now)
 def sums(records):
  return {"rows_read":sum(x.get("rows_read") or 0 for x in records),
   "rows_written":sum(x.get("rows_written") or 0 for x in records),
   "queries":sum(x.get("queries") or 0 for x in records)}
 print("D1_DAILY_USAGE",json.dumps({"window_start":iso(midnight),"window_end":iso(now),
  "account":sums(daily),"packed":sums([x for x in daily if x.get("database_id")==target]),
  "legacy":sums([x for x in daily if x.get("database_id")==source])}),flush=True)
 if now.timestamp()>=SLOT+300:
  window=usage(datetime.datetime.fromtimestamp(SLOT-30,datetime.timezone.utc),now)
  print("D1_POST_COLLECTION_USAGE",json.dumps({"window_start":iso(datetime.datetime.fromtimestamp(SLOT-30,datetime.timezone.utc)),
   "window_end":iso(now),"packed":sums([x for x in window if x.get("database_id")==target])}),flush=True)
 for label,h in (("11KST",2),("13KST",4),("15KST",6),("17KST",8)):
  mid=midnight+datetime.timedelta(hours=h)
  x=usage(mid-datetime.timedelta(seconds=30),mid+datetime.timedelta(minutes=5))
  print("MATCHED_5MIN_USAGE",json.dumps({"label":label,"packed":sums([z for z in x if z.get("database_id")==target])}),flush=True)
 # Uncontaminated inter-slot window after production deploy (no migrations).
 x=usage(midnight+datetime.timedelta(hours=5,minutes=30),midnight+datetime.timedelta(hours=5,minutes=55))
 print("HTTP_25MIN_PROXY",json.dumps({"packed":sums([z for z in x if z.get("database_id")==target])}),flush=True)
except Exception as e:
 print("D1_USAGE_UNAVAILABLE",json.dumps({"reason":str(e) if isinstance(e,RuntimeError) else type(e).__name__}),flush=True)
if time.time()<SLOT:
 print("POST_CUTOVER_COLLECTION",json.dumps({"state":"awaiting_23KST_cron"}),flush=True)
else:
 runs=query(target,"""SELECT status,started_at,completed_at,scopes_total,scopes_succeeded,videos_collected,quota_units,
 CASE WHEN error_summary IS NULL THEN 'none'
 WHEN lower(error_summary) LIKE '%quota%' OR lower(error_summary) LIKE '%limit%' THEN 'quota_or_limit'
 WHEN lower(error_summary) LIKE '%database%' OR lower(error_summary) LIKE '%d1%' THEN 'storage_error'
 WHEN lower(error_summary) LIKE '%youtube%' THEN 'youtube_error' ELSE 'other' END error_category
 FROM youtube_collector_runs WHERE started_at>=? ORDER BY started_at DESC LIMIT 3""",(SLOT-60,))
 scopes=query(target,"SELECT region,COUNT(DISTINCT scope) scopes,SUM(item_count) videos,MAX(captured_at) captured_at FROM youtube_snapshots WHERE captured_bucket=? GROUP BY region",(BUCKET,))
 feeds=query(target,"""SELECT f.region,f.captured_at,f.scope_count,f.analysis_count,f.chunk_count,
 COUNT(c.seq) chunks_found,COALESCE(SUM(json_array_length(c.payload_json)),0) videos_found
 FROM youtube_packed_signal_feeds f LEFT JOIN youtube_packed_signal_feed_chunks c
 ON c.region=f.region AND c.captured_bucket=f.captured_bucket
 WHERE f.captured_bucket=? GROUP BY f.region,f.captured_at,f.scope_count,f.analysis_count,f.chunk_count""",(BUCKET,))
 print("POST_CUTOVER_COLLECTION",json.dumps({"runs":runs,"scopes":scopes,"signal_feeds":feeds}),flush=True)
 verified=bool(runs and any(x["status"]=="success" and x["scopes_succeeded"]==27 for x in runs)
 and len(scopes)==3 and all(x["scopes"]==9 for x in scopes)
 and len(feeds)==3 and all(x["scope_count"]==9 and x["chunks_found"]==x["chunk_count"] and x["videos_found"]==x["analysis_count"] and x["analysis_count"]>0 for x in feeds))
 print("FIRST_COLLECTION_VERIFIED",json.dumps({"verified":verified,"expected_bucket":BUCKET}),flush=True)

# Billing investigations do not query D1 itself. Retrieve only target DB's sampled
# statement profiles, no user values or raw SQL logs.
params=urllib.parse.urlencode({"database_id":target,"since":"2026-12-25T07:59:30Z","until":"2026-12-25T08:05:00Z","order_by":"rows_read","limit":100})
profile=api("GET","/d1/insights/queries?"+params)
def label(q):
 q=" ".join((q or "").upper().split())
 if "SIGNAL_CANDIDATES" in q and "TOP10_AT" in q:return "validation_rollup_compute"
 if "YOUTUBE_PACKED_VALIDATION_ROLLUPS" in q:return "validation_rollup_state_"+q.split()[0].lower()
 if q.startswith("DELETE FROM YOUTUBE_SNAPSHOTS") and "OLDER" in q:return "prune_intrahour"
 if q.startswith("DELETE FROM YOUTUBE_SNAPSHOTS"):return "prune_30d"
 if q.startswith("DELETE FROM YOUTUBE_VIDEO_METADATA"):return "prune_metadata"
 if q.startswith("INSERT INTO YOUTUBE_VIDEO_METADATA"):return "upsert_metadata"
 if q.startswith("INSERT INTO YOUTUBE_SNAPSHOTS"):return "upsert_snapshot"
 if q.startswith("INSERT INTO YOUTUBE_SNAPSHOT_PAYLOADS"):return "write_payload"
 if "WITH LATEST AS" in q and "ROW_NUMBER() OVER (PARTITION BY R.VIDEO_ID" in q:return "baseline_incremental"
 if "ROW_NUMBER() OVER" in q and "YOUTUBE_RANKINGS" in q:return "ranking_dedup"
 if q.startswith("SELECT VIDEO_ID, RANK, VIEWS, VIEWS_PER_HOUR, SAMPLE_COUNT"):return "previous_rankings"
 if q.startswith("SELECT ID, CAPTURED_AT") and "YOUTUBE_SNAPSHOTS" in q:return "previous_snapshot"
 if "YOUTUBE_PACKED_CHANNEL_BASELINES" in q:return "baseline_state_"+q.split()[0].lower()
 if "YOUTUBE_PACKED_SIGNAL_FEED" in q:return "signal_feed_"+q.split()[0].lower()
 if "YOUTUBE_COLLECTOR_RUNS" in q:return "collector_runs_"+q.split()[0].lower()
 if "YOUTUBE_SNAPSHOTS" in q and "COUNT(" in q:return "snapshot_count"
 return "other_"+(q.split()[0].lower() if q.split() else "unknown")
rows=[]
for r in profile:
 rows.append({"label":label(r.get("query")),"estimated_reads":r.get("rows_read",0),"estimated_writes":r.get("rows_written",0),"executions":r.get("executions",0),"duration_ms":r.get("total_duration_ms",0)})
print("TARGET_STATEMENT_PROFILE",json.dumps({"window":"2026-12-25T07:59:30Z–08:05:00Z","count":len(rows),"by_reads":sorted(rows,key=lambda r:r["estimated_reads"] or 0,reverse=True)[:15],"by_writes":sorted(rows,key=lambda r:r["estimated_writes"] or 0,reverse=True)[:15]}),flush=True)


for region in ("KR","US","JP"):
 results=api("POST",f"/d1/database/{target}/query",{"sql":"SELECT as_of,attempted_slot,result_json FROM youtube_packed_validation_rollups WHERE region=?","params":[region]})
 assert len(results)==1 and results[0].get("success") is True
 r=results[0];rows=r["results"];meta=r["meta"]
 assert len(rows)==1 and meta["rows_read"]<=2 and meta["rows_written"]==0
 value=json.loads(rows[0]["result_json"])
 print("REAL_ROLLUP_LIVE_DB",json.dumps({"region":region,"as_of":rows[0]["as_of"],"attempted_slot":rows[0]["attempted_slot"],"observed":value["observedSignals"],"read":meta["rows_read"],"first_rollup_refreshed":region=="JP" and rows[0]["as_of"]>=SLOT}),flush=True)
assert verified
