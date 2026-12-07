import secrets
from itertools import pairwise

from catalog.scenes import fields, identifier
from catalog.store import Problem, transaction
from edition.revisions import get_current_revision, get_revision
from pages.lookup import list_round_pages
from pages.rounds import get_round
from portable import rules, store
from review.applicability import assess_selection
from review.receipts import list_round_receipts
from review.requirements import HandoffRequirement, LineRequirement, build_requirements


def _evidence_rows(db, receipts, fixed):
    rows = []
    for receipt in receipts:
        if not receipt.applicable:
            continue
        assessment = assess_selection(db, receipt.source, fixed)
        if not assessment.applicable:
            continue
        rows.append({
            'receipt': receipt.document(),
            'current': assessment.location_document(),
            'lines': [LineRequirement(line).key for line in assessment.positions],
            'handoffs': [list(HandoffRequirement(first, second).key)
                         for first, second in pairwise(assessment.positions)
                         if first.occurrence.role != second.occurrence.role],
        })
    return rows


def _requirement_rows(requirements):
    return {
        'lines': [{'key': line.key, 'scene': line.line.scene,
                   'position': line.line.position, 'role': line.line.occurrence.role}
                  for line in requirements.lines],
        'handoffs': [{'key': list(handoff.key), 'scene': handoff.first.scene,
                      'positions': [handoff.first.position, handoff.second.position],
                      'roles': [handoff.first.occurrence.role, handoff.second.occurrence.role]}
                     for handoff in requirements.handoffs],
    }


def _fixed_pages(db, round_id):
    """Freeze the pages this round had already claimed when the order opened."""
    return [page.document() for page in list_round_pages(db, round_id)]


def _document(order, excluded, retired):
    document = {'order': order['order'], 'round': order['round'],
                'revision': order['revision'], 'policy': order['policy'],
                'pages': order['pages'], 'candidates': order['candidates'],
                'eligible': order['eligible'], 'material': order['material']}
    if not rules.complete(order['material'], excluded=excluded, retired=retired):
        document['coverage'] = rules.coverage_document(order['material'],
                                                       excluded=excluded, retired=retired)
        return 202, document
    return 200, document


def open_order(db, request):
    fields(request, ('order', 'round'))
    order_id = identifier(request['order'])
    round_id = identifier(request['round'])
    with transaction(db):
        existing = store.find_order(db, order_id)
        if existing is not None:
            if existing['round'] != round_id:
                raise Problem(409, 'order_conflict', 'portable order already names another round')
            return _document(existing, store.excluded_receipts(db, order_id),
                             store.retired(db, order_id))
        rehearsal = get_round(db, round_id)
        if store.order_for_round(db, round_id) is not None:
            raise Problem(409, 'order_conflict', 'this round already has a portable order')
        if db.execute('SELECT 1 FROM rehearsal_book WHERE round_id = ?', (round_id,)).fetchone():
            raise Problem(409, 'already_closed', 'this round already has a signed book')
        current = get_current_revision(db, rehearsal.script)
        fixed = get_revision(db, rehearsal.script, current.revision)
        pages = _fixed_pages(db, round_id)
        evidence = _evidence_rows(db, list_round_receipts(db, round_id), fixed)
        candidates = [entry['receipt']['request_id'] for entry in evidence]
        material = {
            'kind': 'portable-material', 'order': order_id, 'round': round_id,
            'script': rehearsal.script, 'revision': current.revision, 'policy': rules.POLICY,
            'pages': pages, 'candidates': candidates, 'eligible': list(candidates),
            'book': store.next_book_number(db), 'token': secrets.token_hex(16),
            'edition': fixed.document(),
            'requirements': _requirement_rows(build_requirements(fixed)),
            'evidence': evidence,
        }
        store.create_order(db, order_id, round_id, rehearsal.script, current.revision,
                           rules.POLICY, pages, candidates, candidates, material,
                           material['token'], material['book'])
        order = store.get_order(db, order_id)
        return _document(order, set(), set())
