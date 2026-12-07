import unittest

from tests.portable_support import FULL, PORTABLE_CASE, ROUND, SINGLES, SCRIPT


class RoundTripTests(PORTABLE_CASE):
    def test_site_round_trip(self):
        page = self.seed()
        opened = self.open()
        material = opened['material']
        self.install(material)
        excluded = self.exclude('E1')
        self.hall.stop()
        sealed = self.seal()
        self.site.stop()
        self.hall.start()
        self.give_back(sealed['artifact'])
        book = self.call(self.hall, 'GET', '/books/1')
        self.assertEqual([row['receipt']['request_id'] for row in book['reviews']], ['E2'])
        self.assertEqual(book['pages'], opened['pages'])
        self.assertEqual(book['edition']['revision'], 1)
        self.call(self.hall, 'POST', '/close', {'round': ROUND})

    def test_material_stays_fixed_after_later_revision(self):
        import tests.portable_support as support
        from tests.support import transfer
        self.seed()
        opened = self.open()
        material = opened['material']
        self.install(material)
        self.call(self.hall, 'POST', '/publish',
                  {'script': SCRIPT, 'base': 1,
                   'actions': [{'op': 'insert', 'scene': 'I', 'at': 2, 'role': '丙', 'text': '亮灯'}]})
        pending = self.call(self.hall, 'POST', '/close', {'round': ROUND}, status=202)
        self.assertEqual(pending['coverage']['revision'], 1)
        sealed = self.seal()
        self.assertEqual(sealed['artifact']['record']['edition']['revision'], 1)
        self.give_back(sealed['artifact'])
        self.assertEqual(self.call(self.hall, 'GET', '/books/1')['edition']['revision'], 1)

    def test_singles_leave_handoff_pending_before_sealing(self):
        self.seed(receipts=SINGLES)
        opened = self.open()
        self.install(opened['material'])
        self.exclude('E1')
        pending = self.seal(status=202)
        self.assertEqual(pending['coverage']['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])

    def test_reading_view_reports_both_ends(self):
        self.seed()
        opened = self.open()
        self.install(opened['material'])
        self.exclude('E1')
        hall = self.view(self.hall)
        site = self.view(self.site)
        self.assertEqual(hall['policy'], 'site')
        self.assertEqual(site['policy'], 'site')
        self.assertEqual(hall['candidates'], ['E1', 'E2'])
        self.assertEqual(site['excluded'], ['E1'])
        self.assertEqual(site['status'], 'open')
        self.assertEqual(site['coverage']['pending_lines'], [])

    def test_unknown_references(self):
        self.seed()
        self.open()
        self.call(self.hall, 'GET', '/portable/missing', status=404, error='unknown_order')
        self.call(self.hall, 'POST', '/portable/withdraw',
                  {'request_id': 'w', 'order': 'po', 'receipt': 'NOPE'},
                  status=404, error='unknown_receipt')
        self.call(self.hall, 'POST', '/portable/withdraw',
                  {'request_id': 'w', 'order': 'po', 'receipt': ''},
                  status=400, error='invalid_request')
