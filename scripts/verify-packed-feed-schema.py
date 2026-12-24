#!/usr/bin/env python3
"""Create only the recovered packed DB signal-feed tables, verify actual churn query."""
import json, re, runpy, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(ROOT/"scripts/seed-packed-baselines.py"))
api,query=m["api"],m["query"]
dbs=api("GET","?per_page=100")
targets=[x for x in dbs if x["name"]==m["TARGET"]]
sources=[x for x in dbs if x["name"]==m["SOURCE"]]
if len(targets)!=1 or len(sources)!=1:raise RuntimeError("Expected exact recovery database")
db=targets[0]["uuid"]
if not m["UUID"].fullmatch(db) or db==sources[0]["uuid"]:raise RuntimeError("Invalid target")
types,_=query(db,"SELECT name,type FROM sqlite_master WHERE name IN ('youtube_rankings','youtube_packed_channel_baselines','youtube_video_metadata_video_id_idx')")
if {x["name"]:x["type"] for x in types}!={"youtube_rankings":"view","youtube_packed_channel_baselines":"table","youtube_video_metadata_video_id_idx":"index"}:raise RuntimeError("Expected packed read models not verified")
for stmt in (ROOT/"db/packed-signal-feed-schema.sql").read_text().split(";"):
    if stmt.strip():query(db,stmt)
types,_=query(db,"SELECT name,type FROM sqlite_master WHERE name IN ('youtube_packed_signal_feeds','youtube_packed_signal_feed_chunks')")
if len(types)!=2 or any(x["type"]!="table" for x in types):raise RuntimeError("Expected signal feed schema missing")
source=(ROOT/"worker/packed-aggregate-queries.ts").read_text()
sql=re.search(r"export const PACKED_CHURN_SQL=\x60([\s\S]+?)\x60;",source).group(1)
rows,reads=query(db,sql,("KR",int(time.time())-7*86400))
prev=None;points=0
for x in rows:
    now=set(json.loads(x["video_ids"]))
    if prev is not None:points+=1;len(now-prev);len(prev-now)
    prev=now
if not points:raise RuntimeError("No real historical churn points")
print("CHURN_VERIFIED",json.dumps({"region":"KR","points":points,"rows_read":reads,"prior_preflight_rows_read":437833}))
inventory,rd=query(db,"SELECT region,COUNT(*) AS snapshots,MAX(captured_at) AS last_capture FROM youtube_snapshots GROUP BY region")
print("PACKED_FEED_READY",json.dumps({"tables":2,"inventory":inventory,"inventory_rows_read":rd}))
