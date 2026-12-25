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
target="05302800-b34f-4aa9-874b-f91c83fcf194"
def measured(sql,params=()):
 if not sql.lstrip().upper().startswith(("SELECT","WITH","EXPLAIN")):raise RuntimeError("read-only")
 res=api("POST",f"/d1/database/{target}/query",{"sql":sql,"params":list(params)})
 if len(res)!=1 or not res[0].get("success"):raise RuntimeError("query failed")
 obj=res[0];m=obj.get("meta",{})
 return obj["results"],{k:m.get(k) for k in ("rows_read","rows_written","duration")}
now=int(datetime.datetime.fromisoformat("2026-12-25T02:00:24+00:00").timestamp())
q="""SELECT older.id FROM youtube_snapshots older
 WHERE older.captured_at < ? AND EXISTS (
 SELECT 1 FROM youtube_snapshots newer
 WHERE newer.region=older.region AND newer.scope=older.scope
 AND newer.captured_at > older.captured_at
 AND newer.captured_at < (CAST(older.captured_at / 3600 AS INTEGER) + 1) * 3600
 ) ORDER BY older.captured_at LIMIT ?"""
checks=[
 ("prune_duplicate_hour_candidates",q,(now-86400,27)),
 ("prune_expired_snapshots","SELECT id FROM youtube_snapshots WHERE captured_at < ? ORDER BY captured_at ASC LIMIT ?",(now-30*86400,27)),
 ("collector_status_latest_success","SELECT completed_at FROM youtube_collector_runs WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1",()),
 ("collector_status_latest_started","SELECT id,trigger,status,started_at,completed_at,scopes_total,scopes_succeeded,videos_collected,quota_units,error_summary FROM youtube_collector_runs ORDER BY started_at DESC LIMIT 1",()),
 ("storage_status_kr","SELECT COUNT(*) AS snapshot_count,MIN(captured_at) AS first_captured_at,MAX(captured_at) AS latest_captured_at FROM youtube_snapshots WHERE region=?",("KR",)),
 ("recent_payload_size","SELECT SUM(length(p.rows_json)) AS payload_chars,COUNT(*) n FROM youtube_snapshots s JOIN youtube_snapshot_payloads p ON p.snapshot_id=s.id WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?",("KR",now-60,now))
]
for label,q,p in checks:
 a,m=measured(q,p)
 print("READ_COST",json.dumps({"label":label,"metrics":m,"result_count":len(a),"payload_size":a[0] if label=="recent_payload_size" and a else None}),flush=True)
 plan,_=measured("EXPLAIN QUERY PLAN "+q,p)
 print("QUERY_PLAN",json.dumps({"label":label,"plan":[r.get("detail") for r in plan]}),flush=True)
