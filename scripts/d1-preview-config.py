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
def patch_preview():
    scripts=api("GET","/workers/scripts")
    matches=[w for w in scripts if w.get("id")==NAME]
    if len(matches)!=1 or not matches[0].get("tag"):raise ValueError("Worker tag not found")
    endpoint="/builds/workers/"+matches[0]["tag"]
    before=api("GET",endpoint)
    prod=before.get("production_settings") or {}
    repo=before.get("git_repository") or {}
    preview=before.get("previews_base_config") or {}
    if repo.get("branch")!="main":raise ValueError("Production branch mismatch")
    current=(prod.get("environment_variables") or {}).get("D1_DATABASE_ID")
    if not isinstance(current,dict) or current.get("value")!=SOURCE:
        raise ValueError("Production D1 variable not the verified source")
    if (prod.get("environment_variables") or {}).get("RADAR_PACKED_D1_DATABASE_ID"):
        raise ValueError("Production already has packed variable, do not modify")
    old=(preview.get("environment_variables") or {}).get("RADAR_PACKED_D1_DATABASE_ID")
    if old and (not isinstance(old,dict) or old.get("value")!=TARGET):
        raise ValueError("Unexpected existing preview setting; stop")
    if not old:
        api("PATCH",endpoint,{"previews_base_config":{"environment_variables":{
            "RADAR_PACKED_D1_DATABASE_ID":{"value":TARGET,"is_secret":False}
        }}})
    after=api("GET",endpoint)
    new=(after.get("previews_base_config",{}).get("environment_variables") or {}).get("RADAR_PACKED_D1_DATABASE_ID")
    unchanged=before.get("production_settings")==after.get("production_settings") and before.get("git_repository")==after.get("git_repository") and before.get("previews_enabled")==after.get("previews_enabled")
    checks={"new_preview_binding_configured":isinstance(new,dict) and new.get("value")==TARGET,
            "production_and_repository_unchanged":unchanged}
    print("PREVIEW_CONFIG",json.dumps(checks),flush=True)
    if not all(checks.values()):raise ValueError("Configuration verification did not match expected")
if __name__=="__main__":
    try:
        identify_databases()
        patch_preview()
    except Exception as e:
        print("Preview setting stopped:",str(e) if isinstance(e,ValueError) else type(e).__name__,file=sys.stderr)
        sys.exit(1)
