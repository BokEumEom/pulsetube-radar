#!/usr/bin/env python3
"""Convert a verified local SQLite export to a NEW compact database.

No remote calls, no source writes, no replacement of an existing file.
The output preserves all real observations in the last 24h and the last real
observation in each scope/hour for the preceding 29 days. Never fabricates gaps.
"""
import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path

RANK_COLUMNS = "snapshot_id video_id rank previous_rank delta is_new views likes views_per_hour previous_views_per_hour view_acceleration sample_count velocity_percentile acceleration_percentile momentum_score breakout_status duration_seconds video_format format_population_size title channel category_id category_name thumbnail description tags_json published_at".split()
SCHEMA = Path(__file__).resolve().parents[1] / "db" / "compact-schema.sql"

DISPLAY_FIELDS={"title","channel","category_name","description","tags_json","error_summary"}

def normalize_row(row, columns, allowed, report):
    values=list(row)
    changed=0
    for i,value in enumerate(values):
        if not isinstance(value,str):
            continue
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            field=columns[i]
            if field not in allowed:
                raise ValueError("Invalid UTF-8 in non-display field")
            normalized=value.encode("utf-8","surrogateescape").decode("utf-8","replace")
            if field=="tags_json":
                try:
                    tags=json.loads(normalized)
                    if not isinstance(tags,list) or not all(isinstance(t,str) for t in tags):raise ValueError
                except (ValueError,TypeError):
                    raise ValueError("Invalid UTF-8 in malformed tags JSON") from None
            values[i]=normalized
            changed+=1
    report["normalized_text_fields"]+=changed
    report["normalized_text_rows"]+=bool(changed)
    return tuple(values)

def compact(source: Path, destination: Path, now: int) -> dict:
    if not source.is_file():
        raise ValueError("Source must be an existing verified local SQLite database")
    if destination.exists() or source.resolve() == destination.resolve():
        raise ValueError("Destination must be a new file")
    src = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    src.text_factory=lambda value: value.decode("utf-8","surrogateescape")
    if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise ValueError("Source SQLite quick_check failed")
    dst = sqlite3.connect(destination)
    report = {"snapshots": 0, "rankings": 0, "metadata_versions": 0, "source_bytes": source.stat().st_size, "normalized_text_rows": 0, "normalized_text_fields": 0}
    try:
        dst.executescript("PRAGMA foreign_keys=ON;\n" + SCHEMA.read_text())
        cursor = src.execute("""WITH candidates AS (
          SELECT *, ROW_NUMBER() OVER(PARTITION BY region,scope,CAST(captured_at/3600 AS INTEGER)
          ORDER BY captured_at DESC,id DESC) AS hour_rank
          FROM youtube_snapshots WHERE captured_at >= ? AND captured_at <= ?
        ) SELECT id,region,scope,category_id,captured_at,captured_bucket,item_count FROM candidates
          WHERE captured_at >= ? OR hour_rank=1 ORDER BY captured_at,id""", (now-30*86400, now, now-86400))
        for snapshot in cursor:
            snapshot=normalize_row(snapshot,["id","region","scope","category_id","captured_at","captured_bucket","item_count"],set(),report)
            snapshot_id, _, _, _, captured_at, _, item_count = snapshot
            ranking_rows = src.execute(f"SELECT {','.join(RANK_COLUMNS)} FROM youtube_rankings WHERE snapshot_id=? ORDER BY rank,video_id", (snapshot_id,)).fetchall()
            ranking_rows=[normalize_row(row,RANK_COLUMNS,DISPLAY_FIELDS,report) for row in ranking_rows]
            if len(ranking_rows) != item_count:
                raise ValueError(f"Snapshot {snapshot_id} item count mismatch")
            dst.execute("INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)", snapshot)
            packed = []
            for row in ranking_rows:
                meta = json.dumps([row[1], *row[19:]], ensure_ascii=False, separators=(",", ":"))
                key = hashlib.sha256(meta.encode()).hexdigest()
                dst.execute("INSERT INTO youtube_video_metadata VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET seen_day=MAX(seen_day,excluded.seen_day)", (key, meta, captured_at//86400))
                packed.append([key, *row[2:19]])
            payload = json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
            if len(payload.encode()) > 1_900_000:
                raise ValueError(f"Snapshot {snapshot_id} packed row too large")
            dst.execute("INSERT INTO youtube_snapshot_payloads VALUES(?,?)", (snapshot_id, payload))
            # Verify every selected observation and exact metric/metadata parity.
            actual = dst.execute(f"SELECT {','.join(RANK_COLUMNS)} FROM youtube_rankings WHERE snapshot_id=? ORDER BY rank,video_id", (snapshot_id,)).fetchall()
            if actual != ranking_rows:
                raise ValueError(f"Snapshot {snapshot_id} round-trip mismatch")
            report["snapshots"] += 1
            report["rankings"] += len(packed)
        if not report["snapshots"]:
            raise ValueError("No snapshots selected; check source and cutoff")
        for row in src.execute("SELECT id,trigger,status,started_at,completed_at,scopes_total,scopes_succeeded,videos_collected,quota_units,error_summary FROM youtube_collector_runs WHERE started_at >= ? AND started_at <= ?", (now-30*86400, now)):
            row=normalize_row(row,["id","trigger","status","started_at","completed_at","scopes_total","scopes_succeeded","videos_collected","quota_units","error_summary"],{"error_summary"},report)
            dst.execute("INSERT INTO youtube_collector_runs VALUES(?,?,?,?,?,?,?,?,?,?)", row)
        report["metadata_versions"] = dst.execute("SELECT COUNT(*) FROM youtube_video_metadata").fetchone()[0]
        if dst.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Destination has invalid foreign keys")
        dst.commit()
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Destination integrity check failed")
        report["destination_bytes"] = destination.stat().st_size
        return report
    except BaseException:
        dst.close()
        destination.unlink(missing_ok=True)
        raise
    finally:
        src.close()
        dst.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--now", type=int, default=int(time.time()))
    args = parser.parse_args()
    print(json.dumps(compact(args.source, args.destination, args.now), indent=2))
