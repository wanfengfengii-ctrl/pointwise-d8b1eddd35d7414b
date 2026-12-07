import tempfile
import unittest
from pathlib import Path

from tests.support import LocalService, line, scene, transfer

SCRIPT = 'night-reading'
ROUND = 'night-table'

FULL = (('E1', (1, 2)), ('E2', (1, 2)))
SINGLES = (('E1', (1, 2)), ('S1', (1,)), ('S2', (2,)))


class PortableCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.hall = self.enterContext(LocalService(root / 'hall.sqlite3'))
        self.site = self.enterContext(LocalService(root / 'site.sqlite3'))

    def call(self, desk, method, path, body=None, *, status=200, error=None):
        seen, document = desk.request(method, path, body)
        self.assertEqual(seen, status, document)
        if error is not None:
            self.assertEqual(document['error'], error)
        return document

    def seed(self, receipts=FULL):
        lines = [line('甲', '进门'), line('乙', '停步')]
        self.call(self.hall, 'POST', '/import',
                  {'script': SCRIPT, 'scenes': [scene('I', *lines)]})
        self.call(self.hall, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        page = self.call(self.hall, 'POST', '/issue',
                         {'round': ROUND, 'script': SCRIPT, 'revision': 1, 'scene': 'I'})
        for receipt, positions in receipts:
            self.call(self.hall, 'POST', '/review',
                      {'request_id': receipt, 'page': page['page'], 'positions': list(positions)})
        return page

    def open(self, order='po', *, status=200):
        return self.call(self.hall, 'POST', '/portable/open',
                         {'order': order, 'round': ROUND}, status=status)

    def install(self, material, request_id='i1', *, status=200):
        return self.call(self.site, 'POST', '/portable/install',
                         {'request_id': request_id, 'material': material}, status=status)

    def exclude(self, receipt, request_id='x1', order='po', *, status=200):
        return self.call(self.site, 'POST', '/portable/exclude',
                         {'request_id': request_id, 'order': order, 'receipt': receipt}, status=status)

    def seal(self, request_id='c1', order='po', *, status=200):
        return self.call(self.site, 'POST', '/portable/seal',
                         {'request_id': request_id, 'order': order}, status=status)

    def give_back(self, artifact, request_id='r1', order='po', *, status=200):
        return self.call(self.hall, 'POST', '/portable/return',
                         {'request_id': request_id, 'order': order, 'artifact': artifact}, status=status)

    def view(self, desk, order='po', *, status=200):
        return self.call(desk, 'GET', '/portable/' + order, status=status)


PORTABLE_CASE = PortableCase
