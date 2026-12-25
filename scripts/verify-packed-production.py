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
# Only read D1; no schema or data changes.
target="05302800-b34f-4aa9-874b-f91c83fcf194"
def measured(sql,params=()):
 if not sql.lstrip().upper().startswith(("SELECT","WITH","EXPLAIN")):raise RuntimeError("read-only")
 res=api("POST",f"/d1/database/{target}/query",{"sql":sql,"params":list(params)})
 if len(res)!=1 or not res[0].get("success"):raise RuntimeError("query failed")
 obj=res[0]
 meta=obj.get("meta",{})
 return obj["results"],{k:meta.get(k) for k in ("rows_read","rows_written","duration")}
bounds,_=measured("SELECT captured_bucket,captured_at FROM youtube_packed_channel_baselines WHERE region=? ORDER BY captured_bucket DESC LIMIT 2",("KR",))
assert len(bounds)==2 and bounds[0]["captured_at"]>bounds[1]["captured_at"]
lo,hi=bounds[1]["captured_at"],bounds[0]["captured_at"]
base="""WITH latest AS (
 SELECT r.video_id,r.channel,r.views_per_hour,s.captured_at,
 ROW_NUMBER() OVER (PARTITION BY r.video_id ORDER BY s.captured_at DESC,
 CASE WHEN s.scope='all' THEN 0 ELSE 1 END,r.momentum_score DESC,r.rank ASC,s.scope ASC) n
 FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
 WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
 ) SELECT video_id,channel,views_per_hour,captured_at FROM latest WHERE n=1"""
new="""WITH candidates AS MATERIALIZED (
 SELECT s.captured_at,s.scope,p.rows_json FROM youtube_snapshots s
 JOIN youtube_snapshot_payloads p ON p.snapshot_id=s.id
 WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
 ), expanded AS (
 SELECT json_extract(m.metadata_json,'$[0]') video_id,
 json_extract(m.metadata_json,'$[2]') channel,
 json_extract(j.value,'$[7]') views_per_hour,c.captured_at,
 ROW_NUMBER() OVER (PARTITION BY json_extract(m.metadata_json,'$[0]') ORDER BY c.captured_at DESC,
 CASE WHEN c.scope='all' THEN 0 ELSE 1 END,json_extract(j.value,'$[13]') DESC,json_extract(j.value,'$[1]') ASC,c.scope ASC) n
 FROM candidates c CROSS JOIN json_each(c.rows_json) j
 CROSS JOIN youtube_video_metadata m WHERE m.id=json_extract(j.value,'$[0]')
 ) SELECT video_id,channel,views_per_hour,captured_at FROM expanded WHERE n=1"""
p=("KR",lo,hi)
a,ma=measured(base,p);b,mb=measured(new,p)
same=sorted(a,key=lambda x:x["video_id"])==sorted(b,key=lambda x:x["video_id"])
print("BASELINE_QUERY_COMPARISON",json.dumps({"region":"KR","elapsed_seconds":hi-lo,"old":ma,"new":mb,"size_old":len(a),"size_new":len(b),"identical":same}),flush=True)
assert same and len(a)>0
# Read-only query plans contain no data values.
for label,q in (("old",base),("new",new)):
 rows,_=measured("EXPLAIN QUERY PLAN "+q,p)
 print("BASELINE_QUERY_PLAN",json.dumps({"kind":label,"plan":[r.get("detail") for r in rows]}),flush=True)
