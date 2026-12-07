import json

POLICY = 'site'


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def line_row(line):
    return {'scene': line['scene'], 'position': line['position'], 'role': line['role']}


def handoff_row(handoff):
    return {'scene': handoff['scene'], 'positions': list(handoff['positions']),
            'roles': list(handoff['roles'])}


def usable_evidence(material, excluded=(), retired=()):
    """Evidence entries this order may still use against its fixed edition."""
    eligible = set(material['eligible'])
    blocked = set(excluded) | set(retired)
    return [entry for entry in material['evidence']
            if entry['receipt']['request_id'] in eligible
            and entry['receipt']['request_id'] not in blocked]


def coverage_document(material, excluded=(), retired=()):
    requirements = material['requirements']
    used = usable_evidence(material, excluded, retired)
    line_keys = set()
    handoff_keys = set()
    for entry in used:
        line_keys.update(entry['lines'])
        handoff_keys.update(tuple(key) for key in entry['handoffs'])
    return {
        'round': material['round'], 'script': material['script'],
        'revision': material['revision'],
        'pending_lines': [line_row(row) for row in requirements['lines']
                          if row['key'] not in line_keys],
        'pending_handoffs': [handoff_row(row) for row in requirements['handoffs']
                             if tuple(row['key']) not in handoff_keys],
        'effective_requests': [entry['receipt']['request_id'] for entry in used],
    }


def complete(material, excluded=(), retired=()):
    report = coverage_document(material, excluded, retired)
    return not (report['pending_lines'] or report['pending_handoffs'])


def book_payload(material, excluded=(), retired=()):
    used = usable_evidence(material, excluded, retired)
    reviews = [{'receipt': entry['receipt'], 'current': entry['current']} for entry in used]
    return {'round': material['round'], 'edition': material['edition'],
            'pages': list(material['pages']), 'reviews': reviews}


def is_material(value):
    if not isinstance(value, dict) or value.get('kind') != 'portable-material':
        return False
    for name in ('order', 'round', 'script', 'policy', 'token'):
        if not isinstance(value.get(name), str) or not value[name]:
            return False
    for name in ('revision', 'book'):
        if not isinstance(value.get(name), int) or isinstance(value[name], bool):
            return False
    for name in ('pages', 'candidates', 'eligible', 'evidence'):
        if not isinstance(value.get(name), list):
            return False
    requirements = value.get('requirements')
    if not isinstance(requirements, dict):
        return False
    if not isinstance(requirements.get('lines'), list):
        return False
    if not isinstance(requirements.get('handoffs'), list):
        return False
    return isinstance(value.get('edition'), dict)


def is_exclusion(value, order, token):
    return (isinstance(value, dict) and value.get('kind') == 'portable-exclusion'
            and value.get('order') == order and value.get('token') == token
            and isinstance(value.get('receipt'), str) and bool(value['receipt']))


def is_seal(value, order, token):
    return (isinstance(value, dict) and value.get('kind') == 'portable-seal'
            and value.get('order') == order and value.get('token') == token
            and isinstance(value.get('book'), int) and not isinstance(value.get('book'), bool)
            and isinstance(value.get('used'), list) and isinstance(value.get('excluded'), list)
            and isinstance(value.get('record'), dict) and isinstance(value.get('digest'), str))
