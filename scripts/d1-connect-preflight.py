#!/usr/bin/env python3
"""Read-only preflight of the verified packed D1 and existing Workers Build settings.
Only fixed booleans, public config key names, aggregate read counts and safe SQL planner categories are logged.
"""
import json, os, sys, urllib.request, urllib.error, time
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
SOURCE=None
TARGET=None
NAME="pulsetube-radar"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
def api(method,path,body=None):
    token=os.environ.get("CLOUDFLARE_D1_RECOVERY_TOKEN")
    if not token:raise ValueError("Recovery secret missing")
    req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=50) as response:payload=json.load(response)
    except urllib.error.HTTPError as e:raise ValueError(f"Cloudflare {method} HTTP {e.code} for {path.split('/')[1]}") from None
    if payload.get("success") is not True:raise ValueError(f"Cloudflare {method} returned unsuccessful response")
    return payload["result"]
def identify_databases():
    global SOURCE,TARGET
    rows=api("GET","/d1/database?per_page=100")
    def exact(name):
        match=[x for x in rows if x.get("name")==name]
        if len(match)!=1:raise ValueError("Cannot identify documented database")
        return match[0]["uuid"]
    SOURCE=exact("pulsetube-radar-history")
    TARGET=exact("pulsetube-radar-history-packed-recovery-20261224")
    if SOURCE==TARGET:raise ValueError("Source and staging must differ")
def read_config():
    scripts=api("GET","/workers/scripts")
    worker=[x for x in scripts if x.get("id")==NAME]
    if len(worker)!=1 or not worker[0].get("tag"):raise ValueError("Could not uniquely identify Worker tag")
    config=api("GET","/builds/workers/"+worker[0]["tag"])
    prod=config.get("production_settings") or {}
    preview=config.get("previews_base_config") or {}
    repo=config.get("git_repository") or {}
    def val(obj,k):
        found=(obj.get("environment_variables") or {}).get(k)
        return found.get("value") if isinstance(found,dict) else found
    deployments=api("GET","/workers/scripts/"+NAME+"/deployments")
    live=(deployments.get("deployments") or [])[0]["versions"]
    if len(live)!=1 or live[0].get("percentage")!=100:raise ValueError("Live Worker has split traffic; inspect before proceeding")
    version=api("GET","/workers/scripts/"+NAME+"/versions/"+live[0]["version_id"])
    bindings=(version.get("resources") or {}).get("bindings") or []
    print("Live version verified using active deployment, not latest uploaded preview.",flush=True)
    db=[x for x in bindings if x.get("name")=="DB" and x.get("type")=="d1"]
    layout=[x for x in bindings if x.get("name")=="RADAR_STORAGE_LAYOUT"]
    report={"worker_found":True,"build_config_found":True,"production_branch_is_main":repo.get("branch")=="main",
      "production_legacy_var_present":"D1_DATABASE_ID" in (prod.get("environment_variables") or {}),
      "production_legacy_var_matches_source":val(prod,"D1_DATABASE_ID")==SOURCE,
      "production_packed_var_set":bool(val(prod,"RADAR_PACKED_D1_DATABASE_ID")),
      "preview_packed_var_set":bool(val(preview,"RADAR_PACKED_D1_DATABASE_ID")),
      "production_runtime_binding_matches_source":len(db)==1 and (SOURCE in (db[0].get("id"),db[0].get("database_id"))),
      "production_layout_is_packed":len(layout)==1 and layout[0].get("text")=="packed-v1",
      "youtube_secret_present":any(x.get("name")=="YT_API_KEY" and x.get("type")=="secret_text" for x in bindings),
      "previews_enabled":config.get("previews_enabled"),
      "preview_command_is_legacy":bool(preview.get("deploy_command") and "versions upload" in preview.get("deploy_command",""))}
    print("CONFIG",json.dumps(report,sort_keys=True),flush=True)
    if not report["production_runtime_binding_matches_source"] or report["production_layout_is_packed"] or report["production_packed_var_set"]:
        raise ValueError("Existing production binding differs from safe rollback baseline")
