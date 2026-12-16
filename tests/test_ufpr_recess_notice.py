import datetime as dt
import unittest

from scripts.publish_ufpr_recess_notice import CONTENT, PATH, TITLE, apply, plan


class FakeFirebase:
    def __init__(self):
        self.entry = {'name': 'RU Politécnico', 'status': 'beta', 'displayMessage': False}

    def call(self, path, data=None):
        assert path == PATH
        if data is not None:
            self.entry.update(data)
        return dict(self.entry)


class UfprRecessTests(unittest.TestCase):
    def test_publish_and_expire_only_the_notice(self):
        db = FakeFirebase()
        apply(db, dt.date(2026, 12, 16))
        self.assertTrue(db.entry['displayMessage'])
        self.assertEqual(db.entry['messageContent'], CONTENT)
        apply(db, dt.date(2027, 1, 10))
        self.assertTrue(db.entry['displayMessage'])
        apply(db, dt.date(2027, 1, 11))
        self.assertFalse(db.entry['displayMessage'])
        self.assertIsNone(db.entry['messageTitle'])
        self.assertEqual(db.entry['status'], 'beta')

    def test_preserve_other_active_notice(self):
        other = {'displayMessage': True, 'messageTitle': TITLE, 'messageContent': 'Outro aviso'}
        with self.assertRaises(RuntimeError):
            plan(other, dt.date(2026, 12, 16))
        self.assertEqual(plan(other, dt.date(2027, 1, 11)), {})
