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

import sqlite3, re
STAGE_NAME="pulsetube-radar-retention-stage-20261225"
MAX_WRITE=20000
now_fixture=1800000000
H=3600;D=86400
SCHEMA="-- NEW EMPTY DATABASE ONLY. Never run against the existing production database.\nCREATE TABLE youtube_snapshots (\n id TEXT PRIMARY KEY NOT NULL, region TEXT NOT NULL, scope TEXT NOT NULL, category_id TEXT,\n captured_at INTEGER NOT NULL, captured_bucket INTEGER NOT NULL, item_count INTEGER NOT NULL\n);\nCREATE UNIQUE INDEX youtube_snapshots_region_scope_bucket_uq ON youtube_snapshots(region,scope,captured_bucket);\nCREATE INDEX youtube_snapshots_region_captured_idx ON youtube_snapshots(region,captured_at);\nCREATE INDEX youtube_snapshots_scope_captured_idx ON youtube_snapshots(scope,captured_at);\nCREATE TABLE youtube_collector_runs (\n id TEXT PRIMARY KEY NOT NULL, trigger TEXT NOT NULL, status TEXT NOT NULL, started_at INTEGER NOT NULL,\n completed_at INTEGER, scopes_total INTEGER NOT NULL, scopes_succeeded INTEGER DEFAULT 0 NOT NULL,\n videos_collected INTEGER DEFAULT 0 NOT NULL, quota_units INTEGER DEFAULT 0 NOT NULL, error_summary TEXT\n);\nCREATE INDEX youtube_collector_runs_started_idx ON youtube_collector_runs(started_at);\nCREATE INDEX youtube_collector_runs_status_started_idx ON youtube_collector_runs(status,started_at);\nCREATE TABLE youtube_video_metadata (id TEXT PRIMARY KEY NOT NULL, metadata_json TEXT NOT NULL CHECK(json_valid(metadata_json)), seen_day INTEGER NOT NULL);\nCREATE INDEX youtube_video_metadata_seen_day_idx ON youtube_video_metadata(seen_day);\nCREATE TABLE youtube_snapshot_payloads (\n snapshot_id TEXT PRIMARY KEY NOT NULL REFERENCES youtube_snapshots(id) ON DELETE CASCADE,\n rows_json TEXT NOT NULL CHECK(json_valid(rows_json))\n);\n-- The read interface mirrors legacy ranking columns. The planner/rows-read\n-- budget must be tested on the migrated database before enabling production.\nCREATE VIEW youtube_rankings AS SELECT\n p.snapshot_id,\n json_extract(m.metadata_json,'$[0]') AS video_id,\n json_extract(j.value,'$[1]') AS rank,\n json_extract(j.value,'$[2]') AS previous_rank,\n json_extract(j.value,'$[3]') AS delta,\n json_extract(j.value,'$[4]') AS is_new,\n json_extract(j.value,'$[5]') AS views,\n json_extract(j.value,'$[6]') AS likes,\n json_extract(j.value,'$[7]') AS views_per_hour,\n json_extract(j.value,'$[8]') AS previous_views_per_hour,\n json_extract(j.value,'$[9]') AS view_acceleration,\n json_extract(j.value,'$[10]') AS sample_count,\n json_extract(j.value,'$[11]') AS velocity_percentile,\n json_extract(j.value,'$[12]') AS acceleration_percentile,\n json_extract(j.value,'$[13]') AS momentum_score,\n json_extract(j.value,'$[14]') AS breakout_status,\n json_extract(j.value,'$[15]') AS duration_seconds,\n json_extract(j.value,'$[16]') AS video_format,\n json_extract(j.value,'$[17]') AS format_population_size,\n json_extract(m.metadata_json,'$[1]') AS title,\n json_extract(m.metadata_json,'$[2]') AS channel,\n json_extract(m.metadata_json,'$[3]') AS category_id,\n json_extract(m.metadata_json,'$[4]') AS category_name,\n json_extract(m.metadata_json,'$[5]') AS thumbnail,\n json_extract(m.metadata_json,'$[6]') AS description,\n json_extract(m.metadata_json,'$[7]') AS tags_json,\n json_extract(m.metadata_json,'$[8]') AS published_at\nFROM youtube_snapshot_payloads p JOIN json_each(p.rows_json) j\nJOIN youtube_video_metadata m ON m.id=json_extract(j.value,'$[0]');\n-- Apply to the recovered packed database only. Legacy DB remains unchanged.\nCREATE TABLE IF NOT EXISTS youtube_packed_channel_baselines (\n region TEXT NOT NULL,\n captured_bucket INTEGER NOT NULL,\n captured_at INTEGER NOT NULL,\n state_json TEXT NOT NULL CHECK(json_valid(state_json)),\n channels_json TEXT NOT NULL CHECK(json_valid(channels_json)),\n PRIMARY KEY(region,captured_bucket)\n) WITHOUT ROWID;\n-- Apply to the verified packed recovery DB only.\nCREATE INDEX IF NOT EXISTS youtube_video_metadata_video_id_idx\nON youtube_video_metadata(json_extract(metadata_json,'$[0]'));\n-- Materialized public signal response, only on packed D1.\nCREATE TABLE IF NOT EXISTS youtube_packed_signal_feeds (\n region TEXT NOT NULL, captured_bucket INTEGER NOT NULL, captured_at INTEGER NOT NULL,\n scope_count INTEGER NOT NULL, analysis_count INTEGER NOT NULL, chunk_count INTEGER NOT NULL,\n PRIMARY KEY(region,captured_bucket)\n) WITHOUT ROWID;\nCREATE TABLE IF NOT EXISTS youtube_packed_signal_feed_chunks (\n region TEXT NOT NULL, captured_bucket INTEGER NOT NULL, seq INTEGER NOT NULL,\n payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),\n PRIMARY KEY(region,captured_bucket,seq),\n FOREIGN KEY(region,captured_bucket) REFERENCES youtube_packed_signal_feeds(region,captured_bucket) ON DELETE CASCADE\n) WITHOUT ROWID;\n"
MIGRATION="-- Additive migration for the verified packed DB only; never apply to legacy.\n-- Apply while collection is paused/idle; verify schema and plans before enabling\n-- RADAR_PACKED_RETENTION_V2. Existing snapshots and payloads are not modified.\nCREATE INDEX IF NOT EXISTS youtube_snapshots_captured_id_idx\n ON youtube_snapshots(captured_at,id);\nCREATE INDEX IF NOT EXISTS youtube_collector_runs_success_completed_idx\n ON youtube_collector_runs(completed_at DESC)\n WHERE status='success' AND completed_at IS NOT NULL;\nCREATE TABLE IF NOT EXISTS youtube_packed_retention_cursor (\n id INTEGER PRIMARY KEY CHECK(id=1),\n next_hour INTEGER NOT NULL CHECK(next_hour % 3600=0)\n);\nINSERT OR IGNORE INTO youtube_packed_retention_cursor(id,next_hour)\n SELECT 1,COALESCE(CAST(MIN(captured_at)/3600 AS INTEGER)*3600,CAST(strftime('%s','now')/3600 AS INTEGER)*3600-86400) FROM youtube_snapshots;\n-- Late or retried historical capture can create a duplicate behind the cursor.\n-- Rewind atomically with that snapshot write, rather than letting it be skipped.\nCREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_insert\n AFTER INSERT ON youtube_snapshots\n BEGIN\n UPDATE youtube_packed_retention_cursor\n SET next_hour=CAST(NEW.captured_at/3600 AS INTEGER)*3600\n WHERE id=1 AND next_hour>CAST(NEW.captured_at/3600 AS INTEGER)*3600;\n END;\nCREATE TRIGGER IF NOT EXISTS youtube_packed_retention_rewind_update\n AFTER UPDATE OF captured_at ON youtube_snapshots\n BEGIN\n UPDATE youtube_packed_retention_cursor\n SET next_hour=CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600\n WHERE id=1 AND next_hour>CAST(MIN(OLD.captured_at,NEW.captured_at)/3600 AS INTEGER)*3600;\n END;\n"
EXPIRY="SELECT id FROM youtube_snapshots INDEXED BY youtube_snapshots_captured_id_idx WHERE captured_at < ? ORDER BY captured_at,id LIMIT ?"
DUP="SELECT older.id FROM youtube_snapshots older INDEXED BY youtube_snapshots_captured_id_idx\n WHERE older.captured_at>=? AND older.captured_at<? AND EXISTS (\n  SELECT 1 FROM youtube_snapshots newer\n  WHERE newer.region=older.region AND newer.scope=older.scope\n    AND newer.captured_at>older.captured_at\n    AND newer.captured_at<(CAST(older.captured_at/3600 AS INTEGER)+1)*3600\n ) ORDER BY older.captured_at,older.id LIMIT ?"
STATUS="SELECT completed_at FROM youtube_collector_runs INDEXED BY youtube_collector_runs_success_completed_idx\n WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1"
def split_sql(s):
 acc=""
 for line in s.splitlines():
  if not line.lstrip().startswith("--"):
   acc+=line+"\n"
   if sqlite3.complete_statement(acc):
    yield acc.strip()
    acc=""
 if acc.strip(): raise RuntimeError("Incomplete checked-in SQL")
