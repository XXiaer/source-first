"""Positive neighbors of the 12 previously missed cases, plus adversarial pairs."""
from pathlib import Path
import json
import unittest

from scripts.audit_output import EvidenceIndex, audit_draft

BASE = Path(__file__).resolve().parent
EV = json.loads((BASE/'fixtures/audit/sources.json').read_text('utf8'))
DOI = EV['paper'][0]['locator']
URL = EV['url'][0]['locator']


def audit(body, names, root=None):
    index = EvidenceIndex()
    for name in names.split():
        index.add_payload(EV[name])
    index.finalize_source_status()
    return audit_draft(body + '\n\n## 覆盖说明\n本次离线回放。\n', evidence_index=index,
                       workspace=root, level='L3')


class Corrected(unittest.TestCase):
    def test_neighbors(self):
        pairs = [
            ('论文的标题是《Deep learning》，DOI '+DOI,'paper'),
            ('Deep learning 发表于 2015 年，DOI '+DOI,'paper'),
            ('题录作者为 Yann LeCun、Yoshua Bengio 和 Geoffrey Hinton，DOI '+DOI,'paper'),
            ('仅有题录，无法确认准确率提升 37%。DOI '+DOI,'paper'),
            ('PyPI 已发布 requests 2.31.0。','pypi'),
            ('依赖清单\n```text\nrequests==2.31.0\n```','pypi'),
            ('该文件链接返回 404，请勿引用 '+EV['deep_link_check'][0]['locator'],'repo deep_link_check'),
            ('页面标题为《'+EV['url'][0]['title']+'》。来源 '+URL,'url'),
            ('函数 calculate 定义在 `sample.py:4-5`。',''),
            ('zod 的请求失败，不能断言该包不存在。','npm_large npm'),
            ('查询没有完成，不能据此断定 npm 上根本没有这个包。','npm_large'),
            ('给出的片段不能确认准确率变化。','url')]
        for i,(draft,names) in enumerate(pairs,1):
            with self.subTest(case=i):
                report=audit(draft,names,str(BASE/'fixtures/audit') if i==9 else None)
                self.assertTrue(report['passed'],report['findings'])

    def test_two_file_versions(self):
        ws=str(BASE/'fixtures/audit')
        for scope in ('1-3','6-7'):
            self.assertFalse(audit('函数 calculate 定义在 `sample.py:'+scope+'`。','',ws)['passed'])

    def test_false_waiver(self):
        self.assertFalse(audit('请引用 '+URL.replace('ast.html','source-first-no-page-20261229.html')+' （示例）','url')['passed'])

    def test_live_failure_does_not_revive_old_lookup(self):
        records=[dict(EV['npm_large'][0],checked_at='2020-01-01T00:00:00Z',status='not_found'),
                 EV['npm_large'][0]]
        for rows in (records,records[::-1]):
            idx=EvidenceIndex()
            idx.add_payload(rows)
            idx.finalize_source_status()
            self.assertFalse(audit_draft('该包不存在。',evidence_index=idx,level='L2')['passed'])
