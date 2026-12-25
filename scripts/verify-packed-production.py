#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="56d0670df0fb650275e394de4e1ee1b85da4081a"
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

workers=api("GET","/workers/scripts")
w=[x for x in workers if x.get("id")==NAME]
if len(w)!=1:raise RuntimeError("Expected Worker not found")
for _ in range(30):
 builds=api("GET",f"/builds/workers/{w[0]['tag']}/builds?per_page=50")
 matches=[b for b in builds if (b.get("build_trigger_metadata") or {}).get("commit_hash")=="7f86b537864f67f82fb15cd2230c96bf7800c757" and (b.get("build_trigger_metadata") or {}).get("branch")=="feat/radar-discovery-raw-live"]
 if matches:
  b=matches[0];outcome=b.get("build_outcome")
  print("DISCOVERY_PREVIEW_BUILD",json.dumps({"status":b.get("status"),"outcome":outcome}),flush=True)
  if outcome=="success":break
  if outcome:raise RuntimeError("Preview build failed")
 time.sleep(10)
else:raise RuntimeError("Preview build pending")