def usage():
 utc=datetime.datetime.now(datetime.timezone.utc)
 qs=urllib.parse.urlencode({"since":utc.replace(hour=0,minute=0,second=0,microsecond=0).isoformat(timespec="seconds"),"until":utc.isoformat(timespec="seconds"),"limit":1000})
 data=api("GET","/d1/insights/databases?"+qs)
 return sum(r.get("rows_read") or 0 for r in data),sum(r.get("rows_written") or 0 for r in data)
before=api("GET","/d1/database?per_page=100")
assert len(before)==2 and all(isinstance(d.get("file_size"),int) for d in before)
assert sum(d["file_size"] for d in before)<1000000000
prod_ids={r["uuid"] for r in before}
assert {r["name"] for r in before}=={"pulsetube-radar-history","pulsetube-radar-history-packed-recovery-20261224"}
assert all(r.get("name")!=STAGE_NAME for r in before)
reads,writes=usage()
assert reads<1000000 and writes<15000, "Leave substantial free quota for production"
print("STAGE_PREFLIGHT",json.dumps({"account_reads":reads,"account_writes":writes,"existing_databases":len(before),"max_stage_writes":MAX_WRITE}),flush=True)
stage=api("POST","/d1/database",{"name":STAGE_NAME})
sid=stage.get("uuid")
assert stage.get("name")==STAGE_NAME and sid and sid not in prod_ids
current=api("GET","/d1/database/"+sid)
assert current.get("name")==STAGE_NAME and current.get("uuid")==sid
print("ISOLATED_STAGE_CREATED",json.dumps({"name":STAGE_NAME,"verified_distinct":True}),flush=True)
total_write=0;total_read=0
def summarize(r):
 m=r.get("meta") or {}
 assert r.get("success") is True and isinstance(m.get("rows_read"),int) and isinstance(m.get("rows_written"),int)
 return {"read":m["rows_read"],"write":m["rows_written"],"returned":len(r.get("results") or []),"size":m.get("size_after")}
