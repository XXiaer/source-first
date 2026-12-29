"""Black box tests for host-generated packets and known misuse cases."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
import hashlib

ROOT = Path(__file__).resolve().parents[1]


def invoke(name, *args, stdin=''):
    cmd = [sys.executable,'-B',str(ROOT / 'scripts' / (name+'.py')), *map(str,args)]
    p = subprocess.run(cmd, input=stdin.encode('utf-8'),capture_output=True, cwd=ROOT)
    if not p.stdout:
        raise AssertionError(p.stderr)
    return p.returncode,json.loads(p.stdout)


class HostProtocol(unittest.TestCase):
    def test_prepare_and_replay(self):
        draft = '试点采用率 25%。\n## 覆盖说明\n离线材料\n'
        with tempfile.TemporaryDirectory() as d:
            ledger=Path(d)/'claim.json'
            rc,p=invoke('prepare_claims','--draft','-','--run-id','local','--turn-id','t1',stdin=draft)
            self.assertEqual(rc,0)
            self.assertEqual(p['draft_revision'],hashlib.sha256(draft.encode()).hexdigest())
            self.assertEqual(p['observations'],[])
            args=['--draft','-','--claims',ledger,'--json']
            ledger.write_text(json.dumps(p),encoding='utf8')
            self.assertNotEqual(invoke('audit_output',*args,stdin=draft)[0],0)
            p['claims']=p['claims'][:1]  # Exclude the footer from the fact ledger.
            p['required']=['c1']
            p['claims'][0].update(kind='calculation',subject='试点',predicate='采用率',
                operation='ratio_percent',unit='%',operands=['5','20'],value='25',evidence_refs=['o1'])
            p['observations']=[dict(observation_id='o1',origin='material',location='line 1',
                text='试点 20 家中 5 家采用',observed_at='2026-12-01T00:00:00Z',outcome='verified')]
            ledger.write_text(json.dumps(p),encoding='utf-8-sig')
            for body in [draft,draft.replace('\n','\r\n')]:
                rc,result=invoke('audit_output',*args,stdin=body)
                self.assertEqual(rc,0,result)
                self.assertTrue(result['delivery']['ready'])
            self.assertEqual(invoke('audit_output',*args,stdin=draft+'新')[0],2)

    def test_packets_never_attest_extraneous_actions(self):
        from scripts.audit_output import audit_draft
        d='已部署成功。'
        p=dict(schema_version='3.0',run_id='run',turn_id='t',
               draft_revision=hashlib.sha256(d.encode()).hexdigest(),
               required=['a'],claims=[dict(claim_id='a',kind='execution',span=[0,len(d)],
               subject='service',target='service',predicate='deploy',state='accepted',
               evidence_refs=['o'])],observations=[dict(observation_id='o',origin='tool',
               location='job:87',observed_at='2026-12-01T00:00:00Z',outcome='verified',
               state='accepted',target='service')])
        self.assertFalse(audit_draft(d,claims=p,level='L2')['passed'])

    def test_version_does_not_bleed(self):
        from scripts.audit_output import EvidenceIndex
        idx=EvidenceIndex()
        idx.add_record(dict(evidence_id='pkg:npm:demo@1.1',entity_type='package',
            status='verified',source='npm',version_or_date='1.1',
            raw_ref=dict(requested_version='1.1',latest_version='2.0')))
        self.assertTrue(idx.is_package_verified('npm','demo','1.1'))
        self.assertFalse(idx.is_package_verified('npm','demo','2.0'))

    def test_no_assertion_from_version_substring(self):
        from scripts.audit_output import EvidenceIndex, audit_draft
        idx=EvidenceIndex()
        idx.add_record(dict(evidence_id='paper:x',entity_type='paper',status='verified',
                            version_or_date='2015', checked_at='2015-01-01T00:00:00Z'))
        d='发表于 20150 年'
        p=dict(schema_version='3.0',run_id='run',turn_id='t',
               draft_revision=hashlib.sha256(d.encode()).hexdigest(),
               required=['a'],claims=[dict(claim_id='a',kind='field',field='version_or_date',
               span=[0,len(d)],subject='article',value='2015',predicate='year',
               evidence_refs=['o'])],observations=[dict(observation_id='o',origin='lookup',
               location='year',observed_at='2026-12-01T00:00:00Z',outcome='verified',
               evidence_id='paper:x')])
        self.assertFalse(audit_draft(d,claims=p,evidence_index=idx,level='L2')['passed'])

    def test_prose_not_expression(self):
        from scripts.audit_output import audit_draft
        self.assertTrue(audit_draft('```python\nif x == 2.35:\n    return 0\n```',level='L2')['passed'])

    def test_short_circuit_excessive_length(self):
        from unittest.mock import patch, MagicMock
        from scripts import _evidence
        response=MagicMock()
        response.__enter__.return_value=response
        response.headers={'Content-Length':'8388608'}
        response.read.side_effect=AssertionError('oversize download started')
        with patch.object(_evidence.urllib.request,'urlopen',return_value=response):
            with self.assertRaises(OverflowError):
                _evidence.http_get_bytes('https://example.org',max_bytes=256,reject_oversize=True)
