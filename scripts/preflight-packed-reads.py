#!/usr/bin/env python3
"""Target-only index and actual row-read measurements; no data or credentials printed."""
import json,re,runpy,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(ROOT/"scripts/seed-packed-baselines.py"))
api,query=m["api"],m["query"]
MAX_READ=950_000
reads_total=0
def q(db,label,sql,params=(),log=True):
 global reads_total
 if reads_total>MAX_READ:raise RuntimeError("Measured preflight read budget exceeded; stop further queries")
 rows,reads=query(db,sql,params);reads_total+=reads
 if log: print("READ_BUDGET",json.dumps({"query":label,"result_rows":len(rows),"rows_read":reads,"cumulative_rows_read":reads_total}),flush=True)
 return rows,reads
def sql(name,file):
 src=(ROOT/file).read_text()
 match=re.search(r"export const "+name+r"=\x60([\s\S]+?)\x60;",src)
 if not match:raise RuntimeError("SQL constant not found")
 return match.group(1)
dbs=api("GET","?per_page=100")
targets=[x for x in dbs if x["name"]==m["TARGET"]]
sources=[x for x in dbs if x["name"]==m["SOURCE"]]
if len(targets)!=1 or len(sources)!=1:raise RuntimeError("Expected exact recovery database")
db=targets[0]["uuid"]
if not m["UUID"].fullmatch(db) or db==sources[0]["uuid"]:raise RuntimeError("Invalid target")
types,_=q(db,"schema","SELECT name,type FROM sqlite_master WHERE name IN ('youtube_rankings','youtube_snapshot_payloads','youtube_packed_channel_baselines')")
if {x["name"]:x["type"] for x in types}!={"youtube_rankings":"view","youtube_snapshot_payloads":"table","youtube_packed_channel_baselines":"table"}:
 raise RuntimeError("Target not packed and seeded")
q(db,"create video expression index",(ROOT/"db/packed-read-index.sql").read_text())
plan,_=q(db,"video lookup plan","EXPLAIN QUERY PLAN SELECT id FROM youtube_video_metadata WHERE json_extract(metadata_json,'$[0]')=?",("not-a-real-video",))
if not any("youtube_video_metadata_video_id_idx" in x.get("detail","") for x in plan):raise RuntimeError("Video expression index not selected")
known,_=q(db,"latest real KR video","""SELECT r.video_id FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
 WHERE s.region='KR' AND s.scope='all' AND s.id=(SELECT id FROM youtube_snapshots WHERE region='KR' AND scope='all' ORDER BY captured_bucket DESC LIMIT 1)
 ORDER BY r.rank LIMIT 1""")
if not known:raise RuntimeError("No real video to measure")
ids,_=q(db,"metadata versions for known video","SELECT id FROM youtube_video_metadata WHERE json_extract(metadata_json,'$[0]')=?",(known[0]["video_id"],))
if not ids:raise RuntimeError("Missing metadata index result")
params=json.dumps([x["id"] for x in ids]);now=int(time.time())
history,history_reads=q(db,"history 30 days",sql("PACKED_HISTORY_SQL","worker/packed-history-lookup.ts"),("KR",now-30*86400,params,params))
if not history:raise RuntimeError("Known video history unexpectedly empty")
q(db,"unknown video indexed lookup","SELECT id FROM youtube_video_metadata WHERE json_extract(metadata_json,'$[0]')=?",("not-a-real-video",))
q(db,"churn 7 days",sql("PACKED_CHURN_SQL","worker/packed-aggregate-queries.ts"),("KR",now-7*86400))
q(db,"signal validation 7 days",sql("PACKED_VALIDATION_SQL","worker/packed-aggregate-queries.ts"),("KR",now-7*86400,now,now-12*3600,12*3600))
# Exact rising-keywords candidate SQL from worker source; never print payload.
source=(ROOT/"worker/youtube-store.ts").read_text()
start=source.index("WITH deduped AS (",source.index("export async function readRisingKeywords"))
end=source.index("`",start)
q(db,"rising keywords 24h",source[start:end],("KR",now-24*3600))
q(db,"rising keywords 7 days",source[start:end],("KR",now-7*86400))
start=source.index("WITH deduped AS (",source.index("export async function readLatestSignals"))
end=source.index("`",start)
cohort,_=q(db,"latest full KR cohort","SELECT captured_bucket,MAX(captured_at) captured_at FROM youtube_snapshots WHERE region='KR' GROUP BY captured_bucket HAVING COUNT(DISTINCT scope)=9 ORDER BY captured_bucket DESC LIMIT 1")
if not cohort:raise RuntimeError("No full cohort")
q(db,"latest signal ranking",source[start:end],("KR",cohort[0]["captured_bucket"]))
q(db,"baseline exact indexed lookup","SELECT channels_json FROM youtube_packed_channel_baselines WHERE region=? AND captured_bucket=? AND captured_at=?",("KR",cohort[0]["captured_bucket"],cohort[0]["captured_at"]))
print("PACKED_PREFLIGHT_COMPLETE",json.dumps({"cumulative_rows_read":reads_total,"history_points":len(history),"history_rows_read":history_reads,"index_selected":True}),flush=True)