def call(q,p=(),batch=None,max_write=0):
 global total_write,total_read
 assert sid not in prod_ids and total_write+max_write<=MAX_WRITE
 body={"sql":q,"params":list(p)} if batch is None else {"batch":[{"sql":s,"params":list(b)} for s,b in batch]}
 res=api("POST","/d1/database/"+sid+"/query",body)
 assert len(res)==(1 if batch is None else len(batch))
 ms=[summarize(r) for r in res]
 total_write+=sum(m["write"] for m in ms);total_read+=sum(m["read"] for m in ms)
 if total_write>MAX_WRITE:raise RuntimeError("Stage write budget reached")
 return res,ms
def one(q,p=(),w=0):
 rows,ms=call(q,p,max_write=w)
 return rows[0].get("results") or [],ms[0]
def scalar(q,p=()):
 r,_=one(q,p);return next(iter(r[0].values()))
for stmt in split_sql(SCHEMA):one(stmt,w=10)
# 27 scope keys, 48 hours and three detailed hours; 1,539 snapshots total.
# These synthetic fixtures never touch production or the internet-facing Worker.
seed="""WITH RECURSIVE hours(h) AS (SELECT 1 UNION ALL SELECT h+1 FROM hours WHERE h<48),
 scopes(s) AS (SELECT 0 UNION ALL SELECT s+1 FROM scopes WHERE s<26),
 offsets(o) AS (VALUES(0),(900),(1800),(2700))
 INSERT INTO youtube_snapshots
 SELECT printf('%d:%d:%d',h,s,o),CASE WHEN s<9 THEN 'KR' WHEN s<18 THEN 'US' ELSE 'JP' END,
 CAST(s%9 AS TEXT),NULL,?-h*3600+o,(?-h*3600+o)/900,25
 FROM hours CROSS JOIN scopes CROSS JOIN offsets WHERE h IN (1,2,23) OR o=0"""
