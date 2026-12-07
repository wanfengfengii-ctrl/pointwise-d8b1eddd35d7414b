from catalog.scenes import fields, identifier
from catalog.store import Problem, transaction
from portable import rules, store


def _same_material(order, material):
    if material.get('order') != order['order'] or material.get('token') != order['token']:
        raise Problem(409, 'material_mismatch', 'material belongs to another portable order')
    fixed = order['material']
    for name in ('pages', 'candidates', 'eligible', 'revision', 'round', 'script'):
        if material.get(name) != fixed.get(name):
            raise Problem(409, 'material_mismatch', f'material {name} does not match the order')


def _adopt(db, material):
    store.create_order(db, material['order'], material['round'], material['script'],
                       material['revision'], material['policy'], material['pages'],
                       material['candidates'], material['eligible'], material,
                       material['token'], material['book'])
    return store.get_order(db, material['order'])


def _blocked(db, order, receipt):
    if store.find_exclusion(db, order['order'], receipt) is not None:
        return True
    for other in store.orders_sharing_candidate(db, receipt, excluding=order['order']):
        if store.find_seal(db, other) is not None:
            return True
    return False


def install(db, request):
    fields(request, ('request_id', 'material'))
    request_id = identifier(request['request_id'])
    material = request['material']
    if not rules.is_material(material):
        raise Problem(400, 'invalid_material', 'material is not a portable order document')
    with transaction(db):
        order = store.find_order(db, material['order'])
        if order is not None and material.get('token') != order['token']:
            raise Problem(409, 'material_mismatch', 'material belongs to another portable order')
        prior = store.find_request(db, 'install', request_id)
        if prior is not None:
            if prior['params'] != {'order': material['order'], 'token': material['token']}:
                raise Problem(409, 'request_conflict', 'install number already carries other material')
            return prior['status'], prior['result']
        if order is None:
            order = _adopt(db, material)
        else:
            _same_material(order, material)
        store.record_install(db, request_id, order['order'], material)
        result = {'order': order['order'], 'status': 'installed'}
        store.save_request(db, 'install', request_id, order['order'],
                           {'order': order['order'], 'token': material['token']}, 200, result)
        return 200, result


def exclude(db, request):
    fields(request, ('request_id', 'order', 'receipt'))
    request_id = identifier(request['request_id'])
    order_id = identifier(request['order'])
    receipt = identifier(request['receipt'])
    with transaction(db):
        replayed = store.replay_success(db, 'exclude', request_id,
                                        {'order': order_id, 'receipt': receipt})
        if replayed is not None:
            return 200, replayed
        order = store.get_order(db, order_id)
        if receipt not in order['candidates']:
            if db.execute('SELECT 1 FROM review_receipt WHERE request_id = ?',
                          (receipt,)).fetchone():
                raise Problem(409, 'cross_order', 'receipt belongs to another order or round')
            raise Problem(404, 'unknown_receipt', 'review receipt was not found')
        seal = store.find_seal(db, order_id)
        if seal is not None and receipt in seal['used']:
            raise Problem(409, 'receipt_in_book', 'receipt is already in this order\'s book')
        existing = store.find_exclusion(db, order_id, receipt)
        if existing is not None:
            result = {'order': order_id, 'receipt': receipt, 'status': 'excluded',
                      'artifact': existing}
            store.save_request(db, 'exclude', request_id, order_id,
                                 {'order': order_id, 'receipt': receipt}, 200, result)
            return 200, result
        if _blocked(db, order, receipt):
            raise Problem(409, 'receipt_in_book', 'receipt was already excluded or used elsewhere')
        artifact = {'kind': 'portable-exclusion', 'order': order_id, 'token': order['token'],
                    'round': order['round'], 'revision': order['revision'], 'receipt': receipt}
        store.record_exclusion(db, order_id, receipt, artifact)
        store.add_retired(db, order_id, receipt)
        result = {'order': order_id, 'receipt': receipt, 'status': 'excluded',
                  'artifact': artifact}
        store.save_request(db, 'exclude', request_id, order_id,
                             {'order': order_id, 'receipt': receipt}, 200, result)
        return 200, result


def seal(db, request):
    fields(request, ('request_id', 'order'))
    request_id = identifier(request['request_id'])
    order_id = identifier(request['order'])
    with transaction(db):
        replayed = store.replay_success(db, 'seal', request_id, {'order': order_id})
        if replayed is not None:
            return 200, replayed
        order = store.get_order(db, order_id)
        existing = store.find_seal(db, order_id)
        if existing is not None:
            result = {'order': order_id, 'status': 'closed', 'book': existing['book'],
                      'artifact': existing['artifact']}
            store.save_request(db, 'seal', request_id, order_id, {'order': order_id}, 200, result)
            return 200, result
        if not store.installed(db, order_id):
            raise Problem(409, 'order_not_installed', 'order has not been installed at this site')
        material = order['material']
        excluded = sorted(store.excluded_receipts(db, order_id))
        retired = sorted(store.retired(db, order_id))
        coverage = rules.coverage_document(material, excluded=excluded, retired=retired)
        if coverage['pending_lines'] or coverage['pending_handoffs']:
            result = {'order': order_id, 'status': 'pending', 'coverage': coverage}
            store.save_request(db, 'seal', request_id, order_id, {'order': order_id}, 202, result)
            return 202, result
        book = order['reserved_book']
        if store.book_taken(db, book):
            raise Problem(409, 'book_conflict', 'reserved book number is no longer free')
        record = rules.book_payload(material, excluded=excluded, retired=retired)
        used = [row['receipt']['request_id'] for row in record['reviews']]
        artifact = {'kind': 'portable-seal', 'order': order_id, 'token': order['token'],
                    'round': order['round'], 'revision': order['revision'], 'book': book,
                    'used': used, 'excluded': excluded, 'record': record,
                    'digest': store.digest({'book': book, 'record': record})}
        store.record_seal(db, order_id, request_id, book, used, excluded, artifact)
        store.store_book(db, book, record)
        result = {'order': order_id, 'status': 'closed', 'book': book, 'artifact': artifact}
        store.save_request(db, 'seal', request_id, order_id, {'order': order_id}, 200, result)
        return 200, result
