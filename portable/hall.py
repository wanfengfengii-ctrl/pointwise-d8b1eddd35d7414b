from catalog.scenes import fields, identifier
from catalog.store import Problem, transaction
from portable import rules, store


def _candidate_status(db, order, receipt):
    """Return 'own', 'cross' or None for a receipt reference on this order."""
    if receipt in order['candidates']:
        return 'own'
    if store.orders_sharing_candidate(db, receipt, excluding=order['order']):
        return 'cross'
    if db.execute('SELECT 1 FROM review_receipt WHERE request_id = ?', (receipt,)).fetchone():
        return 'cross'
    return None


def _needs(order, receipt):
    return [{'kind': 'portable-exclusion', 'order': order['order'],
             'round': order['round'], 'revision': order['revision'], 'receipt': receipt}]


def _withdraw_result(order, receipt):
    return {'order': order['order'], 'receipt': receipt, 'status': 'withdrawn'}


def _pending_result(order, receipt):
    return {'order': order['order'], 'receipt': receipt, 'status': 'pending',
            'needs': _needs(order, receipt)}


def _existing_withdraw(db, order_id, receipt):
    return store.find_withdraw_for(db, order_id, receipt)


def withdraw(db, request):
    fields(request, ('request_id', 'order', 'receipt'))
    request_id = identifier(request['request_id'])
    order_id = identifier(request['order'])
    receipt = identifier(request['receipt'])
    with transaction(db):
        replayed = store.replay_success(db, 'withdraw', request_id,
                                        {'order': order_id, 'receipt': receipt})
        if replayed is not None:
            return 200, replayed
        order = store.get_order(db, order_id)
        status = _candidate_status(db, order, receipt)
        if status is None:
            raise Problem(404, 'unknown_receipt', 'review receipt was not found')
        if status == 'cross':
            raise Problem(409, 'cross_order', 'receipt belongs to another portable order or round')
        seal = store.find_seal(db, order_id)
        if seal is not None and receipt in seal['used']:
            raise Problem(409, 'receipt_in_book', 'receipt was actually used in the sealed book')
        existing = _existing_withdraw(db, order_id, receipt)
        if existing is not None:
            if existing['state'] == 'used':
                raise Problem(409, 'receipt_in_book', 'site already used this receipt')
            if existing['state'] == 'withdrawn':
                result = _withdraw_result(order, receipt)
                store.save_request(db, 'withdraw', request_id, order_id,
                                     {'order': order_id, 'receipt': receipt}, 200, result)
                return 200, result
            request_id = existing['request_id']
            result = _pending_result(order, receipt)
            store.save_request(db, 'withdraw', request_id, order_id,
                                 {'order': order_id, 'receipt': receipt}, 202, result)
            return 202, result
        if store.find_exclusion(db, order_id, receipt) is not None:
            result = _withdraw_result(order, receipt)
            store.save_request(db, 'withdraw', request_id, order_id,
                                 {'order': order_id, 'receipt': receipt}, 200, result)
            return 200, result
        if order['policy'] == 'dispatch' and receipt not in order['eligible']:
            store.add_retired(db, order_id, receipt)
            result = _withdraw_result(order, receipt)
            store.save_request(db, 'withdraw', request_id, order_id,
                                 {'order': order_id, 'receipt': receipt}, 200, result)
            return 200, result
        result = _pending_result(order, receipt)
        store.record_withdraw(db, request_id, order_id, receipt, 'pending', _needs(order, receipt))
        store.save_request(db, 'withdraw', request_id, order_id,
                             {'order': order_id, 'receipt': receipt}, 202, result)
        return 202, result

def _verify_exclusion(order, artifact, receipt):
    if not rules.is_exclusion(artifact, order['order'], order['token']):
        raise Problem(400, 'invalid_artifact', 'artifact is not this order\'s exclusion original')
    if artifact.get('receipt') != receipt:
        raise Problem(400, 'invalid_artifact', 'artifact names another receipt')


