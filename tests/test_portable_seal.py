import unittest

from tests.portable_support import PORTABLE_CASE, ROUND


class SealTests(PORTABLE_CASE):
    def test_excluding_e1_leaves_e2_as_sole_evidence(self):
        self.seed()
        opened = self.open()
        self.install(opened['material'])
        excluded = self.exclude('E1')
        self.assertEqual(excluded['status'], 'excluded')
        artifact = excluded['artifact']
        self.assertEqual(artifact['kind'], 'portable-exclusion')
        self.assertEqual(artifact['receipt'], 'E1')
        closed = self.seal()
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual(closed['book'], 1)
        self.assertEqual(closed['artifact']['used'], ['E2'])
        self.assertEqual(closed['artifact']['excluded'], ['E1'])
        self.assertEqual(closed['artifact']['record']['edition']['revision'], 1)
        book = self.call(self.site, 'GET', '/books/1')
        self.assertEqual([row['receipt']['request_id'] for row in book['reviews']], ['E2'])

    def test_seal_pending_when_only_singles_remain(self):
        self.seed(receipts=(('E1', (1, 2)), ('S1', (1,)), ('S2', (2,))))
        opened = self.open()
        self.install(opened['material'])
        self.exclude('E1')
        pending = self.seal(status=202)
        self.assertEqual(pending['coverage']['pending_lines'], [])
        self.assertEqual(pending['coverage']['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])

    def test_seal_needs_install_first(self):
        self.seed()
        opened = self.open()
        self.call(self.site, 'POST', '/portable/seal', {'request_id': 'c1', 'order': 'po'},
                  status=404, error='unknown_order')

    def test_late_or_replayed_material_does_not_restore_exclusion(self):
        self.seed()
        opened = self.open()
        material = opened['material']
        self.install(material)
        self.exclude('E1')
        self.install(material, request_id='i2')
        self.assertEqual(self.view(self.site)['status'], 'open')
        self.seal()
        self.call(self.site, 'POST', '/portable/exclude',
                  {'request_id': 'x2', 'order': 'po', 'receipt': 'E2'}, status=409, error='receipt_in_book')

    def test_seal_can_be_replayed_with_the_same_request_number(self):
        self.seed()
        opened = self.open()
        self.install(opened['material'])
        first = self.seal()
        self.assertEqual(self.seal(), first)
        same = self.call(self.site, 'POST', '/portable/seal', {'request_id': 'c2', 'order': 'po'})
        self.assertEqual(same['book'], first['book'])


class CloseTests(PORTABLE_CASE):
    def test_hall_close_waits_for_returned_book(self):
        self.seed()
        opened = self.open()
        self.install(opened['material'])
        self.exclude('E1')
        closed = self.seal()
        pending = self.call(self.hall, 'POST', '/close', {'round': ROUND}, status=202)
        self.assertEqual(pending['coverage']['pending_lines'], [])
        self.call(self.hall, 'GET', '/books/1', status=404, error='unknown_book')
        self.give_back(closed['artifact'])
        self.assertEqual(self.call(self.hall, 'POST', '/close', {'round': ROUND}),
                         {'status': 'closed', 'book': 1, 'revision': 1})
        book = self.call(self.hall, 'GET', '/books/1')
        self.assertEqual([row['receipt']['request_id'] for row in book['reviews']], ['E2'])
        self.assertEqual(book['pages'], opened['pages'])

    def test_lost_seal_reply_stays_pending_until_original_is_returned(self):
        self.seed()
        opened = self.open()
        self.install(opened['material'])
        self.exclude('E1')
        self.seal()
        pending = self.call(self.hall, 'POST', '/close', {'round': ROUND}, status=202)
        self.assertEqual(pending['order'], 'po')
        replay = self.seal()
        self.give_back(replay['artifact'])
        self.assertEqual(self.call(self.hall, 'POST', '/close', {'round': ROUND})['book'], 1)
