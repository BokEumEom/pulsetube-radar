#!/usr/bin/env python3
"""One-off approved D1 recovery. Exports only Radar tables, never writes the
source DB, verifies a local restore and copies to a new, separate packed DB.
Only encrypted backups/metadata may leave the private temporary runner.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ACCOUNT="28f5e0605e780c9c3db74e0611fff959"
BASE=f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/d1/database"
SOURCE_NAME="pulsetube-radar-history"
NEW_NAME="pulsetube-radar-history-packed-recovery-20261224"
LEGACY_TABLES=["youtube_snapshots","youtube_rankings","youtube_collector_runs"]
PACKED_TABLES=["youtube_snapshots","youtube_collector_runs","youtube_video_metadata","youtube_snapshot_payloads"]
CERT=ROOT/"scripts/recovery/backup-recipient.pem"
UUID_RE=re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_DB=350_000_000
MAX_ACCOUNT=5_000_000_000
MAX_EXPORT=2_000_000_000

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def api(method,path="",body=None):
    token=os.environ.get("CLOUDFLARE_D1_RECOVERY_TOKEN","")
    if not token: raise ValueError("Recovery secret not registered")
    # Do not print token, body, signed URLs or remote error messages.
    try:
        req=urllib.request.Request(BASE+path,method=method,
          data=json.dumps(body).encode() if body is not None else None,
          headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
        with urllib.request.build_opener(NoRedirect).open(req,timeout=55) as response:
            result=json.load(response)
    except urllib.error.HTTPError as exc: raise ValueError(f"Cloudflare {method} HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError): raise ValueError(f"Cloudflare {method} unavailable") from None
    if result.get("success") is not True:
        codes=[x.get("code") for x in result.get("errors",[]) if isinstance(x.get("code"),int)]
        raise ValueError(f"Cloudflare {method} failed (codes {codes})")
    return result["result"]

def databases():
    records=api("GET","?per_page=100")
    if not isinstance(records,list): raise ValueError("Database inventory unavailable")
    for item in records:
        if not isinstance(item.get("file_size"),int):
            uid=item.get("uuid","")
            if not UUID_RE.fullmatch(uid):raise ValueError("Unrecognized database ID")
            detail=api("GET","/"+uid)
            item["file_size"]=detail.get("file_size")
    return records

def select_source(records):
    found=[x for x in records if x.get("name")==SOURCE_NAME]
    if len(found)!=1:raise ValueError("Could not uniquely identify documented production D1")
    if not UUID_RE.fullmatch(found[0].get("uuid","")): raise ValueError("Invalid source database ID")
    if any(x.get("name")==NEW_NAME for x in records):raise ValueError("Staging name exists; confirm before reusing")
    if len(records)>=10:raise ValueError("No spare D1 slot under free plan")
    if any(not isinstance(x.get("file_size"),int) or x["file_size"]<0 for x in records):
        raise ValueError("Could not verify all database sizes")
    if sum(x["file_size"] for x in records)+MAX_DB>MAX_ACCOUNT:
        raise ValueError("Insufficient account storage headroom for a new D1")
    return found[0]

def export_url(call,source_id,pause=time.sleep):
    path=f"/{source_id}/export"
    result=call("POST",path,{"output_format":"polling","dump_options":{"compatibility":"sqlite3_cli_only","tables":LEGACY_TABLES}})
    for attempt in range(240):
        if result.get("status")=="complete" and result.get("success") is not False:
            url=(result.get("result") or {}).get("signed_url","")
            if urllib.parse.urlparse(url).scheme!="https": raise ValueError("Missing valid export download")
            return url
        if result.get("status")!="active" or result.get("success") is False or not result.get("at_bookmark"):
            status=result.get("status")
            status=status if status in ("active","complete","error") else "missing-or-unrecognized"
            inner=result.get("success")
            outcome="true" if inner is True else "false" if inner is False else "missing"
            # Cloudflare documents the inner success field as optional.
            # Never publish raw remote messages, bookmarks or URLs in public CI.
            error=str(result.get("error") or "").lower()
            reason="unspecified"
            for label,terms in (
                ("timeout",("timeout","timed out","time limit","cpu time")),
                ("quota-or-size",("quota","maximum db size","maximum database size","too large","size limit")),
                ("cancelled",("cancelled","canceled","aborted")),
                ("table-or-schema",("no such table","schema","unknown table")),
                ("permission",("permission","authorization","unauthorized")),
                ("busy",("busy","overload","too many requests")),
            ):
                if any(term in error for term in terms):
                    reason=label;break
            raise ValueError(f"D1 export did not complete: status={status}, inner_success={outcome}, bookmark_present={bool(result.get('at_bookmark'))}, reason={reason}, poll={attempt+1}")
        bookmark=result["at_bookmark"]
        pause(2)
        result=call("POST",path,{"output_format":"polling","current_bookmark":bookmark})
    raise ValueError("D1 export polling timed out")

def download(url,path):
    # signed URL comes only from authenticated Cloudflare export. No credentials forwarded.
    if urllib.parse.urlsplit(url).scheme!="https":raise ValueError("Invalid signed download")
    try:
        with urllib.request.urlopen(url,timeout=180) as response,path.open("xb") as out:
            length=0
            while data:=response.read(1024*1024):
                length+=len(data)
                if length>MAX_EXPORT:raise ValueError("Export exceeds bounded recovery file size")
                out.write(data)
        if not length:raise ValueError("Empty export")
    except (urllib.error.URLError,TimeoutError):raise ValueError("Signed export download failed") from None

def run_quiet(args,stdin=None):
    result=subprocess.run(args,stdin=stdin,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if result.returncode:raise ValueError(f"{Path(args[0]).name} failed ({result.returncode})")

def connect_ro(path):return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
def verify_source(path):
    with connect_ro(path) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("Source restore integrity failure")
        tables=frozenset(r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'"))
        if not set(LEGACY_TABLES).issubset(tables):raise ValueError("Unexpected source schema")
        ranges=c.execute("SELECT region,COUNT(*),MIN(captured_at),MAX(captured_at),COUNT(DISTINCT scope) FROM youtube_snapshots GROUP BY region ORDER BY region").fetchall()
        if {r[0] for r in ranges}!={"KR","JP","US"} or any(r[1]<1000 or r[4]!=9 for r in ranges):
            raise ValueError("Export doesn't match Radar's 27-scope history")
        # Last known full successful run from the public production status.
        if max(r[3] for r in ranges)<1798053335:raise ValueError("Source data unexpectedly old")
        count=c.execute("SELECT COUNT(*) FROM youtube_rankings").fetchone()[0]
        if count<1000:raise ValueError("Unexpectedly few ranking rows")
        return {"ranges":ranges,"rankings":count}

def file_hash(path,alg="sha256"):
    h=hashlib.new(alg)
    with path.open("rb") as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()

def counts(c):
    tables={t:c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in PACKED_TABLES}
    tables["rankings"]=c.execute("SELECT COALESCE(SUM(json_array_length(rows_json)),0) FROM youtube_snapshot_payloads").fetchone()[0]
    return {"snapshots":tables["youtube_snapshots"],"rankings":tables["rankings"],"tables":tables}

def dump_compact(source,out):
    # D1 import cannot contain explicit BEGIN/COMMIT or _cf_KV. Preserve parent order.
    with connect_ro(source) as c:
        report=counts(c)
        with out.open("x",encoding="utf-8") as f:
            f.write((ROOT/"db/compact-schema.sql").read_text()+"\n")
            # Write one table at a time in foreign-key order, not sqlite's alphabetic dump order.
            for table in PACKED_TABLES:
                prefix=f'INSERT INTO "{table}"'
                for line in c.iterdump():
                    if line.startswith(prefix):
                        if len(line.encode())>95_000:raise ValueError("Packed SQL statement exceeds conservative D1 limit")
                        f.write(line+"\n")
    return report

def encrypt(source,dest):
    if not CERT.is_file():raise ValueError("Backup encryption certificate missing")
    run_quiet(["openssl","cms","-encrypt","-binary","-aes-256-gcm","-outform","DER","-in",str(source),"-out",str(dest),str(CERT)])
    if dest.stat().st_size<=0:raise ValueError("Encrypted file missing")

def restore(dump,destination):
    if destination.exists():raise ValueError("Local restore destination exists")
    # GitHub ubuntu runner supplies sqlite3; read only from the temporary SQL file.
    with dump.open("rb") as f:run_quiet(["sqlite3","-bail","-cmd","PRAGMA journal_mode=MEMORY;","-cmd","PRAGMA synchronous=OFF;",str(destination)],f)

def backup_archive(source,work,now):
    phase='start'
    try:
        # The working full SQL export is verified and used only in this runner.
        # Keep the artifact <=29 days at capture, for 1-day artifact retention.
        phase="local-copy"
        copy=work/"backup.sqlite"
        with connect_ro(source) as src, sqlite3.connect(copy) as dst:src.backup(dst)
        phase="retention-filter"
        with sqlite3.connect(copy) as c:
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("DELETE FROM youtube_snapshots WHERE captured_at < ?",(now-29*86400,))
            c.execute("DELETE FROM youtube_collector_runs WHERE started_at < ?",(now-29*86400,))
            phase="foreign-key-check"
            if c.execute("PRAGMA foreign_key_check").fetchone() is not None:raise ValueError("Local backup FK failure")
            c.commit()
            phase="sql-dump"
            with gzip.open(work/"radar-backup.sql.gz","wt",encoding="utf-8") as f:
                for line in c.iterdump():f.write(line+"\n")
            phase="backup-counts"
            backup_count=c.execute("SELECT COUNT(*) FROM youtube_snapshots").fetchone()[0]
            backup_rankings=c.execute("SELECT COUNT(*) FROM youtube_rankings").fetchone()[0]
        # Verify the exact backup archive can be restored before publishing ciphertext.
        phase="decompress-backup"
        with gzip.open(work/"radar-backup.sql.gz","rb") as z,(work/"backup-restore.sql").open("xb") as output:
            shutil.copyfileobj(z,output)
        phase="restore-backup"
        restore(work/"backup-restore.sql",work/"backup-restore.sqlite")
        phase="validate-restored-backup"
        with connect_ro(work/"backup-restore.sqlite") as restored:
            if restored.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or restored.execute("SELECT COUNT(*) FROM youtube_snapshots").fetchone()[0]!=backup_count or restored.execute("SELECT COUNT(*) FROM youtube_rankings").fetchone()[0]!=backup_rankings:
                raise ValueError("Durable backup restore verification failed")
        phase="encrypt-backup"
        encrypt(work/"radar-backup.sql.gz",work/"radar-backup.sql.gz.cms")
        return backup_count
    except sqlite3.Error as error:
        msg=str(error).lower()
        category="other-sqlite"
        for label,terms in (
            ("schema-column-missing",("no such column",)),
            ("schema-table-missing",("no such table",)),
            ("schema-function-missing",("no such function",)),
            ("schema-collation-missing",("no such collation",)),
            ("read-only",("readonly","read-only")),
            ("disk-full",("disk is full","database or disk is full")),
            ("locked",("database is locked","database table is locked")),
            ("malformed",("malformed",)),
            ("foreign-key",("foreign key",)),
            ("sqlite-syntax",("syntax error",)),
            ("cannot-start-transaction",("cannot start a transaction",)),
            ("no-transaction",("no transaction is active",)),
            ("io-error",("disk i/o error",)),
        ):
            if any(term in msg for term in terms):
                category=label;break
        diagnostic=work/"diagnostic.json"
        diagnostic.write_text(json.dumps({"phase":phase,"error":str(error),"sqlite_code":getattr(error,"sqlite_errorcode",None)}))
        encrypt(diagnostic,work/"radar-diagnostic.json.cms")
        code=getattr(error,"sqlite_errorcode",None)
        raise ValueError(f"Backup stopped: phase={phase}, reason={category}, sqlite_code={code if isinstance(code,int) else 'unknown'}") from None

def prepare(work):
    work.mkdir(parents=True,exist_ok=False)
    source=select_source(databases())
    print("Verified documented history DB and spare free-tier database/storage capacity.")
    dump=work/"source.sql"
    download(export_url(api,source["uuid"]),dump)
    restore(dump,work/"legacy.sqlite")
    original=verify_source(work/"legacy.sqlite")
    now=int(time.time())
    print("Source export restored; complete schema and 27-scope history verified.")
    backup_count=backup_archive(work/"legacy.sqlite",work,now)
    meta={"source_id":source["uuid"],"source_file_size":source["file_size"],"source_export_sha256":file_hash(dump),
          "source":original,"backup_sha256":file_hash(work/"radar-backup.sql.gz.cms"),"backup_snapshots":backup_count,
          "backup_cutoff":now-29*86400,"captured_at":now}
    (work/"manifest.json").write_text(json.dumps(meta))
    encrypt(work/"manifest.json",work/"radar-manifest.json.cms")
    print(f"Verified independent encrypted backup: {backup_count:,} snapshots.")

def compaction_error(error):
    message=str(error).lower()
    if isinstance(error,sqlite3.Error):
        if "no such column" in message:return "schema-column-missing"
        if "no such table" in message:return "schema-table-missing"
        if "constraint" in message:return "schema-constraint"
        if "database or disk is full" in message:return "local-disk-full"
        return "sqlite-error"
    if isinstance(error,ValueError):
        for fragment,label in (
            ("item count mismatch","snapshot-incomplete"),
            ("round-trip mismatch","metric-roundtrip-mismatch"),
            ("packed row too large","packed-row-too-large"),
            ("no snapshots selected","no-snapshots"),
            ("quick_check failed","source-quick-check-failure"),
            ("invalid foreign keys","destination-fk-failure"),
            ("integrity check failed","destination-integrity-failure"),
        ):
            if fragment in message:return label
        return "unexpected-value-error"
    return "unexpected-compaction-error"

def compact_verified(work):
    meta=json.loads((work/"manifest.json").read_text())
    if file_hash(work/"source.sql")!=meta["source_export_sha256"] or file_hash(work/"radar-backup.sql.gz.cms")!=meta["backup_sha256"]:
        raise ValueError("Verified source or backup checksum mismatch")
    # Execute the exact tested conversion in-process, capturing only fixed diagnostic categories.
    import importlib.util
    spec=importlib.util.spec_from_file_location("compact_history",ROOT/"scripts/compact-history.py")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.compact(work/"legacy.sqlite",work/"compact.sqlite",meta["captured_at"])
    except Exception as error:
        raise ValueError("Compaction stopped: "+compaction_error(error)) from None
    size=(work/"compact.sqlite").stat().st_size
    if size>MAX_DB:raise ValueError("Packed database exceeds conservative 350 MB target")
    expected=dump_compact(work/"compact.sqlite",work/"compact.sql")
    restore(work/"compact.sql",work/"import-check.sqlite")
    with connect_ro(work/"import-check.sqlite") as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or counts(c)!=expected:
            raise ValueError("Compact SQL restore differs from verified compact DB")
        if c.execute("PRAGMA foreign_key_check").fetchone() is not None:raise ValueError("Compact SQL FK failure")
    meta.update(compact_bytes=size,compact=expected,compact_sql_sha256=file_hash(work/"compact.sql"))
    (work/"manifest.json").write_text(json.dumps(meta))
    print(f"Verified packed file: {size:,} bytes; {expected['snapshots']:,} snapshots; {expected['rankings']:,} ranking rows.")

def upload_sql(url,path):
    if urllib.parse.urlsplit(url).scheme!="https":raise ValueError("Invalid signed import upload")
    try:
        with path.open("rb") as f:
            req=urllib.request.Request(url,method="PUT",data=f,headers={"Content-Length":str(path.stat().st_size)})
            with urllib.request.urlopen(req,timeout=300) as response:return (response.headers.get("ETag") or "").strip('"')
    except urllib.error.HTTPError as exc:raise ValueError(f"Import upload HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError):raise ValueError("Import upload failed") from None

def import_sql(target,path):
    endpoint=f"/{target}/import"
    etag=file_hash(path,"md5")
    init=api("POST",endpoint,{"action":"init","etag":etag})
    if upload_sql(init["upload_url"],path)!=etag:raise ValueError("Import upload ETag mismatch")
    result=api("POST",endpoint,{"action":"ingest","etag":etag,"filename":init["filename"]})
    for _ in range(480):
        if result.get("status")=="complete" and result.get("success") is True:return
        if result.get("status")=="error" or result.get("success") is False or not result.get("at_bookmark"):
            raise ValueError("D1 import failed")
        bookmark=result["at_bookmark"]
        time.sleep(2)
        result=api("POST",endpoint,{"action":"poll","current_bookmark":bookmark})
    raise ValueError("D1 import timed out; inspect staging, never retry blindly")

def query_target(uid,sql):
    result=api("POST",f"/{uid}/query",{"sql":sql,"params":[]})
    if not isinstance(result,list) or len(result)!=1 or result[0].get("success") is not True:
        raise ValueError("Staging verification query failed")
    return result[0]["results"],result[0].get("meta",{})

def stage(work):
    manifest=json.loads((work/"manifest.json").read_text())
    if file_hash(work/"compact.sql")!=manifest["compact_sql_sha256"] or file_hash(work/"radar-backup.sql.gz.cms")!=manifest["backup_sha256"]:
        raise ValueError("Prepared backup checksum mismatch")
    current=select_source(databases())
    if current["uuid"]!=manifest["source_id"]:raise ValueError("Source identity changed")
    uid=None;result={"status":"not-created"}
    try:
        created=api("POST","",{"name":NEW_NAME})
        uid=created["uuid"]
        if not UUID_RE.fullmatch(uid) or uid==current["uuid"] or created.get("name")!=NEW_NAME:
            raise ValueError("New D1 identity invalid")
        result={"status":"created-not-verified","target_id":uid,"target_name":NEW_NAME}
        import_sql(uid,work/"compact.sql")
        expected=manifest["compact"]["tables"]
        actual={}
        usage={}
        for table in PACKED_TABLES:
            rows,meta=query_target(uid,f"SELECT COUNT(*) AS count FROM {table}")
            actual[table]=rows[0]["count"];usage[table]=meta.get("rows_read")
        rows,meta=query_target(uid,"SELECT COALESCE(SUM(json_array_length(rows_json)),0) AS count FROM youtube_snapshot_payloads")
        actual["rankings"]=rows[0]["count"];usage["rankings"]=meta.get("rows_read")
        if actual!=expected:raise ValueError("Staging counts don't match verified compact SQL")
        rows,meta=query_target(uid,"SELECT r.video_id,r.views FROM youtube_rankings r WHERE snapshot_id=(SELECT id FROM youtube_snapshots ORDER BY captured_at DESC LIMIT 1) ORDER BY rank,video_id")
        with connect_ro(work/"compact.sqlite") as c:
            expected_sample=c.execute("SELECT r.video_id,r.views FROM youtube_rankings r WHERE snapshot_id=(SELECT id FROM youtube_snapshots ORDER BY captured_at DESC LIMIT 1) ORDER BY rank,video_id").fetchall()
        if [(r["video_id"],r["views"]) for r in rows]!=expected_sample:raise ValueError("Staging sample differs from local data")
        usage["sample_view"]=meta.get("rows_read")
        size=api("GET","/"+uid).get("file_size")
        if not isinstance(size,int) or size>MAX_DB:raise ValueError("Staging size exceeds target or unknown")
        result.update(status="verified-staging",file_size=size,actual=actual,rows_read=usage)
        print(f"New packed D1 verified: {size:,} bytes. Production DB and Worker binding unchanged.")
    finally:
        (work/"result.json").write_text(json.dumps(result))
        encrypt(work/"result.json",work/"radar-recovery-result.json.cms")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=["prepare","compact","stage"])
    parser.add_argument("--work",required=True,type=Path)
    args=parser.parse_args()
    try:
        if args.phase=="prepare":prepare(args.work)
        elif args.phase=="compact":compact_verified(args.work)
        else:stage(args.work)
    except Exception as e:
        # No arbitrary dump, signed URL, traceback or server-supplied data in public logs.
        if isinstance(e,ValueError) and all(x not in str(e) for x in ("https://","http://","Bearer")):
            print(f"Recovery stopped: {e}",file=sys.stderr)
        else:print(f"Recovery stopped: {type(e).__name__}",file=sys.stderr)
        sys.exit(1)
