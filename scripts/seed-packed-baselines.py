#!/usr/bin/env python3
"""One-off, target-only baseline read-model initialization. Never touches legacy D1.
No keys, video metadata, or query responses are written to logs."""
import json, os, re, urllib.request, urllib.error
from pathlib import Path
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/d1/database"
TARGET="pulsetube-radar-history-packed-recovery-20261224"
SOURCE="pulsetube-radar-history"
ROOT=Path(__file__).resolve().parents[1]
DAY=86400
MAX_ROWS_READ=1_900_000
READS=0
UUID=re.compile(r'^[0-9a-f-]{36}$')

def api(method,path="",body=None):
    token=os.environ.get("CLOUDFLARE_D1_RECOVERY_TOKEN")
    if not token: raise RuntimeError("Recovery token unavailable")
    req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=95) as response: doc=json.load(response)
    except urllib.error.HTTPError as exc: raise RuntimeError(f"Cloudflare HTTP {exc.code}") from None
    if not doc.get("success"): raise RuntimeError("Cloudflare API rejected operation")
    return doc["result"]

def query(db,sql,params=()):
    global READS
    result=api("POST",f"/{db}/query",{"sql":sql,"params":list(params)})
    if not isinstance(result,list) or len(result)!=1 or not result[0].get("success"):
        raise RuntimeError("D1 query failed")
    part=result[0]; meta=part.get("meta") or {}
    rows=int(meta.get("rows_read",0)); READS+=rows
    return part.get("results",[]),rows

def combine(previous,recent,at):
    current={}
    for row in previous+recent:
        if len(row)!=4 or not isinstance(row[0],str) or not isinstance(row[1],str) or not isinstance(row[2],(int,float)) or not isinstance(row[3],int):
            raise RuntimeError("Unexpected baseline observation")
        if at-30*DAY<=row[3]<=at and (row[0] not in current or current[row[0]][3]<=row[3]): current[row[0]]=row
    sums={}
    for _,channel,velocity,_ in current.values():
        total,count=sums.get(channel,(0,0)); sums[channel]=(total+velocity,count+1)
    channels=[dict(channel=k,baseline_velocity=v[0]/v[1],baseline_videos=v[1]) for k,v in sorted(sums.items())]
    return list(current.values()),channels

# Deterministic ordering matches worker/packed-baseline.ts.
QUERY="""WITH latest AS (
 SELECT r.video_id,r.channel,r.views_per_hour,s.captured_at,
 ROW_NUMBER() OVER(PARTITION BY r.video_id ORDER BY s.captured_at DESC,
 CASE WHEN s.scope='all' THEN 0 ELSE 1 END,r.momentum_score DESC,r.rank ASC,s.scope ASC) n
 FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
 WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
 ) SELECT json_group_array(json_array(video_id,channel,views_per_hour,captured_at)) AS state_json
 FROM latest WHERE n=1"""

def seed(db):
    schema=(ROOT/"db"/"packed-baseline-schema.sql").read_text()
    query(db,schema)
    for region in ("KR","JP","US"):
        cohorts,_=query(db,"""SELECT captured_bucket,MAX(captured_at) captured_at,COUNT(DISTINCT scope) scopes
          FROM youtube_snapshots WHERE region=? GROUP BY captured_bucket ORDER BY captured_bucket DESC""",(region,))
        if not cohorts: raise RuntimeError(f"{region}: no historical cohort")
        latest=cohorts[0]
        newest_complete=next((c for c in cohorts if c["scopes"]==9),None)
        candidates=[latest] if newest_complete is None or newest_complete==latest else [newest_complete,latest]
        for cohort in candidates:
            at=cohort["captured_at"]; bucket=cohort["captured_bucket"]
            existing,rd=query(db,"SELECT length(state_json) size,length(channels_json) channels_size FROM youtube_packed_channel_baselines WHERE region=? AND captured_bucket=? AND captured_at=?",(region,bucket,at))
            if existing:
                print("SEED_ALREADY_PRESENT",json.dumps({"region":region,"bucket":bucket,"rows_read":rd,"state_bytes":existing[0]["size"]})); continue
            if READS>=MAX_ROWS_READ: raise RuntimeError("Seed read-budget stop; verify daily D1 quota before continuing")
            prev,_=query(db,"SELECT captured_at,state_json FROM youtube_packed_channel_baselines WHERE region=? AND captured_bucket<? ORDER BY captured_bucket DESC LIMIT 1",(region,bucket))
            frm=max(at-30*DAY,prev[0]["captured_at"] if prev else at-30*DAY)
            values,reads=query(db,QUERY,(region,frm,at))
            prior=json.loads(prev[0]["state_json"]) if prev else []
            data=json.loads(values[0]["state_json"])
            state,channels=combine(prior,data,at)
            if not state or not channels: raise RuntimeError(f"{region}: no real baseline observations")
            s=json.dumps(state,ensure_ascii=False,separators=(",",":")); c=json.dumps(channels,ensure_ascii=False,separators=(",",":"))
            size=len((s+c).encode())
            if size>1_800_000: raise RuntimeError("Baseline row exceeds conservative size budget")
            query(db,"""INSERT INTO youtube_packed_channel_baselines(region,captured_bucket,captured_at,state_json,channels_json) VALUES(?,?,?,?,?)
             ON CONFLICT(region,captured_bucket) DO UPDATE SET captured_at=excluded.captured_at,state_json=excluded.state_json,channels_json=excluded.channels_json""",(region,bucket,at,s,c))
            verify,lookup_reads=query(db,"SELECT channels_json FROM youtube_packed_channel_baselines WHERE region=? AND captured_bucket=? AND captured_at=?",(region,bucket,at))
            if len(verify)!=1 or json.loads(verify[0]["channels_json"])!=channels: raise RuntimeError("Stored baseline differs from seed")
            print("SEED_VERIFIED",json.dumps({"region":region,"bucket":bucket,"captured_at":at,"scopes":cohort["scopes"],"videos":len(state),"channels":len(channels),"state_and_summary_bytes":size,"seed_rows_read":reads,"lookup_rows_read":lookup_reads,"cumulative_rows_read":READS}),flush=True)
    print("SEED_COMPLETE",json.dumps({"cumulative_rows_read":READS}),flush=True)

def main():
    dbs=api("GET","?per_page=100")
    targets=[x for x in dbs if x.get("name")==TARGET]
    sources=[x for x in dbs if x.get("name")==SOURCE]
    if len(targets)!=1 or len(sources)!=1: raise RuntimeError("Expected source and recovery DB not found uniquely")
    target=targets[0]["uuid"]
    if not UUID.fullmatch(target) or target==sources[0]["uuid"]: raise RuntimeError("Target is not a separate valid database")
    tables,_=query(target,"SELECT name,type FROM sqlite_master WHERE name IN ('youtube_rankings','youtube_snapshot_payloads','youtube_video_metadata')")
    if {x["name"]:x["type"] for x in tables}!={"youtube_rankings":"view","youtube_snapshot_payloads":"table","youtube_video_metadata":"table"}:
        raise RuntimeError("Refusing to seed an unverified non-packed layout")
    seed(target)
if __name__=="__main__":
    main()