def _verify_seal(order, artifact, book):
    if not rules.is_seal(artifact, order['order'], order['token']):
        raise Problem(400, 'invalid_artifact', 'artifact is not this order\'s seal original')
    if artifact['book'] != book:
        raise Problem(400, 'invalid_artifact', 'artifact names another book')
    record = artifact['record']
    if store.digest({'book': book, 'record': record}) != artifact['digest']:
        raise Problem(400, 'invalid_artifact', 'artifact digest does not match its contents')
    expected = rules.book_payload(order['material'], excluded=artifact['excluded'])
    if record != expected:
        raise Problem(409, 'book_mismatch', 'sealed book does not match this order\'s fixed material')
    used = [row['receipt']['request_id'] for row in record['reviews']]
    if sorted(artifact['used']) != sorted(used):
        raise Problem(409, 'book_mismatch', 'sealed book use list does not match its contents')
    if book != order['reserved_book']:
        raise Problem(409, 'book_mismatch', 'sealed book number is not this order\'s reserved number')


def _settle(db, order, used=(), excluded=()):
    for entry in store.withdrawals(db, order['order']):
        if entry['state'] != 'pending':
            continue
        if entry['receipt'] in used:
            store.set_withdraw(db, entry['request_id'], 'used', entry['needs'])
            store.add_retired(db, order['order'], entry['receipt'])
        elif entry['receipt'] in excluded:
            store.set_withdraw(db, entry['request_id'], 'withdrawn', entry['needs'])


def return_artifact(db, request):
    fields(request, ('request_id', 'order', 'artifact'))
    request_id = identifier(request['request_id'])
    order_id = identifier(request['order'])
    artifact = request['artifact']
    if not isinstance(artifact, dict):
        raise Problem(400, 'invalid_artifact', 'artifact must be a JSON object')
    kind = artifact.get('kind')
    if kind not in ('portable-exclusion', 'portable-seal'):
        raise Problem(400, 'invalid_artifact', 'artifact kind is not recognizable')
    with transaction(db):
        replayed = store.replay_success(db, 'return', request_id,
                                        {'order': order_id, 'artifact': store.digest(artifact)})
        if replayed is not None:
            return 200, replayed
        order = store.get_order(db, order_id)
        if kind == 'portable-exclusion':
            receipt = artifact.get('receipt')
            if not isinstance(receipt, str) or not receipt:
                raise Problem(400, 'invalid_artifact', 'artifact is missing a receipt')
            status = _candidate_status(db, order, receipt)
            if status is None:
                raise Problem(404, 'unknown_receipt', 'review receipt was not found')
            if status == 'cross':
                raise Problem(409, 'cross_order', 'receipt belongs to another portable order or round')
            _verify_exclusion(order, artifact, receipt)
            seal = store.find_seal(db, order_id)
            if seal is not None and receipt in seal['used']:
                raise Problem(409, 'receipt_in_book', 'receipt was actually used in the sealed book')
            store.record_exclusion(db, order_id, receipt, artifact)
            _settle(db, order, excluded={receipt})
            result = {'order': order_id}
            store.save_request(db, 'return', request_id, order_id,
                                 {'order': order_id, 'artifact': store.digest(artifact)}, 200, result)
            return 200, result
        book = artifact.get('book')
        if not isinstance(book, int) or isinstance(book, bool):
            raise Problem(400, 'invalid_artifact', 'artifact is missing a book number')
        _verify_seal(order, artifact, book)
        existing = store.find_book(db, book)
        if existing is not None and existing != artifact['record']:
            raise Problem(409, 'book_conflict', 'book number already holds another book')
        existing_seal = store.find_seal(db, order_id)
        if existing_seal is not None and existing_seal['book'] != book:
            raise Problem(409, 'book_conflict', 'order already carries another sealed book')
        if existing is None:
            store.store_book(db, book, artifact['record'])
        conflict = store.excluded_receipts(db, order_id) & set(artifact['used'])
        if conflict:
            raise Problem(409, 'book_mismatch', 'sealed book uses receipts already excluded here')
        store.record_seal(db, order_id, request_id, book, artifact['used'],
                          artifact['excluded'], artifact)
        _settle(db, order, used=artifact['used'], excluded=artifact['excluded'])
        result = {'order': order_id}
        store.save_request(db, 'return', request_id, order_id,
                             {'order': order_id, 'artifact': store.digest(artifact)}, 200, result)
        return 200, result
