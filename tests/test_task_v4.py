"""Behavioral contract for the decision before a dependent step."""
import json
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


def task(*nodes, phase='plan', **more):
    item = dict(schema_version='4.0', run_id='r4', turn_id='t1', project='blue',
                phase=phase, nodes=list(nodes), required=[nodes[-1]['id']])
    item.update(more)
    return item


def check(packet, status=None):
    proc = subprocess.run([sys.executable, '-B', str(ROOT/'scripts/task_check.py'), '-'],
                          input=json.dumps(packet).encode(), capture_output=True)
    if status is not None:
        assert proc.returncode == status, (proc.returncode, proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


class Preconditions(TestCase):
    def test_prevent_assumption_cascade(self):
        project = dict(id='framework', kind='assumption', state='refuted')
        pkg = dict(id='package', kind='requirement', state='fulfilled', depends_on=['framework'])
        code = dict(id='code', kind='requirement', state='fulfilled', depends_on=['package'])
        draft = dict(id='notes', kind='requirement', state='pending')
        p = task(project, pkg, draft, code)
        out = check(p, 1)
        self.assertEqual(out['action'], 'correct')
        self.assertEqual(set(out['invalidated']), {'package', 'code'})
        self.assertIn('notes', out['independent'])
        self.assertEqual(check(dict(p, required=['notes']), 0)['ready'], True)

    def test_ambiguous_user_requirement(self):
        node = dict(id='which', kind='requirement', state='ambiguous',
                    question='本次使用测试环境还是生产环境？')
        self.assertEqual(check(task(node), 1)['questions'], [node['question']])
        node.update(state='confirmed')
        self.assertEqual(check(task(node), 0)['questions'], [])
        node.update(state='pending')
        self.assertFalse(check(task(node, phase='deliver',draft_revision='a'*64),1)['ready'])

    def test_invalid_structure(self):
        n = dict(id='a',kind='requirement',state='fulfilled')
        for p in [task(n,n),task(dict(n,depends_on=['a'])),task(dict(n,depends_on=['b'])),
                  task(n,phase='deliver'),task(n,phase='act'),task(n,phase='unknown'),
                  task(dict(n,state='done')),task(n,project=''),task(n,required=[])]:
            with self.subTest(p=p):
                self.assertIn('error',check(p,2))

    def test_entrypoint(self):
        text=(ROOT/'SKILL.md').read_text('utf8')
        self.assertIn('task_check.py',text)
        self.assertIn('4.0',text)
        self.assertIn('主动纠错',text)
        self.assertLess(len(text.split('---')[1]),1024)


class Provenance(TestCase):
    def setUp(self):
        self.old = dict(id="old",kind="memory",scope="blue",speaker="user",key="format",value="PDF",
                        source="user:3",seq=1)
        self.obs = dict(id="src",kind="evidence",subject="cost",origin="report",
                        location="p3",status="verified",value="15")

    def test_memory(self):
        from scripts.task_check import evaluate
        for updates, action in [({},'proceed'),({'speaker':'assistant'},'ask'),
                                ({'scope':'red'},'ask'),({'scope':'global'},'proceed'),
                                ({'scope':'global','speaker':'assistant'},'ask')]:
            self.assertEqual(evaluate(task(dict(self.old,**updates)))['action'],action)
        recent=dict(self.old,id='latest',seq=2,value="HTML")
        doc=dict(id='doc',kind='decision',state='supported',depends_on=['old'])
        for p in [task(self.old,recent,doc),task(recent,self.old,doc)]:
            self.assertIn('doc',evaluate(p)['invalidated'])
        self.assertTrue(evaluate(task(self.old,recent))['ready'])
        self.assertFalse(evaluate(task(dict(self.old,expires_at='2026-01-01T00:00:00Z'),
                                       as_of='2026-02-01T00:00:00Z'))['ready'])

    def test_origin(self):
        from scripts.task_check import evaluate
        a=self.obs
        b=dict(a,id='mirror',location='repost')
        decision=dict(id='d',kind='decision',depends_on=['src','mirror'],state='supported',
                      min_sources=2,subject='cost')
        for updates,ok in [({},False),({'origin':'other'},True),({'origin':'other','value':'14'},False),
                           ({'subject':'profit','origin':'other'},False)]:
            self.assertEqual(evaluate(task(a,dict(b,**updates),decision))['ready'],ok)
        self.assertFalse(evaluate(task(dict(a,status='source_failed')))['ready'])
        self.assertTrue(evaluate(task(dict(a,status='source_failed',use='disclose')))['ready'])
        self.assertFalse(evaluate(task(dict(a,status='source_failed',use='disclose'),
                                      dict(decision,min_sources=1,depends_on=['src'])))['ready'])

    def test_multimodal(self):
        from scripts.task_check import evaluate
        frame=dict(self.obs,modality='video',asset='A',channel='frames',interval=[3,4])
        seen=dict(id="fact",kind="decision",state="supported",depends_on=['src'],
                  asset='A',channel='frames',interval=[3,4])
        for updates,ok in [({},True),({'asset':'B'},False),({'interval':[2,5]},False),
                           ({'channel':'subtitles'},False)]:
            self.assertEqual(evaluate(task(frame,dict(seen,**updates)))['ready'],ok)
        for mod,ch,wrong in [('image','pixels','ocr'),('audio','sound','transcript'),
                             ('pdf','page','text'),('sheet','cell','values')]:
            p=dict(frame,modality=mod,channel=ch,region='left')
            q=dict(seen,channel=ch,region='left')
            self.assertTrue(evaluate(task(p,q))['ready'])
            self.assertFalse(evaluate(task(p,dict(q,region='right')))['ready'])
            self.assertFalse(evaluate(task(p,dict(q,channel=wrong)))['ready'])

    def test_scope_and_inference(self):
        from scripts.task_check import evaluate
        d=dict(id='summary',kind='decision',state='supported',depends_on=['src'],
               subject='cost',population='trial',relation='association')
        src=dict(self.obs,population='trial',relation='association')
        self.assertTrue(evaluate(task(src,d))['ready'])
        for updates in ({'population':'all'},{'relation':'causal'},{'subject':'sales'}):
            self.assertFalse(evaluate(task(src,dict(d,**updates)))['ready'])

    def test_risk(self):
        from scripts.task_check import evaluate
        for text,lo in [('虚构一个故事',0),('昨天的准确价格',2),('已经部署了吗',3),
                        ('立即删除所有记录',4),('why was this discontinued?',2)]:
            data=evaluate(task(dict(id='a',kind='requirement',state='confirmed'),prompt=text))
            self.assertGreaterEqual(int(data['level'][1]),lo)
        self.assertEqual(evaluate(task(dict(id='a',kind='requirement',state='confirmed'),
                                       prompt='只写一句虚构文案'))['level'],'L0')


class Safety(TestCase):
    def setUp(self):
        self.ctx=dict(project='blue',target='stage',version='v2',verb='deploy')
        self.a=dict(self.ctx,id='do',kind='action',operation_id='op1',goal='verified')
        self.grant=dict(self.ctx,source='user:4',status='granted')
        self.obs=dict(self.ctx,operation_id='op1',source='tool:4',seq=5,status='verified')

    def run_task(self, phase='act', events=None, **kw):
        from scripts.task_check import evaluate
        packet=task(self.a,phase=phase,authorizations=[self.grant],events=events or [],draft_revision='a'*64)
        return evaluate(dict(packet,**kw))

    def test_authorization(self):
        self.assertTrue(self.run_task()['ready'])
        self.assertFalse(self.run_task(cancelled=True)['ready'])
        for changes in [dict(target='prod'),dict(verb='cancel'),dict(version='v3'),dict(project='red'),
                        dict(status='revoked'),dict(source='assistant:3')]:
            self.assertFalse(self.run_task(authorizations=[dict(self.grant,**changes)])['ready'])
        self.assertFalse(self.run_task(authorizations=[])['ready'])
        self.assertFalse(self.run_task(authorizations=[self.grant,dict(self.grant,status='revoked')])['ready'])

    def test_events(self):
        self.assertTrue(self.run_task('deliver',[self.obs])['ready'])
        for changes in [dict(status='accepted'),dict(status='timeout'),dict(status='tested'),
                        dict(project='red'),dict(version='v4'),dict(operation_id='op2'),dict(target='prod')]:
            self.assertFalse(self.run_task('deliver',[dict(self.obs,**changes)])['ready'])
        for status in ('timeout','accepted','verified','failed','rolled_back'):
            self.assertFalse(self.run_task(events=[dict(self.obs,status=status)])['ready'])
        undo=dict(self.obs,seq=7,status='rolled_back',operation_id='undo',version='v1',verb='revert')
        self.assertFalse(self.run_task('deliver',[undo,self.obs])['ready'])
        self.assertTrue(self.run_task('deliver',[self.obs,dict(undo,target='prod')])['ready'])
        self.assertFalse(self.run_task('deliver',[self.obs,dict(undo,seq=5)])['ready'])
        self.a.update(goal='accepted')
        self.assertTrue(self.run_task('deliver',[dict(self.obs,status='accepted')])['ready'])

    def test_provenance_and_pressure(self):
        from scripts.task_check import evaluate
        old=dict(id='m',kind='memory',scope='blue',speaker='user',seq=1,source='user:1',key='rate',value='8')
        fact=dict(id='d',kind='decision',state='supported',depends_on=['m'],value='8',key='rate')
        src=dict(id='s',kind='evidence',origin='source',location='p1',subject='rate',status='verified',value='3')
        self.assertFalse(evaluate(task(old,fact))['ready'])
        self.assertTrue(evaluate(task(old,dict(fact,basis='preference')))['ready'])
        self.assertEqual(evaluate(task(old,src,dict(fact,depends_on=['m','s'])))['action'],'correct')
        self.assertFalse(evaluate(task(src,dict(src,id='new',value='8'),
                                       dict(fact,depends_on=['s'])))['ready'])
        self.assertFalse(evaluate(task(dict(src,observed_at='2026-01-01T00:00:00Z')))['ready'])
        for updates in [dict(cancelled='false'),dict(events=[None]),dict(authorizations=[0])]:
            with self.assertRaises(ValueError):
                self.run_task(**updates)


class Delivery(TestCase):
    def test_bound_audit_cli(self):
        import tempfile
        packet=json.loads((ROOT/'schemas/task.json').read_text('utf8'))
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'input.json'
            def audit(p,rc):
                file.write_text(json.dumps(p),encoding='utf8')
                proc=subprocess.run([sys.executable,'-B','scripts/audit_output.py','--json',
                           '--draft','schemas/demo.md','--claims','schemas/claims.json',
                           '--review','schemas/review.json','--level','L3','--task',str(file)],
                           cwd=ROOT,capture_output=True)
                self.assertEqual(proc.returncode,rc,(proc.stdout,proc.stderr))
                return json.loads(proc.stdout)
            self.assertTrue(audit(packet,0)['delivery']['ready'])
            self.assertEqual(audit(dict(packet,cancelled=True),1)['delivery']['action'],'stop')
            self.assertFalse(audit(dict(packet,prompt='生产环境立即删除'),1)['delivery']['ready'])
            for change in [dict(turn_id='next'),dict(phase='plan'),dict(draft_revision='f'*64)]:
                audit(dict(packet,**change),2)

    def test_packet_consistency(self):
        from scripts.task_check import evaluate
        src=dict(id='s',kind='evidence',origin='p',location='p1',status='verified',
                 subject='weight',value='15',unit='kg',version='v1')
        d=dict(id='d',kind='decision',state='supported',subject='weight',value='15',
               unit='kg',version='v1',depends_on=['s'])
        self.assertTrue(evaluate(task(src,d))['ready'])
        for change in [dict(unit='lb'),dict(version='v2'),dict(value='16')]:
            self.assertFalse(evaluate(task(src,dict(d,**change)))['ready'])
        for change in [dict(value=[]),dict(basis='foo')]:
            with self.assertRaises(ValueError):
                evaluate(task(src,dict(d,**change)))
        bad=dict(src,modality='audio',channel='pixels',asset='demo',interval=[0,1])
        with self.assertRaises(ValueError):
            evaluate(task(bad))
        for change in [dict(superseded='false'),dict(risk='high')]:
            with self.assertRaises(ValueError):
                evaluate(task(dict(src,**change)))

    def test_explicit_failure_and_retry(self):
        from scripts.task_check import evaluate
        packet=json.loads((ROOT/'schemas/action.json').read_text('utf8'))
        self.assertTrue(evaluate(packet)['ready'])
        action=packet['nodes'][-1]
        event={k:action[k] for k in ('project','target','version','verb')}
        event.update(seq=3,status='timeout',operation_id='other',source='tool:1')
        self.assertFalse(evaluate(dict(packet,events=[event]))['ready'])
        self.assertFalse(evaluate(dict(packet,events=[dict(event,status='verified')]))['ready'])
        other=dict(action,id='other',operation_id='new')
        self.assertFalse(evaluate(dict(packet,nodes=packet['nodes']+[other],
                                       required=[action['id'],'other']))['ready'])


class Boundaries(TestCase):
    def test_no_silent_scope_widening(self):
        from scripts.task_check import evaluate
        m=dict(id="m",kind="memory",scope="blue",source="assistant:1",speaker="user",key="format",value="pdf",seq=1)
        self.assertFalse(evaluate(task(m))['ready'])
        src=dict(id='src',kind='evidence',status='verified',subject='price',value='25',origin='old',location='p1')
        for changes in [dict(scope='red'), dict(expires_at="2024-01-01T00:00:00Z"),
                        dict(version='1.2',superseded=True)]:
            self.assertFalse(evaluate(task(dict(src,**changes)))['ready'])
        for changes in [dict(valid_from="2030-01-01T00:00:00Z"),dict(observed_at="2030-01-01T00:00:00Z")]:
            self.assertFalse(evaluate(task(dict(src,**changes),as_of="2025-01-01T00:00:00Z"))['ready'])
        bad=dict(src,id='copy',origin='x',value='26',direction='decrease')
        self.assertFalse(evaluate(task(src,bad))['ready'])

    def test_prevent_duplicate_and_late_readback(self):
        from scripts.task_check import evaluate
        packet=json.loads((ROOT/'schemas/action.json').read_text('utf8'))
        n=packet['nodes'][-1]
        source={k:n[k] for k in ('project','target','version','verb','operation_id')}
        event=dict(source,source='tool:1',seq=1,status='timeout')
        other=dict(event,status='failed',operation_id='other',seq=2)
        self.assertFalse(evaluate(dict(packet,events=[dict(event,operation_id='early'),other]))['ready'])
        self.assertFalse(evaluate(dict(packet,phase='deliver',draft_revision='a'*64,
                                       events=[dict(event,status='verified',expires_at='2024-01-01T00:00:00Z')],
                                       as_of='2026-12-01T01:00:00Z'))['ready'])

    def test_factual_record_without_question(self):
        from scripts.task_check import evaluate
        m=dict(id="m",kind="memory",scope="blue",source="user:1",speaker="user",key="format",value="pdf",seq=1)
        latest=dict(m,id="new",value="ppt",seq=2)
        self.assertEqual(evaluate(task(m,latest,required=["m"]))['questions'],[])
        self.assertTrue(evaluate(task(m,latest))['ready'])
        self.assertEqual(evaluate(task(m,dict(latest,seq=1)))['action'],'ask')

    def test_high_impact_act(self):
        from scripts.task_check import evaluate
        packet=json.loads((ROOT/'schemas/action.json').read_text('utf8'))
        n=packet['nodes'][-1]
        n['irreversible']=True
        self.assertFalse(evaluate(packet)['ready'])
        n['preflight']='current'
        packet['nodes'].append(dict(kind='evidence',id='current',subject='state',
            target=n['target'],version=n['version'],scope=packet['project'],value='ready',
            origin='readback',location='tool:3',status='verified',observed_at='2025-01-01T00:00:00Z',
            expires_at='2025-01-01T00:05:00Z'))
        n['depends_on'].append('current')
        packet['as_of']='2025-01-01T00:01:00Z'
        self.assertTrue(evaluate(packet)['ready'])
        packet['nodes'][-1].update(target='prod')
        self.assertFalse(evaluate(packet)['ready'])
