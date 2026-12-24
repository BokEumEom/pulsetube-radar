#!/usr/bin/env python3
"""Read-only verification of the exact D1 preview build, active production unchanged."""
import json, os, time, urllib.error, urllib.request, urllib.parse, re
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
BRANCH="fix/radar-packed-d1-preview"
COMMIT="e5f64cd9ccf48ad1cd2770c6261f5d4ca37265fa"
def api(method,path,body=None):
 token=os.environ["CLOUDFLARE_D1_RECOVERY_TOKEN"]
 req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,
  headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=45) as r: obj=json.load(r)
 except urllib.error.HTTPError as e:raise RuntimeError(f"Cloudflare HTTP {e.code} for {path.split('/')[1]}") from None
 if not obj.get("success"):raise RuntimeError("Cloudflare returned unsuccessful response")
 return obj["result"]
def get_build(tag):
 for _ in range(24):
  builds=api("GET",f"/builds/workers/{tag}/builds?per_page=50")
  match=[b for b in builds if (b.get("build_trigger_metadata") or {}).get("commit_hash")==COMMIT and (b.get("build_trigger_metadata") or {}).get("branch")==BRANCH]
  if match:
   detail=api("GET","/builds/builds/"+match[0]["build_uuid"])
   status=detail.get("status");outcome=detail.get("build_outcome")
   print("PREVIEW_BUILD",json.dumps({"status":status,"outcome":outcome}),flush=True)
   if outcome=="success":return detail
   if outcome and outcome!="success":raise RuntimeError("Exact preview build did not succeed")
  time.sleep(10)
 raise RuntimeError("Exact preview build not finished")
def query(db,sql,params=()):
 res=api("POST",f"/d1/database/{db}/query",{"sql":sql,"params":list(params)})
 if len(res)!=1 or not res[0].get("success"):raise RuntimeError("Target verification SQL failed")
 return res[0]["results"]
def public(base,path,expect=200):
 try:
  with urllib.request.urlopen(base+path,timeout=45) as r:
   if r.status!=expect:raise RuntimeError("Unexpected preview response")
   return json.load(r)
 except urllib.error.HTTPError as e:
  if e.code==expect:
   body=json.load(e);body["status"]=e.code;return body
  raise RuntimeError(f"Preview endpoint HTTP {e.code}: {path.split('?')[0]}") from None
def db_binding(version):
 rows=(version.get("resources") or {}).get("bindings") or []
 d=[x for x in rows if x.get("name")=="DB" and x.get("type")=="d1"]
 return (d[0].get("database_id") or d[0].get("id")) if len(d)==1 else None
def layout(version):
 return next((x.get("text") for x in (version.get("resources") or {}).get("bindings",[]) if x.get("name")=="RADAR_STORAGE_LAYOUT"),None)
ids=api("GET","/d1/database?per_page=100")
def exact(name):
 matches=[x for x in ids if x.get("name")==name]
 if len(matches)!=1:raise RuntimeError("Expected exact database name")
 return matches[0]["uuid"]
source=exact("pulsetube-radar-history")
target=exact("pulsetube-radar-history-packed-recovery-20261224")
assert source!=target
scripts=api("GET","/workers/scripts")
worker=[s for s in scripts if s.get("id")==NAME]
if len(worker)!=1:raise RuntimeError("Worker not found")
tag=worker[0]["tag"]
config=api("GET","/builds/workers/"+tag)
def var(cfg,name):
 v=(cfg.get("environment_variables") or {}).get(name)
 return v.get("value") if isinstance(v,dict) else v
if (config.get("git_repository") or {}).get("branch")!="main" or var(config.get("production_settings") or {},"D1_DATABASE_ID")!=source or var(config.get("production_settings") or {},"RADAR_PACKED_D1_DATABASE_ID"):
 raise RuntimeError("Production build settings no longer match approved legacy baseline")
