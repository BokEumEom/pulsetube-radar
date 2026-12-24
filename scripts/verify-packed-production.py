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

# Billing investigations do not query D1 itself. Retrieve only target DB's sampled
# statement profiles, no user values or raw SQL logs.
params=urllib.parse.urlencode({"database_id":target,"since":"2026-12-24T13:59:30Z","until":"2026-12-24T14:05:00Z","order_by":"rows_read","limit":100})
profile=api("GET","/d1/insights/queries?"+params)
def label(q):
 q=" ".join((q or "").upper().split())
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
print("TARGET_STATEMENT_PROFILE",json.dumps({"window":"2026-12-24T13:59:30Z–14:05:00Z","count":len(rows),"by_reads":sorted(rows,key=lambda r:r["estimated_reads"] or 0,reverse=True)[:15],"by_writes":sorted(rows,key=lambda r:r["estimated_writes"] or 0,reverse=True)[:15]}),flush=True)
