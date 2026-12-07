import unittest

from tests.portable_support import PORTABLE_CASE, ROUND


class OpenTests(PORTABLE_CASE):
    def test_open_freezes_current_revision_and_candidates(self):
        self.seed()
        opened = self.open()
        self.assertEqual(opened['policy'], 'site')
        self.assertEqual(opened['revision'], 1)
        self.assertEqual(opened['candidates'], ['E1', 'E2'])
        self.assertEqual(opened['eligible'], ['E1', 'E2'])
        material = opened['material']
        self.assertEqual(material['kind'], 'portable-material')
        self.assertEqual(material['book'], 1)
        self.assertEqual(len(material['pages']), 1)
        self.assertEqual(material['pages'][0]['revision'], 1)

    def test_open_requires_receipts_and_reports_coverage(self):
        self.seed(receipts=())
        opened = self.call(self.hall, 'POST', '/portable/open',
                           {'order': 'po', 'round': ROUND}, status=202)
        self.assertEqual(opened['candidates'], [])
        self.assertEqual(opened['coverage']['pending_lines'],
                         [{'scene': 'I', 'position': 1, 'role': '甲'},
                          {'scene': 'I', 'position': 2, 'role': '乙'}])
        self.assertEqual(opened['coverage']['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])

    def test_open_is_limited_to_one_order_per_round(self):
        self.seed()
        self.open()
        self.call(self.hall, 'POST', '/portable/open',
                  {'order': 'second', 'round': ROUND}, status=409, error='order_conflict')
        self.call(self.hall, 'POST', '/portable/open',
                  {'order': 'po', 'round': 'other-round'}, status=409, error='order_conflict')
        self.call(self.hall, 'POST', '/portable/open',
                  {'order': 'fresh', 'round': 'other-round'}, status=404, error='unknown_round')