def query(sql,params=()):
    assert sql.lstrip().upper().startswith(("SELECT","EXPLAIN","WITH"))
    result=api("POST",f"/d1/database/{TARGET}/query",{"sql":sql,"params":list(params)})
    if len(result)!=1 or result[0].get("success") is not True:raise ValueError("Staging read verification failed")
    data=result[0]
    return data["results"],data.get("meta") or {}
def run_reads():
    db=api("GET","/d1/database/"+TARGET)
    if db.get("name")!="pulsetube-radar-history-packed-recovery-20261224" or not 0<db.get("file_size",0)<350000000:
        raise ValueError("Verified staging database does not match")
    scopes,meta=query("SELECT region,scope,MAX(captured_bucket) AS bucket FROM youtube_snapshots GROUP BY region,scope")
    if len(scopes)!=27 or len({(r["region"],r["scope"]) for r in scopes})!=27:raise ValueError("Not all 27 historical scopes found")
    reads=meta.get("rows_read",0);count=0;max_read=0
    for scope in scopes:
        s,m=query("SELECT id,captured_at,item_count FROM youtube_snapshots WHERE region=? AND scope=? AND captured_bucket<? ORDER BY captured_bucket DESC LIMIT 1",(scope["region"],scope["scope"],scope["bucket"]+1))
        reads+=m.get("rows_read",0)
        if len(s)!=1:raise ValueError("Latest staged snapshot missing")
        rows,m=query("SELECT video_id,rank,views,views_per_hour,sample_count FROM youtube_rankings WHERE snapshot_id=?",(s[0]["id"],))
        q=m.get("rows_read",0); reads+=q;max_read=max(max_read,q);count+=len(rows)
        if len(rows)!=s[0]["item_count"]:raise ValueError("Latest staged snapshot count mismatch")
        if reads>150000:raise ValueError("Read safety budget exceeded")
    print("COLLECTOR_READS",json.dumps({"scopes":len(scopes),"rankings":count,"rows_read_total":reads,"max_rankings_read":max_read,"size_bytes":db["file_size"]}),flush=True)
    latest,m=query("SELECT MAX(captured_at) AS at FROM youtube_snapshots WHERE region='KR'")
    at=latest[0]["at"]
    baseline="""WITH latest_video AS (
         SELECT r.channel, r.video_id, r.views_per_hour,
                ROW_NUMBER() OVER (PARTITION BY r.video_id ORDER BY s.captured_at DESC) AS video_priority
         FROM youtube_snapshots s JOIN youtube_rankings r ON r.snapshot_id=s.id
         WHERE s.region=? AND s.captured_at>=? AND s.captured_at<=?
       ) SELECT channel,AVG(views_per_hour) AS baseline_velocity,COUNT(*) AS baseline_videos
         FROM latest_video WHERE video_priority=1 GROUP BY channel"""
    plan,_=query("EXPLAIN QUERY PLAN "+baseline,("KR",at-30*86400,at))
    details=[row.get("detail","") for row in plan]
    safe=any("SEARCH m" in l for l in details) and not any("SCAN m" in l for l in details)
    print("BASELINE_PLAN",json.dumps({"metadata_index_lookup":safe,"plan_steps":len(details),"snapshot_index_lookup":any("SEARCH s" in l for l in details),"payload_index_lookup":any("SEARCH p" in l for l in details)}),flush=True)
    if safe:
        result,m=query(baseline,("KR",at-30*86400,at))
        print("BASELINE_READ",json.dumps({"channels":len(result),"rows_read":m.get("rows_read"),"duration_ms":m.get("duration")}),flush=True)
    else:print("BASELINE_READ skipped: planner not bounded",flush=True)
if __name__=="__main__":
    try:
        identify_databases()
        read_config()
        run_reads()
    except Exception as e:
        print("Preflight stopped:",str(e) if isinstance(e,ValueError) else type(e).__name__,file=sys.stderr)
        sys.exit(1)
