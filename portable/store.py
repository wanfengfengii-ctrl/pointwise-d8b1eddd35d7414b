import hashlib
import json

from catalog.store import Problem


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def ensure_portable_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS portable_order (
        order_id TEXT PRIMARY KEY, round_id TEXT NOT NULL, script TEXT NOT NULL,
        revision INTEGER NOT NULL, policy TEXT NOT NULL, pages TEXT NOT NULL,
        candidates TEXT NOT NULL, eligible TEXT NOT NULL, material TEXT NOT NULL,
        token TEXT NOT NULL, reserved_book INTEGER NOT NULL, created_seq INTEGER NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_retired (
        order_id TEXT NOT NULL, receipt_id TEXT NOT NULL,
        PRIMARY KEY (order_id, receipt_id)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_exclusion (
        seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL, receipt_id TEXT NOT NULL,
        artifact TEXT NOT NULL, UNIQUE (order_id, receipt_id)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_seal (
        order_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, book INTEGER NOT NULL,
        used TEXT NOT NULL, excluded TEXT NOT NULL, artifact TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_install (
        request_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, material_hash TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_withdraw (
        seq INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, order_id TEXT NOT NULL,
        receipt_id TEXT NOT NULL, state TEXT NOT NULL, needs TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_request (
        action TEXT NOT NULL, request_id TEXT NOT NULL, order_id TEXT NOT NULL,
        params TEXT NOT NULL, status INTEGER NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY (action, request_id)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_book (
        book INTEGER PRIMARY KEY, payload TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS portable_order_by_round ON portable_order(round_id, created_seq)')
    db.execute('CREATE INDEX IF NOT EXISTS portable_withdraw_lookup ON portable_withdraw(order_id, receipt_id)')


def _loads(value):
    return None if value is None else json.loads(value)


def _next(db, table, column='seq'):
    return db.execute(f'SELECT COALESCE(MAX({column}), 0) + 1 FROM {table}').fetchone()[0]


_ORDER_COLUMNS = ('order_id, round_id, script, revision, policy, pages, candidates, eligible, '
                  'material, token, reserved_book')


def _order_document(row):
    (order_id, round_id, script, revision, policy, pages, candidates, eligible, material,
     token, reserved_book) = row
    return {'order': order_id, 'round': round_id, 'script': script, 'revision': revision,
            'policy': policy, 'pages': _loads(pages), 'candidates': _loads(candidates),
            'eligible': _loads(eligible), 'material': _loads(material), 'token': token,
            'reserved_book': reserved_book}


def find_order(db, order):
    row = db.execute(f'SELECT {_ORDER_COLUMNS} FROM portable_order WHERE order_id = ?',
                     (order,)).fetchone()
    return None if row is None else _order_document(row)


def get_order(db, order):
    found = find_order(db, order)
    if found is None:
        raise Problem(404, 'unknown_order', 'portable order was not found')
    return found


def create_order(db, order, round_id, script, revision, policy, pages, candidates, eligible,
                 material, token, reserved_book):
    db.execute('''INSERT INTO portable_order(order_id, round_id, script, revision, policy, pages,
            candidates, eligible, material, token, reserved_book, created_seq)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
               (order, round_id, script, revision, policy, canonical(pages),
                canonical(list(candidates)), canonical(list(eligible)), canonical(material),
                token, reserved_book, _next(db, 'portable_order', 'created_seq')))


def order_for_round(db, round_id):
    row = db.execute('SELECT order_id FROM portable_order WHERE round_id = ? ORDER BY created_seq',
                     (round_id,)).fetchone()
    return None if row is None else find_order(db, row[0])


def orders_sharing_candidate(db, receipt, *, excluding):
    return [order for (order,) in db.execute(
        'SELECT order_id FROM portable_order WHERE order_id != ? ORDER BY created_seq',
        (excluding,)) if receipt in find_order(db, order)['candidates']]


def record_exclusion(db, order, receipt, artifact):
    db.execute('''INSERT OR IGNORE INTO portable_exclusion(order_id, receipt_id, artifact)
        VALUES (?, ?, ?)''', (order, receipt, canonical(artifact)))


def add_retired(db, order, receipt):
    db.execute('INSERT OR IGNORE INTO portable_retired VALUES (?, ?)', (order, receipt))


def retired(db, order):
    return {receipt for (receipt,) in db.execute(
        'SELECT receipt_id FROM portable_retired WHERE order_id = ?', (order,))}


def find_exclusion(db, order, receipt):
    row = db.execute('SELECT artifact FROM portable_exclusion WHERE order_id = ? AND receipt_id = ?',
                     (order, receipt)).fetchone()
    return None if row is None else _loads(row[0])


def exclusions(db, order):
    return [{'receipt': receipt, 'artifact': _loads(artifact)}
            for receipt, artifact in db.execute(
                '''SELECT receipt_id, artifact FROM portable_exclusion
                   WHERE order_id = ? ORDER BY seq''', (order,))]


def excluded_receipts(db, order):
    return {receipt for (receipt,) in db.execute(
        'SELECT receipt_id FROM portable_exclusion WHERE order_id = ?', (order,))}


def find_seal(db, order):
    row = db.execute('SELECT request_id, book, used, excluded, artifact FROM portable_seal '
                     'WHERE order_id = ?', (order,)).fetchone()
    return None if row is None else {
        'request_id': row[0], 'book': row[1], 'used': _loads(row[2]),
        'excluded': _loads(row[3]), 'artifact': _loads(row[4])}


def record_seal(db, order, request_id, book, used, excluded, artifact):
    db.execute('''INSERT INTO portable_seal(order_id, request_id, book, used, excluded, artifact)
        VALUES (?, ?, ?, ?, ?, ?)''',
               (order, request_id, book, canonical(list(used)), canonical(list(excluded)),
                canonical(artifact)))


def record_install(db, request_id, order, material):
    db.execute('INSERT INTO portable_install VALUES (?, ?, ?)',
               (request_id, order, digest(material)))


def installed(db, order):
    return db.execute('SELECT 1 FROM portable_install WHERE order_id = ? LIMIT 1',
                      (order,)).fetchone() is not None


def installs(db, order):
    return [request for (request,) in db.execute(
        'SELECT request_id FROM portable_install WHERE order_id = ? ORDER BY request_id', (order,))]


def find_withdraw(db, request_id):
    row = db.execute('''SELECT request_id, order_id, receipt_id, state, needs
        FROM portable_withdraw WHERE request_id = ?''', (request_id,)).fetchone()
    return None if row is None else {'request_id': row[0], 'order': row[1], 'receipt': row[2],
                                     'state': row[3], 'needs': _loads(row[4])}


def find_withdraw_for(db, order, receipt):
    row = db.execute('''SELECT request_id FROM portable_withdraw
        WHERE order_id = ? AND receipt_id = ? ORDER BY seq DESC''', (order, receipt)).fetchone()
    return None if row is None else find_withdraw(db, row[0])


def record_withdraw(db, request_id, order, receipt, state, needs):
    db.execute('''INSERT INTO portable_withdraw(request_id, order_id, receipt_id, state, needs)
        VALUES (?, ?, ?, ?, ?)''',
               (request_id, order, receipt, state, canonical(list(needs))))


def set_withdraw(db, request_id, state, needs):
    db.execute('UPDATE portable_withdraw SET state = ?, needs = ? WHERE request_id = ?',
               (state, canonical(list(needs)), request_id))


def withdrawals(db, order):
    return [{'request_id': row[0], 'receipt': row[2], 'state': row[3], 'needs': _loads(row[4])}
            for row in db.execute('''SELECT request_id, order_id, receipt_id, state, needs
                FROM portable_withdraw WHERE order_id = ? ORDER BY seq''', (order,))]


def find_request(db, action, request_id):
    row = db.execute('''SELECT params, status, result FROM portable_request
        WHERE action = ? AND request_id = ?''', (action, request_id)).fetchone()
    return None if row is None else {'params': _loads(row[0]), 'status': row[1],
                                     'result': _loads(row[2])}


def save_request(db, action, request_id, order, params, status, result):
    db.execute('''INSERT INTO portable_request(action, request_id, order_id, params, status, result)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(action, request_id) DO UPDATE SET status = excluded.status, result = excluded.result''',
               (action, request_id, order, canonical(params), status, canonical(result)))


def check_request(db, action, request_id, params):
    prior = find_request(db, action, request_id)
    if prior is not None and prior['params'] != params:
        raise Problem(409, 'request_conflict', 'request number already carries different parameters')
    return prior


def replay_success(db, action, request_id, params):
    """Only a completed (200) request can be replayed; pending ones are reworked."""
    prior = check_request(db, action, request_id, params)
    if prior is None or prior['status'] != 200:
        return None
    return prior['result']


def store_book(db, book, payload):
    db.execute('INSERT INTO portable_book VALUES (?, ?)', (book, canonical(payload)))


def find_book(db, book):
    row = db.execute('SELECT payload FROM portable_book WHERE book = ?', (book,)).fetchone()
    return None if row is None else _loads(row[0])


def book_taken(db, book):
    if find_book(db, book) is not None:
        return True
    return db.execute('SELECT 1 FROM rehearsal_book WHERE book = ?', (book,)).fetchone() is not None


def next_book_number(db):
    candidates = [1]
    for table in ('rehearsal_book', 'portable_book'):
        row = db.execute(f'SELECT COALESCE(MAX(book), 0) FROM {table}').fetchone()
        candidates.append(row[0] + 1)
    row = db.execute('SELECT COALESCE(MAX(reserved_book), 0) FROM portable_order').fetchone()
    candidates.append(row[0] + 1)
    return max(candidates)
