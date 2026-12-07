from records.retrieve import retrieve_book
from portable import rules, store


def book(db, number):
    payload = store.find_book(db, number)
    if payload is not None:
        return {'book': number, **payload}
    return retrieve_book(db, number)


def view(db, order_id):
    order = store.get_order(db, order_id)
    seal = store.find_seal(db, order_id)
    document = {
        'order': order['order'], 'round': order['round'], 'revision': order['revision'],
        'policy': order['policy'], 'pages': order['pages'],
        'candidates': order['candidates'], 'eligible': order['eligible'],
        'status': 'closed' if seal is not None else 'open',
        'book': None if seal is None else seal['book'],
        'installed': store.installed(db, order_id),
        'installs': store.installs(db, order_id),
        'excluded': sorted(store.excluded_receipts(db, order_id)),
        'exclusions': list(store.exclusions(db, order_id)),
        'retired': sorted(store.retired(db, order_id)),
        'withdrawals': store.withdrawals(db, order_id),
    }
    if seal is None:
        document['used'] = []
        document['coverage'] = rules.coverage_document(
            order['material'], excluded=store.excluded_receipts(db, order_id),
            retired=store.retired(db, order_id))
    else:
        document['used'] = seal['used']
        document['excluded'] = seal['excluded']
        document['seal_artifact'] = seal['artifact']
    return document


def close_status(db, round_id):
    """Answer POST /close for a round whose portable order owns the book.

    The hall only signs the book once the site's sealed original is returned,
    even when the frozen material was complete at opening time.
    """
    order = store.order_for_round(db, round_id)
    if order is None:
        return None
    seal = store.find_seal(db, order['order'])
    if seal is not None:
        return 200, {'status': 'closed', 'book': seal['book'], 'revision': order['revision']}
    coverage = rules.coverage_document(order['material'],
                                       excluded=store.excluded_receipts(db, order['order']),
                                       retired=store.retired(db, order['order']))
    return 202, {'status': 'pending', 'order': order['order'], 'coverage': coverage}