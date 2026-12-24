import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('compact', ROOT/'scripts'/'compact-history.py')
module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
class CompactMigrationTest(unittest.TestCase):
    def test_downsample_and_preserve_source_and_metrics(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source.sqlite'; dest=Path(temp)/'dest.sqlite'; db=sqlite3.connect(source)
            for file in sorted((ROOT/'drizzle').glob('*.sql')): db.executescript(file.read_text())
            now=1_800_000_000; old=(now-2*86400)//3600*3600
            for i,at in enumerate([old,old+900,now-1800,now-900,now-31*86400]):
                sid=f's{i}'; db.execute('INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)',(sid,'KR','all',None,at,at//900,1))
                values=[sid,'vid',1,None,None,0,100+i,2,15,1,14,3,100,100,90,'EARLY',200,'LONG_FORM',9,'Title','Channel','10','음악','thumb','description','["tag"]',123]
                db.execute(f"INSERT INTO youtube_rankings ({','.join(module.RANK_COLUMNS)}) VALUES ({','.join('?' for _ in values)})",values)
            db.commit(); db.close(); before=source.read_bytes(); result=module.compact(source,dest,now)
            self.assertEqual(result['snapshots'],3); self.assertEqual(result['rankings'],3); self.assertEqual(result['metadata_versions'],1); self.assertEqual(source.read_bytes(),before)
            out=sqlite3.connect(dest); self.assertEqual(out.execute('SELECT snapshot_id,views FROM youtube_rankings ORDER BY snapshot_id').fetchall(),[('s1',101),('s2',102),('s3',103)]); out.close()
            with self.assertRaises(ValueError): module.compact(source,dest,now)
    def test_invalid_utf8_recovers_display_text_but_preserves_metrics_and_source(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source.sqlite'; dest=Path(temp)/'dest.sqlite'; db=sqlite3.connect(source)
            for file in sorted((ROOT/'drizzle').glob('*.sql')): db.executescript(file.read_text())
            now=1_800_000_000; at=now-900
            db.execute('INSERT INTO youtube_snapshots VALUES(?,?,?,?,?,?,?)',('s','KR','all',None,at,at//900,1))
            values=['s','vid',1,None,None,0,123,2,15,1,14,3,100,100,90,'EARLY',200,'LONG_FORM',9,'Title','Channel','10','음악','thumb','description','["tag"]',123]
            db.execute(f"INSERT INTO youtube_rankings ({','.join(module.RANK_COLUMNS)}) VALUES ({','.join('?' for _ in values)})",values)
            db.execute("UPDATE youtube_rankings SET description=CAST(X'6162FF6364' AS TEXT)")
            db.commit();db.close();before=source.read_bytes()
            result=module.compact(source,dest,now)
            self.assertEqual(result['normalized_text_fields'],1)
            self.assertEqual(result['normalized_text_rows'],1)
            with sqlite3.connect(dest) as out:
                self.assertEqual(out.execute('SELECT video_id,views,description FROM youtube_rankings').fetchone(),('vid',123,'ab\ufffdcd'))
            self.assertEqual(source.read_bytes(),before)
            with sqlite3.connect(source) as db:
                db.execute("UPDATE youtube_rankings SET video_id=CAST(X'766964FF' AS TEXT)")
                db.commit()
            with self.assertRaisesRegex(ValueError,'non-display'):
                module.compact(source,Path(temp)/'invalid_id.sqlite',now)
if __name__=='__main__': unittest.main()
