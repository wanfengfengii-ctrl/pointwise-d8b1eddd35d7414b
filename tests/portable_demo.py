import json
import tempfile
from pathlib import Path

from tests.support import LocalService, line, scene


def call(desk, method, path, body=None, *, status=200):
    seen, document = desk.request(method, path, body)
    if seen != status:
        raise AssertionError(f'{method} {path} expected {status}, got {seen}: {document}')
    return document


def run_demo(emit=True):
    """Demonstrate the portable book: E1 excluded off-line, E2 signs the book."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with LocalService(root / 'hall.sqlite3') as hall, LocalService(root / 'site.sqlite3') as site:
            script, round_id = 'demo-reading', 'demo-table'
            lines = [line('甲', '进门'), line('乙', '停步')]
            call(hall, 'POST', '/import', {'script': script, 'scenes': [scene('I', *lines)]})
            call(hall, 'POST', '/publish', {'script': script, 'base': None, 'actions': []})
            page = call(hall, 'POST', '/issue',
                        {'round': round_id, 'script': script, 'revision': 1, 'scene': 'I'})
            for receipt in ('E1', 'E2'):
                call(hall, 'POST', '/review',
                     {'request_id': receipt, 'page': page['page'], 'positions': [1, 2]})
            opened = call(hall, 'POST', '/portable/open',
                          {'order': 'demo-order', 'round': round_id})
            call(site, 'POST', '/portable/install',
                 {'request_id': 'demo-install', 'material': opened['material']})
            excluded = call(site, 'POST', '/portable/exclude',
                            {'request_id': 'demo-exclude', 'order': 'demo-order', 'receipt': 'E1'})
            hall.stop()
            sealed = call(site, 'POST', '/portable/seal',
                          {'request_id': 'demo-seal', 'order': 'demo-order'})
            hall.start()
            call(hall, 'POST', '/portable/return',
                 {'request_id': 'demo-return', 'order': 'demo-order', 'artifact': sealed['artifact']})
            book = call(hall, 'GET', '/books/' + str(sealed['book']))
            result = {
                'order': opened['order'],
                'policy': opened['policy'],
                'candidates': opened['candidates'],
                'excluded': excluded['artifact']['receipt'],
                'book': sealed['book'],
                'used': [row['receipt']['request_id'] for row in book['reviews']],
                'edition': book['edition']['revision'],
            }
            if emit:
                print('PORTABLE_DEMO ' + json.dumps(result, ensure_ascii=False, sort_keys=True))
            return result


if __name__ == '__main__':
    run_demo()
