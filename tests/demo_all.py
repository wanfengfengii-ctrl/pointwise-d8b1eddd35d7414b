import tempfile
import unittest
from pathlib import Path

from tests.portable_demo import run_demo
from tests.support import LocalService
from tests.test_workday import run_workday


def main():
    with tempfile.TemporaryDirectory() as directory:
        with LocalService(Path(directory) / 'workday.sqlite3') as app:
            run_workday(app, unittest.TestCase(), emit=True)
    run_demo()


if __name__ == '__main__':
    main()
