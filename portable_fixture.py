import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from tests.support import LocalService


FULL = (("E1", (1, 2)), ("E2", (1, 2)))
SINGLES = (("S1", (1,)), ("S2", (2,)))
SCRIPT = "night-reading"
ROUND = "night-table"


@contextmanager
def desks():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with LocalService(root / "hall.sqlite3") as hall, LocalService(root / "site.sqlite3") as site:
            yield hall, site


def call(desk, method, path, body=None, *, status=200):
    seen, document = desk.request(method, path, body)
    if seen != status:
        raise AssertionError(f"{method} {path} expected {status}, got {seen}: {document}")
    return document


def deliver(desk, path, body):
    return desk.request("POST", path, json.loads(json.dumps(body, ensure_ascii=False)))


def deliver_without_reply(desk, path, body):
    deliver(desk, path, body)


def seed(desk, receipts=FULL):
    lines = [{"role": "甲", "text": "进门"}, {"role": "乙", "text": "停步"}]
    call(desk, "POST", "/import", {"script": SCRIPT, "scenes": [{"scene": "I", "lines": lines}]})
    call(desk, "POST", "/publish", {"script": SCRIPT, "base": None, "actions": []})
    page = call(desk, "POST", "/issue", {"round": ROUND, "script": SCRIPT, "revision": 1, "scene": "I"})
    for receipt, positions in receipts:
        call(desk, "POST", "/review", {"request_id": receipt, "page": page["page"], "positions": list(positions)})
    return page


def run_fixture(hall, site):
    check = unittest.TestCase()
    seed(hall)
    hall_close = call(hall, "POST", "/close", {"round": ROUND})
    hall_path = "/books/" + str(hall_close["book"])
    hall_book = call(hall, "GET", hall_path)
    check.assertEqual([row["receipt"]["request_id"] for row in hall_book["reviews"]], ["E1", "E2"])
    call(site, "GET", "/receipts/E1", status=404)
    hall.stop()

    page = seed(site, SINGLES)
    pending = call(site, "POST", "/close", {"round": ROUND})
    check.assertEqual(pending["status"], "pending")
    check.assertEqual(pending["coverage"]["pending_lines"], [])
    handoffs = [{"scene": "I", "positions": [1, 2], "roles": ["甲", "乙"]}]
    check.assertEqual(pending["coverage"]["pending_handoffs"], handoffs)

    request = {"request_id": "E2", "page": page["page"], "positions": [1, 2]}
    deliver_without_reply(site, "/review", request)
    site.restart()
    site_receipt = call(site, "GET", "/receipts/E2")
    check.assertTrue(site_receipt["applicable"])
    check.assertEqual(call(site, "POST", "/review", request), site_receipt)
    site_close = call(site, "POST", "/close", {"round": ROUND})
    check.assertEqual(site_close["status"], "closed")
    site_book = call(site, "GET", "/books/" + str(site_close["book"]))
    site_sources = [row["receipt"]["request_id"] for row in site_book["reviews"]]
    check.assertEqual(site_sources, ["S1", "S2", "E2"])

    hall.start()
    check.assertEqual(call(hall, "GET", hall_path), hall_book)
    print(json.dumps({"pending_with_singles": pending["coverage"]["pending_handoffs"],
                      "site_book_receipts": site_sources,
                      "hall_book_receipts": [row["receipt"]["request_id"] for row in hall_book["reviews"]]},
                     ensure_ascii=False))


def main():
    with desks() as (hall, site):
        run_fixture(hall, site)


if __name__ == "__main__":
    main()
