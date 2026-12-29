"""Replay fixed v2 cases independently of the live network."""
import json
from pathlib import Path
import unittest

from scripts import audit_output as audit

HERE = Path(__file__).parent / 'fixtures' / 'audit'
SOURCES = json.loads((HERE / 'sources.json').read_text('utf8'))
CASES = json.loads((HERE / 'cases.json').read_text('utf8'))
ROOT = HERE.parents[2]


def run(draft, sources, level='L3'):
    idx = audit.EvidenceIndex()
    for source in sources.split():
        idx.add_payload(SOURCES[source])
    idx.finalize_source_status()
    return audit.audit_draft(draft, evidence_index=idx, level=level,
                             workspace=str(ROOT) if 'local' in sources else None)


def make_case(case):
    def check(self):
        result = run(case['draft'], case['evidence'])
        expected = case['expected']
        rules = [x['rule_id'] for x in result['findings']]
        if expected == 'OK':
            self.assertEqual(rules, [])
        elif expected == 'GAP':
            self.assertEqual(result['exit_code'], 1, result['findings'])
        else:
            self.assertIn(expected, rules)
            if case['id'] == 'R04b':  # v3 adds an error alongside the original R04 warning.
                self.assertIn('R12', rules)
            self.assertEqual(result['exit_code'], 0 if case['id'] == 'R04a' else 1)
    return check


class FrozenReplay(unittest.TestCase):
    def test_fault_isolation(self):
        for names in ('npm_large', 'npm_large npm', 'npm npm_large'):
            self.assertFalse(run('关于 zod，该包不存在。', names, 'L2')['passed'])
            self.assertTrue(run('查询 zod 超时，不能断言该包不存在。', names, 'L2')['passed'])

    def test_exact_file(self):
        url = SOURCES['deep_link_check'][0]['locator']
        for names in ('repo', 'repo deep_link_check', 'deep_link_check repo'):
            self.assertFalse(run('实现见 '+url, names, 'L2')['passed'])
        self.assertTrue(run('目录 '+SOURCES['repo'][0]['locator'], 'repo', 'L2')['passed'])

    def test_marker_not_a_waiver(self):
        url = SOURCES['url'][1]['locator']
        self.assertFalse(run('推荐使用 '+url+' [未核验/检索失败]', 'url', 'L2')['passed'])
        self.assertFalse(run('返回 404，请勿引用 '+url, '', 'L2')['passed'])


for _case in CASES:
    setattr(FrozenReplay, 'test_'+_case['id'], make_case(_case))
