"""Native review handoff. No host, external reviewer or credentials needed."""
import json
from pathlib import Path
import subprocess
import sys
from unittest import TestCase

ROOT=Path(__file__).resolve().parents[1]


class Handoff(TestCase):
    def setUp(self):
        self.input=dict(run_id='demo',turn_id='t1',question='项目状态和采用率？',
                        materials=[dict(id='o1',text='项目目前处于试点阶段，20 家中 5 家采用。')])

    def test_blind(self):
        from scripts import prepare_review as pr
        first=pr.prepare(self.input)
        self.assertEqual(first['stage'],'extract')
        self.assertNotIn('draft',first)
        self.assertNotIn('25%',json.dumps(first))
        for kw in [dict(cancelled=True),dict(draft='secret'),dict(materials=[]),
                   dict(materials=self.input['materials']*2),dict(question='')]:
            with self.assertRaises(ValueError):
                pr.prepare(dict(self.input,**kw))

    def test_comparison(self):
        from scripts import prepare_review as pr
        draft=(ROOT/'schemas/demo.md').read_text('utf8')
        claims=json.loads((ROOT/'schemas/claims.json').read_text('utf8'))
        reply=dict(packet_id=pr.prepare(self.input)['packet_id'],reviewer_id='second',
                   findings=[dict(field='项目状态',result='试点',refs=['o1'])])
        second=pr.prepare(self.input,reply,draft,claims)
        self.assertEqual(second['stage'],'compare')
        self.assertEqual(second['draft_revision'],claims['draft_revision'])
        self.assertEqual(second['review_template']['reviews'][0]['verdict'],'insufficient')
        self.assertEqual(second['review_template']['reviews'][0]['reviewer_id'],'second')
        self.assertNotIn('observations',second)
        for source,r,t,c in [
                (dict(self.input,question='别的任务'),reply,draft,claims),
                (self.input,dict(reply,findings=[]),draft,claims),
                (self.input,dict(reply,findings=[dict(field='a',result='b',refs=['bad'])]),draft,claims),
                (self.input,reply,draft+'x',claims),
                (self.input,reply,draft,dict(claims,author_id='second')),
                (self.input,reply,draft,dict(claims,cancelled=True)),
                (self.input,reply,draft,dict(claims,run_id='elsewhere')),
                (self.input,None,draft,None)]:
            with self.assertRaises(ValueError):
                pr.prepare(source,r,t,c)

    def test_cli(self):
        for args,rc in [([],0),(['--draft','schemas/demo.md'],2),
                        (['--draft','schemas/demo.md','--claims','schemas/claims.json',
                          '--extraction','schemas/extraction.json'],0)]:
            proc=subprocess.run([sys.executable,'-B','scripts/prepare_review.py','schemas/materials.json',*args],
                                cwd=ROOT,capture_output=True)
            self.assertEqual(proc.returncode,rc,proc.stderr)
            if not rc:
                self.assertIn('packet_id',json.loads(proc.stdout))
