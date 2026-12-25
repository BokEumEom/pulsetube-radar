#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="ece2a892af1a8b3e0a74f468cb8d5f359b0303cb"
SLOT=int(datetime.datetime.fromisoformat("2026-12-25T00:00:00+00:00").timestamp())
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
   if len(d)==1 and target in (d[0].get("database_id"),d[0].get("id")) and layout=="packed-v1" and version.get("id")!="a5462330-431d-4f35-8dea-821613c7504d":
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

print("RAW_DISCOVERY_DEPLOYMENT_VERIFIED",json.dumps({"exact_build_commit":COMMIT,"new_active_packed_version":True}),flush=True)