if var(config.get("previews_base_config") or {},"RADAR_PACKED_D1_DATABASE_ID")!=target:
 raise RuntimeError("Packed preview environment variable missing")
deployment=api("GET",f"/workers/scripts/{NAME}/deployments")["deployments"][0]["versions"]
if len(deployment)!=1 or deployment[0].get("percentage")!=100:raise RuntimeError("Unexpected live traffic split")
live=api("GET",f"/workers/scripts/{NAME}/versions/"+deployment[0]["version_id"])
if db_binding(live)!=source or layout(live)=="packed-v1":raise RuntimeError("Production is not the known legacy binding")
detail=get_build(tag)
preview=(detail.get("preview_url") or "").rstrip("/")
url=urllib.parse.urlsplit(preview)
if url.scheme!="https" or not url.hostname.endswith("-pulsetube-radar.bokmail83.workers.dev") or url.path not in ("","/"):
 raise RuntimeError("Exact verified build preview URL unavailable")
prefix=url.hostname.split("-")[0]
version_verified=False
if re.fullmatch(r"[0-9a-f]{8}",prefix):
 versions=api("GET",f"/workers/scripts/{NAME}/versions?per_page=100")
 if isinstance(versions,dict):versions=versions.get("items",[])
 match=[v for v in versions if v.get("id","").startswith(prefix)]
 if len(match)!=1:raise RuntimeError("Preview version not uniquely identified")
 version=api("GET",f"/workers/scripts/{NAME}/versions/"+match[0]["id"])
 if db_binding(version)!=target or layout(version)!="packed-v1":raise RuntimeError("Preview version does not bind packed DB and layout")
 version_verified=True
elif url.hostname!=BRANCH.replace("/","-")+"-pulsetube-radar.bokmail83.workers.dev":
 raise RuntimeError("Unexpected exact-branch preview alias")
# Legacy Workers Builds may return a verified branch alias, not the version UUID.
# The target inventory and packed-only validation response below prove actual
# DB and runtime branch in that case, with no writes and no expensive bad query.
print("VERIFIED_PREVIEW_BUILD",json.dumps({"url":preview,"production_legacy":True,"version_id_binding_verified":version_verified}),flush=True)
expected=query(target,"SELECT region,COUNT(*) n,MAX(captured_at) captured FROM youtube_snapshots GROUP BY region")
for row in expected:
 result=public(preview,"/api/youtube/storage-status?region="+row["region"])
 if result.get("snapshotCount")!=row["n"] or result.get("enabled") is not True:raise RuntimeError("Preview inventory mismatch")
 print("PREVIEW_STORAGE",json.dumps({"region":row["region"],"snapshots":row["n"],"latest":result.get("latestCapturedAt")}),flush=True)
real=query(target,"""SELECT r.video_id FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
WHERE s.region='KR' AND s.scope='all' AND s.id=(SELECT id FROM youtube_snapshots WHERE region='KR' AND scope='all' ORDER BY captured_bucket DESC LIMIT 1) ORDER BY r.rank LIMIT 1""")
history=public(preview,"/api/youtube/history?region=KR&hours=720&videoId="+urllib.parse.quote(real[0]["video_id"]))
if not history.get("points"):raise RuntimeError("Preview historical data missing")
probe=public(preview,"/api/youtube/history?region=KR&hours=25&videoId=invalidvideo",400)
if probe.get("code")!="invalid_request" or probe.get("error")!="지원하지 않는 분석 기간입니다.":raise RuntimeError("Packed-only request path was not selected")
signal=public(preview,"/api/youtube/signals?region=KR")
gate=public(preview,"/api/youtube/opportunities",403)
print("PREVIEW_APIS",json.dumps({"history_points":len(history["points"]),"signals_captured_at":signal.get("capturedAt"),"opportunity_policy_gate":gate.get("status")==403 and gate.get("code")=="analytics_approval_required","preview_read_only_verified":True,"packed_layout_probe":True}),flush=True)
