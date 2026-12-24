#!/usr/bin/env python3
"""Production build setting change only, authorized by owner after preview.
Does not deploy Worker, modify runtime or write either D1 database."""
import json,os,urllib.request,urllib.error
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
NAME="pulsetube-radar"
KEY="RADAR_PACKED_D1_DATABASE_ID"
def api(method,path,body=None):
 token=os.environ["CLOUDFLARE_D1_RECOVERY_TOKEN"]
 req=urllib.request.Request(BASE+path,method=method,data=json.dumps(body).encode() if body is not None else None,
 headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=50) as r: doc=json.load(r)
 except urllib.error.HTTPError as e: raise RuntimeError(f"Cloudflare HTTP {e.code} for {path.split('/')[1]}") from None
 if not doc.get("success"):raise RuntimeError("Cloudflare API unsuccessful")
 return doc["result"]
def active():
 versions=api("GET",f"/workers/scripts/{NAME}/deployments")["deployments"][0]["versions"]
 if len(versions)!=1 or versions[0].get("percentage")!=100:raise RuntimeError("Live deployment is split")
 return versions[0]["version_id"],api("GET",f"/workers/scripts/{NAME}/versions/"+versions[0]["version_id"])
def binding(v):
 bindings=(v.get("resources") or {}).get("bindings") or []
 d=[x for x in bindings if x.get("name")=="DB" and x.get("type")=="d1"]
 lay=[x for x in bindings if x.get("name")=="RADAR_STORAGE_LAYOUT"]
 return (d[0].get("database_id") or d[0].get("id") if len(d)==1 else None,lay[0].get("text") if len(lay)==1 else None)
def var(cfg,k):
 v=(cfg.get("environment_variables") or {}).get(k);return v.get("value") if isinstance(v,dict) else v
def without_key(cfg):
 prod=dict(cfg or {})
 env=dict(prod.get("environment_variables") or {})
 env.pop(KEY,None);prod["environment_variables"]=env;return prod
rows=api("GET","/d1/database?per_page=100")
def exact(name):
 found=[x for x in rows if x.get("name")==name]
 if len(found)!=1:raise RuntimeError("Expected DB inventory not found uniquely")
 return found[0]["uuid"]
source=exact("pulsetube-radar-history")
target=exact("pulsetube-radar-history-packed-recovery-20261224")
if source==target:raise RuntimeError("Refusing same source and target")
d=api("GET","/d1/database/"+target)
if not 0<d.get("file_size",0)<350_000_000:raise RuntimeError("Target exceeds conservative database budget")
schema=api("POST",f"/d1/database/{target}/query",{"sql":"SELECT name,type FROM sqlite_master WHERE name IN ('youtube_rankings','youtube_packed_channel_baselines','youtube_video_metadata_video_id_idx','youtube_packed_signal_feeds','youtube_packed_signal_feed_chunks')"})
items=schema[0].get("results",[])
if {x["name"]:x["type"] for x in items}!={"youtube_rankings":"view","youtube_packed_channel_baselines":"table","youtube_video_metadata_video_id_idx":"index","youtube_packed_signal_feeds":"table","youtube_packed_signal_feed_chunks":"table"}:raise RuntimeError("Target read models incomplete")
scripts=api("GET","/workers/scripts");worker=[x for x in scripts if x.get("id")==NAME]
if len(worker)!=1 or not worker[0].get("tag"):raise RuntimeError("Could not uniquely find Worker")
endpoint="/builds/workers/"+worker[0]["tag"]
before=api("GET",endpoint)
prod=before.get("production_settings") or {}
preview=before.get("previews_base_config") or {}
if (before.get("git_repository") or {}).get("branch")!="main":raise RuntimeError("Production branch changed")
if var(prod,"D1_DATABASE_ID")!=source or var(preview,KEY)!=target:raise RuntimeError("Unexpected legacy or preview binding")
id_before,version=active()
if binding(version)[0]!=source or binding(version)[1]=="packed-v1":raise RuntimeError("Live legacy binding does not match verified original")
existing=var(prod,KEY)
if existing and existing!=target:raise RuntimeError("Unexpected production packed variable")
if not existing:
 api("PATCH",endpoint,{"production_settings":{"environment_variables":{KEY:{"value":target,"is_secret":False}}}})
after=api("GET",endpoint)
id_after,live=active()
checks={
 "production_packed_build_variable":var(after.get("production_settings") or {},KEY)==target,
 "all_other_production_settings_preserved":without_key(prod)==without_key(after.get("production_settings")),
 "preview_and_repository_preserved":before.get("previews_base_config")==after.get("previews_base_config") and before.get("git_repository")==after.get("git_repository") and before.get("previews_enabled")==after.get("previews_enabled"),
 "active_production_still_original":id_before==id_after and binding(live)[0]==source and binding(live)[1]!="packed-v1"
}
print("PRODUCTION_BUILD_SETTING",json.dumps(checks),flush=True)
if not all(checks.values()):raise RuntimeError("Post-update verification failed; do not merge")
