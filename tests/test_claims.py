"""The structured protocol is fail-closed for invalid or incomplete records."""
import hashlib
import unittest
from copy import deepcopy
from scripts.audit_output import audit_draft, EvidenceIndex

STAMP = '2026-12-29T08:00:00Z'


def packet(text, kind='fact', quote=None, **kwargs):
    record = dict(observation_id='o1', origin='material', location='p. 3',
                  observed_at=STAMP, text=quote or text, outcome='verified')
    claim = dict(claim_id='c1', kind=kind, span=[0, len(text)], evidence_refs=['o1'],
                 subject='test', predicate='reported', **kwargs)
    return dict(schema_version='3.0', run_id='run', turn_id='t1',
                draft_revision=hashlib.sha256(text.encode()).hexdigest(),
                claims=[claim], observations=[record], required=['c1'])


def review(p, mode='independent', verdict='supported'):
    return {**{k:p[k] for k in ('schema_version','run_id','turn_id','draft_revision')},
            'reviews':[dict(claim_id='c1', review_mode=mode, verdict=verdict,
                            evidence_refs=['o1'], reason='p. 3 checked')]}


def inspect(text, p, r=None, **opts):
    return audit_draft(text, claims=p, review=r, level='L2', **opts)['delivery']


class Claims(unittest.TestCase):
    def test_identical_digits_wrong_metric(self):
        t = '准确率提高 37%。'
        p = packet(t, quote='耗时降低 37%。')
        self.assertEqual(inspect(t, p, review(p))['unresolved'], ['c1'])
        p['observations'][0]['text'] = '准确率提高 137%。'
        self.assertFalse(inspect(t, p, review(p))['ready'])
        p['observations'][0]['text'] = t
        self.assertFalse(inspect(t, p)['ready'])
        self.assertTrue(inspect(t, p, review(p))['ready'])

    def test_field_from_v2(self):
        idx = EvidenceIndex()
        idx.add_payload(dict(entity_type='paper', status='verified', evidence_id='paper:abc',
                             title='Experimental', version_or_date='2015', evidence_scope='metadata'))
        for y, expected in [('2015',True),('2024',False)]:
            t = '发表于 '+y+' 年'
            p = packet(t, 'field', field='version_or_date', value=y)
            p['observations'][0].update(evidence_id='paper:abc',origin='lookup')
            self.assertEqual(inspect(t,p,evidence_index=idx)['ready'],expected)
            p['observations'][0]['evidence_id']='unseen'
            self.assertFalse(inspect(t,p,evidence_index=idx)['ready'])

    def test_schema_and_revision(self):
        t='本轮测试。'
        p=packet(t)
        for key,value in [('observations',p['observations']*2),('claims',[]), ('draft_revision','old'),
                          ('required',['no']),('run_id',''),('schema_version','2.0')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                inspect(t,{**p,key:value})
        with self.assertRaises(ValueError):
            inspect(t,p,{**review(p),'turn_id':'previous'})
        with self.assertRaises(ValueError):
            inspect(t,p,{**review(p),'reviews':review(p)['reviews']*2})
        p['claims'][0]['span'] = [4,2]
        with self.assertRaises(ValueError):
            inspect(t,p)

    def test_omission(self):
        t='已有材料。另已部署成功。'
        p=packet(t)
        p['claims'][0]['span']=[0,5]
        self.assertFalse(inspect(t,p,review(p))['ready'])

    def test_review_conflict_and_stop(self):
        t='受访者同意。'
        p=packet(t)
        r=review(p)
        r['reviews'].extend(review(p,'self','contradicted')['reviews'])
        self.assertEqual(inspect(t,p,r)['results'][0]['verdict'],'conflict')
        p['used_repairs']=2
        self.assertEqual(inspect(t,p,r)['action'],'qualify')
        p['cancelled']=True
        self.assertEqual(inspect(t,p,r)['action'],'stop')

    def test_execution(self):
        t='已部署服务 A'
        p=packet(t,'execution',target='service-A',state='confirmed')
        o=p['observations'][0]
        o.update(origin='tool',target='service-A',state='accepted',location='job:123')
        self.assertFalse(inspect(t,p,review(p))['ready'])
        o['state']='confirmed'
        o['origin']='readback'
        self.assertTrue(inspect(t,p)['ready'])
        o['target']='service-B'
        self.assertFalse(inspect(t,p)['ready'])

    def test_calculation(self):
        t='采用率 25%'
        p=packet(t,'calculation',quote='试点 20 家，5 家采用',operation='ratio_percent',
                 operands=['5','20'],value='25',unit='%')
        self.assertTrue(inspect(t,p)['ready'])
        c=p['claims'][0]
        for bad in (['5','0'],['1','4'],['20','5'],['5','__import__()']):
            c['operands']=bad
            self.assertFalse(inspect(t,p)['ready'])

    def test_high_risk(self):
        t='受访者同意。\n## 覆盖说明\n离线材料'
        p=packet(t)
        p['claims'][0]['span']=[0,6]
        for mode, ready in [('self',False),('independent',True)]:
            out=audit_draft(t,level='L4',claims=p,review=review(p,mode))
            self.assertEqual(out['delivery']['ready'],ready)
            self.assertEqual(out['level'],'L3')
            self.assertEqual(out['requested_level'],'L4')

    def test_unknown_or_failed_evidence(self):
        t='项目不存在'
        p=packet(t)
        p['observations'][0]['outcome']='source_failed'
        self.assertFalse(inspect(t,p,review(p))['ready'])
        p['claims'][0]['evidence_refs']=['none']
        with self.assertRaises(ValueError):
            inspect(t,p)

    def test_no_credit_for_unsupported_extra_quantity(self):
        t='采用率 25%，准确率提高 80%。'
        p=packet(t,'calculation',quote='试点 20 家，5 家采用',operation='ratio_percent',
                 operands=['5','20'],value='25',unit='%')
        self.assertFalse(inspect(t,p)['ready'])

    def test_explicit_execution_requires_tool(self):
        t='已部署成功。'
        p=packet(t,quote='计划明天部署。')
        self.assertFalse(inspect(t,p,review(p))['ready'])

    def test_demo_is_reproducible(self):
        import json
        from pathlib import Path
        path=Path(__file__).resolve().parents[1]/'schemas'
        t=(path/'demo.md').read_text(encoding='utf8')
        p,r=[json.loads((path/(n+'.json')).read_text(encoding='utf8')) for n in ('claims','review')]
        result=audit_draft(t,claims=p,review=r,level='L3')
        self.assertEqual(result['findings'],[])
        self.assertTrue(result['delivery']['ready'])
        self.assertFalse(audit_draft(t,claims=p,review=r,level='L4')['delivery']['ready'])

    def test_negative_and_disjoint_metrics(self):
        t='准确率提高 37%。'
        for quote in ('准确率没有提高 37%。','准确率不变，耗时降低 37%。','准确率提高 10%，吞吐量提高 37%。'):
            with self.subTest(quote=quote):
                p=packet(t,quote=quote)
                self.assertFalse(inspect(t,p,review(p))['ready'])

    def test_refuse_bad_evidence_and_stale_observations(self):
        t='准确率提高 37%。'
        p=packet(t,as_of='2026-12-29T09:00:00Z')
        self.assertFalse(inspect(t,p,review(p))['ready'])
        for payload in ({'evidence_id':[]},{'entity_type':'package','status':'verified','raw_ref':'oops'}):
            with self.assertRaises(ValueError):
                EvidenceIndex().add_payload(payload)