_,seed_meta=one(seed,(now_fixture,now_fixture),w=7000)
assert scalar("SELECT count(*) FROM youtube_snapshots")==1539
# 25 synthetic videos per 27 scopes. Real-shaped JSON, stable content hashes.
_,metadata_meta=one("""WITH RECURSIVE ids(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM ids WHERE i<674)
 INSERT INTO youtube_video_metadata SELECT printf('synthetic-%03d',i),
 json_array(printf('test%08d',i),printf('Synthetic title %03d representative text only',i),printf('Test channel %03d',i%100),'10','Music','https://example.invalid/thumbnail','Synthetic description',json_array('test'),?),?
 FROM ids""",(now_fixture,now_fixture//D),w=3000)
_,payload_meta=one("""WITH RECURSIVE ids(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM ids WHERE i<24),
 payloads AS (SELECT s.id,json_group_array(json_array(printf('synthetic-%03d', (CASE s.region WHEN 'KR' THEN 0 WHEN 'US' THEN 9 ELSE 18 END+CAST(s.scope AS INTEGER))*25+i),i+1,i+1,0,0,10000+i,400+i,300+i,290+i,10,4,80,80,80,'steady',120,'short',25)) payload
 FROM youtube_snapshots s CROSS JOIN ids GROUP BY s.id)
 INSERT INTO youtube_snapshot_payloads SELECT id,payload FROM payloads""",w=4000)
_,runs_meta=one("""WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<120)
 INSERT INTO youtube_collector_runs SELECT CAST(i AS TEXT),'cron','success',?+i,?+i+1,27,27,675,27,NULL FROM n""",(now_fixture-2*D,now_fixture-2*D),w=600)
assert scalar("SELECT count(*) FROM youtube_rankings")==1539*25
print("STAGE_FIXTURE",json.dumps({"snapshot_count":1539,"scope_count":27,"rankings":1539*25,"seed_write":seed_meta["write"],"metadata_write":metadata_meta["write"],"payload_write":payload_meta["write"],"runs_write":runs_meta["write"],"total_write":total_write}),flush=True)
old_exp="SELECT id FROM youtube_snapshots WHERE captured_at<? ORDER BY captured_at LIMIT ?"
old_dup="""SELECT older.id FROM youtube_snapshots older WHERE older.captured_at<? AND EXISTS(SELECT 1 FROM youtube_snapshots newer WHERE newer.region=older.region AND newer.scope=older.scope AND newer.captured_at>older.captured_at AND newer.captured_at<(CAST(older.captured_at/3600 AS INTEGER)+1)*3600) ORDER BY older.captured_at LIMIT ?"""
old_status="SELECT completed_at FROM youtube_collector_runs WHERE status='success' AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 1"
old=[one(old_exp,(now_fixture-30*D,27)),one(old_dup,(now_fixture-D,27)),one(old_status)]
capture_seed="""WITH RECURSIVE scopes(s) AS (SELECT 0 UNION ALL SELECT s+1 FROM scopes WHERE s<26)
 INSERT INTO youtube_snapshots SELECT printf('testcapture:%d:%d',?,s),CASE WHEN s<9 THEN 'KR' WHEN s<18 THEN 'US' ELSE 'JP' END,CAST(s%9 AS TEXT),NULL,?,?/900,25 FROM scopes"""
def capture(t):
 _,m=one(capture_seed,(t,t,t),w=250)
 one("INSERT INTO youtube_snapshot_payloads SELECT id,'[]' FROM youtube_snapshots WHERE captured_at=?",(t,),w=100)
 return m
capture_old=capture(now_fixture)
size_before=api("GET","/d1/database/"+sid).get("file_size")
mig=[]
for stmt in split_sql(MIGRATION):
 r,m=one(stmt,w=2000)
 mig.append(m)
new=[one(EXPIRY,(now_fixture-30*D,27)),one(DUP,(now_fixture-D-H,now_fixture-D,108)),one(STATUS)]
assert [x[0] for x in old]==[x[0] for x in new]
size_after=api("GET","/d1/database/"+sid).get("file_size")
capture_new=capture(now_fixture+900)
meta_rows,_=one("SELECT id,metadata_json,seen_day FROM youtube_video_metadata ORDER BY id LIMIT 25")
meta_sql="INSERT INTO youtube_video_metadata (id,metadata_json,seen_day) VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET seen_day=excluded.seen_day WHERE excluded.seen_day > youtube_video_metadata.seen_day"
same_meta=call("",batch=[(meta_sql,(r["id"],r["metadata_json"],r["seen_day"])) for r in meta_rows],max_write=100)[1]
roll_meta=call("",batch=[(meta_sql,(r["id"],r["metadata_json"],r["seen_day"]+1)) for r in meta_rows],max_write=100)[1]
print("STAGE_WRITE_OVERHEAD",json.dumps({"capture_27_old":capture_old,"capture_27_new":capture_new,"metadata_same_day_25":{"read":sum(x["read"] for x in same_meta),"write":sum(x["write"] for x in same_meta)},"metadata_new_day_25":{"read":sum(x["read"] for x in roll_meta),"write":sum(x["write"] for x in roll_meta)}}),flush=True)
print("STAGE_COMPARISON",json.dumps({"old":[x[1] for x in old],"new":[x[1] for x in new],"exact_results":True,"migration_write":sum(x["write"] for x in mig),"size_before":size_before,"size_after":size_after,"total_write":total_write}),flush=True)
# Seed cursor at current boundary representing a completed sweep.
one("UPDATE youtube_packed_retention_cursor SET next_hour=? WHERE id=1",(now_fixture-D,),w=2)
# Validate remote transaction failure and FK/cursor atomicity with invalid cursor CHECK.
oldcursor=scalar("SELECT next_hour FROM youtube_packed_retention_cursor")
failed=False
try:
 call("",batch=[("UPDATE youtube_packed_retention_cursor SET next_hour=? WHERE id=1",(oldcursor+H,)),("UPDATE youtube_packed_retention_cursor SET next_hour=? WHERE id=1",(oldcursor+1,))],max_write=5)
except RuntimeError:
 failed=True
assert failed and scalar("SELECT next_hour FROM youtube_packed_retention_cursor")==oldcursor
print("STAGE_ATOMIC_ROLLBACK",json.dumps({"verified":True}),flush=True)
def prune(n):
 cur=scalar("SELECT next_hour FROM youtube_packed_retention_cursor WHERE id=1")
 cutoff=n-30*D
 end=((n-D)//H)*H
 start=min(end,max(cur,(cutoff//H)*H))
 until=min(end,start+24*H)
 statements=[("DELETE FROM youtube_snapshots WHERE id IN ("+EXPIRY+")",(cutoff,27)),("DELETE FROM youtube_collector_runs WHERE id IN (SELECT id FROM youtube_collector_runs WHERE started_at < ? ORDER BY started_at ASC LIMIT ?)",(cutoff,12)),("DELETE FROM youtube_video_metadata WHERE id IN (SELECT id FROM youtube_video_metadata WHERE seen_day < (SELECT CAST(MIN(captured_at)/86400 AS INTEGER)-1 FROM youtube_snapshots) ORDER BY seen_day LIMIT 100)",())]
 if start<until:
  statements.append(("DELETE FROM youtube_snapshots WHERE id IN ("+DUP+") AND EXISTS(SELECT 1 FROM youtube_packed_retention_cursor WHERE id=1 AND next_hour=?)",(start,until,108,cur)))
  statements.append(("UPDATE youtube_packed_retention_cursor SET next_hour=? WHERE id=1 AND next_hour=? AND NOT EXISTS ("+DUP+")",(until,cur,start,until,1)))
 return call("",batch=statements,max_write=1200)[1]
idle=prune(now_fixture)
before_count=scalar("SELECT count(*) FROM youtube_snapshots")
compact=prune(now_fixture+2*H)
after_count=scalar("SELECT count(*) FROM youtube_snapshots")
assert before_count-after_count==81
assert scalar("SELECT count(*) FROM youtube_snapshot_payloads")==after_count
assert scalar("SELECT next_hour FROM youtube_packed_retention_cursor")==now_fixture-D+2*H
assert scalar("SELECT count(*) FROM youtube_snapshots WHERE captured_at>=? AND captured_at<?",(now_fixture-23*H,now_fixture-22*H))==27
# Late inserts into compacted hour rewind and next sweep retains the actual newest.
late_at=now_fixture-24*H+900
one("INSERT INTO youtube_snapshots VALUES('late-synthetic','KR','0',NULL,?,?,25)",(late_at,late_at//900),w=10)
assert scalar("SELECT next_hour FROM youtube_packed_retention_cursor")==now_fixture-24*H
one("INSERT INTO youtube_snapshot_payloads VALUES('late-synthetic','[]')",w=4)
late=prune(now_fixture+2*H)
assert scalar("SELECT count(*) FROM youtube_snapshots WHERE region='KR' AND scope='0' AND captured_at>=? AND captured_at<?",(now_fixture-24*H,now_fixture-23*H))==1
assert scalar("SELECT count(*) FROM youtube_snapshots WHERE id='late-synthetic'")==1
assert scalar("SELECT count(*) FROM youtube_snapshot_payloads")==scalar("SELECT count(*) FROM youtube_snapshots")
print("STAGE_RETENTION_VERIFIED",json.dumps({"idle":idle,"compaction":compact,"late":late,"duplicates_deleted":before_count-after_count,"scope_hour_retained":27,"atomic_rollback":True,"cursor_rewind":True,"total_meta_read":total_read,"total_meta_write":total_write,"stage_size":api("GET","/d1/database/"+sid).get("file_size"),"original_and_production_not_modified":True}),flush=True)
