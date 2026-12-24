import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('recovery', ROOT/'scripts'/'d1-recovery.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class RecoveryTest(unittest.TestCase):
    def test_capacity_requires_exact_target_spare_slots_and_known_sizes(self):
        source={'name':module.SOURCE_NAME,'uuid':'12345678-1234-1234-1234-123456789abc','file_size':500000000}
        self.assertEqual(module.select_source([source]),source)
        for items in ([source,source],[{**source,'file_size':None}], [source]+[{'name':f'other{i}','uuid':str(i),'file_size':10} for i in range(9)]):
            with self.assertRaises(ValueError): module.select_source(items)
        with self.assertRaises(ValueError): module.select_source([source,{'name':module.NEW_NAME,'uuid':'x','file_size':0}])
    def test_export_must_poll_existing_bookmark_and_complete_before_url(self):
        calls=[]
        def api(method,path,body):
            calls.append(body)
            return {'success':True,'status':'active','at_bookmark':'b1'} if len(calls)==1 else {'success':True,'status':'complete','result':{'signed_url':'https://example.test/private'}}
        self.assertEqual(module.export_url(api,'xyz',pause=lambda _:None),'https://example.test/private')
        self.assertEqual(calls,[{'output_format':'polling','dump_options':{'compatibility':'sqlite3_cli_only','tables':module.LEGACY_TABLES}},{'output_format':'polling','current_bookmark':'b1'}])
    def test_optional_inner_success_and_sanitized_export_error(self):
        replies=iter([{'status':'active','at_bookmark':'b1'},{'status':'complete','result':{'signed_url':'https://example.test/private'}}])
        self.assertEqual(module.export_url(lambda *args: next(replies),'xyz',pause=lambda _:None),'https://example.test/private')
        with self.assertRaisesRegex(ValueError, 'status=error.*reason=timeout') as caught:
            module.export_url(lambda *args: {'status':'error','success':False,'error':'timed out; sensitive-value'},'xyz',pause=lambda _:None)
        self.assertNotIn('sensitive-value',str(caught.exception))
    def test_dump_is_verified_and_has_parent_before_payload(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'packed.sqlite';out=Path(d)/'compact.sql'
            con=sqlite3.connect(source);con.executescript((ROOT/'db'/'compact-schema.sql').read_text())
            con.execute("INSERT INTO youtube_snapshots VALUES('s','KR','all',NULL,100,0,1)")
            con.execute("INSERT INTO youtube_video_metadata VALUES('m','[\"v\",\"Title\",\"C\",\"10\",\"Music\",\"t\",\"d\",\"[]\",100]',0)")
            con.execute("INSERT INTO youtube_snapshot_payloads VALUES('s','[[\"m\",1,null,null,0,10,1,1,0,0,1,0,0,0,\"NONE\",120,\"SHORTS\",1]]')")
            con.commit();con.close()
            report=module.dump_compact(source,out)
            sql=out.read_text();self.assertNotIn('BEGIN TRANSACTION',sql)
            self.assertLess(sql.index('INSERT INTO "youtube_snapshots"'),sql.index('INSERT INTO "youtube_snapshot_payloads"'))
            self.assertEqual(report['rankings'],1)
            self.assertEqual(report['snapshots'],1)
            restored=sqlite3.connect(":memory:")
            restored.executescript(sql)
            self.assertEqual(module.counts(restored),report)
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            restored.close()
    def test_backup_is_persisted_before_compaction(self):
        wf=(ROOT/'.github/workflows/d1-recovery-20261224.yml').read_text()
        self.assertLess(wf.index('Persist only encrypted backup'),wf.index('Compact verified backup'))
        self.assertLess(wf.index('Compact verified backup'),wf.index('Create and verify separate packed D1'))
        self.assertEqual(module.compaction_error(ValueError('Snapshot abc item count mismatch')),'snapshot-incomplete')
        self.assertEqual(module.compaction_error(sqlite3.OperationalError('no such column: sensitive')),'schema-column-missing')
        self.assertEqual(module.compaction_error(ValueError('unknown sensitive details')),'unexpected-value-error')
    def test_workflow_scope_and_no_unencrypted_upload(self):
        workflow=(ROOT/'.github/workflows/d1-recovery-20261224.yml').read_text()
        self.assertIn('branches: ["ops/d1-recovery-run-20261224"]',workflow)
        self.assertIn("github.ref == 'refs/heads/ops/d1-recovery-run-20261224'",workflow)
        self.assertNotIn("pull_request",workflow)
        self.assertNotIn("source.sql",workflow)
        self.assertNotIn("compact.sql",workflow)
        self.assertIn("radar-backup.sql.gz.cms",workflow)
        self.assertIn("radar-recovery-result.json.cms",workflow)
        self.assertIn("retention-days: 1",workflow)
if __name__=='__main__': unittest.main()
