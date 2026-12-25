#!/usr/bin/env python3
"""Read-only verification of activated packed Worker and first real scheduled collection.
Safe to rerun after 23:00 KST. No data, credentials, or raw errors in logs."""
import datetime,json,os,time,urllib.request,urllib.error,urllib.parse
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
COMMIT="ce99a9c05c0cb86710d53b3ea294f401ceba2a29"
SLOT=int(datetime.datetime.fromisoformat("2026-12-25T06:00:00+00:00").timestamp())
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

target="05302800-b34f-4aa9-874b-f91c83fcf194"
def label(q):
 q=" ".join((q or "").upper().split())
 if "WITH DEDUPED AS" in q and "TAGS_JSON" in q and "PARTITION BY S.CAPTURED_BUCKET" in q:return "rising_keywords"
 if "OBSERVED_SIGNALS" in q and ("TOP10_AT" in q or "SIGNAL_CANDIDATES" in q):return "signal_validation"
 if "CAPTURED_HOUR" in q and "CATEGORY_NAME" in q:return "category_trends"
 if "VIDEO_IDS" in q or "HOUR_CANDIDATES" in q:return "churn_or_packed_ids"
 if "RANKED_POINTS" in q or ("YOUTUBE_SNAPSHOT_PAYLOADS" in q and "MATCHED" in q):return "history_or_packed_lookup"
 if "WITH LATEST AS" in q and "PARTITION BY R.VIDEO_ID" in q:return "baseline_incremental"
 if "WITH DEDUPED AS" in q:return "latest_signals"
 if "YOUTUBE_COLLECTOR_RUNS" in q:return "collector_status"
 if "YOUTUBE_SNAPSHOTS" in q and "SNAPSHOT_COUNT" in q:return "storage_status"
 if "YOUTUBE_PACKED_SIGNAL_FEED" in q:return "packed_feed"
 if "YOUTUBE_PACKED_CHANNEL_BASELINES" in q:return "packed_baseline"
 if "YOUTUBE_VIDEO_METADATA" in q:return "metadata"
 if "YOUTUBE_SNAPSHOT_PAYLOADS" in q:return "payload"
 if "YOUTUBE_SNAPSHOTS" in q:return "snapshot"
 return "other"
for title,start,end in [("idle_25m","2026-12-25T05:30:00Z","2026-12-25T05:55:00Z"),("optimized_collection","2026-12-25T05:59:30Z","2026-12-25T06:05:00Z"),("past_6h","2026-12-25T00:00:00Z","2026-12-25T06:10:00Z")]:
 p=urllib.parse.urlencode({"database_id":target,"since":start,"until":end,"order_by":"rows_read","limit":100})
 r=api("GET","/d1/insights/queries?"+p)
 records=[{"label":label(z.get("query")),"reads":z.get("rows_read",0),"writes":z.get("rows_written",0),"execs":z.get("executions",0)} for z in r]
 print("QUERY_SHAPES",json.dumps({"window":title,"count":len(records),"top":sorted(records,key=lambda x:x["reads"] or 0,reverse=True)[:20]}),flush=True)
