#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="970bd8e456eedddbe04bf2cdeb789eea8cb4c7b7"
SLOT=int(datetime.datetime.fromisoformat("2026-12-24T14:00:00+00:00").timestamp())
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
   if len(d)==1 and target in (d[0].get("database_id"),d[0].get("id")) and layout=="packed-v1":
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
details=api("GET","/d1/database/"+target)
print("ACTIVE_PACKED_PRODUCTION",json.dumps({"worker_version":version.get("id"),"original_db_preserved":True,"packed_binding":True,"layout":"packed-v1","youtube_secret_present":yt,"opportunity_gate_disabled":policy!="1","target_size_bytes":details.get("file_size")}),flush=True)
inventory=query(target,"SELECT region,COUNT(*) snapshots,MAX(captured_at) latest_capture FROM youtube_snapshots GROUP BY region")
print("TARGET_DATA_INVENTORY",json.dumps(inventory),flush=True)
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
