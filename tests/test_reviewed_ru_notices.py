from datetime import date
import unittest
from unittest.mock import patch

from scripts import publish_reviewed_ru_notices as notices


class ReviewedRuNoticesTest(unittest.TestCase):
    path = 'menus/ufu-uberlandia/rus/santa-monica'
    phases = notices.NOTICES[path]

    def test_switches_from_holiday_closure_to_special_hours_then_expires(self):
        closed = notices.plan(self.phases, {}, date(2026, 12, 24))
        self.assertEqual(closed['messageTitle'], 'Recesso')
        reopened = notices.plan(self.phases, closed, date(2027, 1, 4))
        self.assertEqual(reopened['messageTitle'], 'Horário especial')
        self.assertEqual(notices.plan(self.phases, reopened, date(2027, 3, 1)),
                         {'displayMessage': False, 'messageTitle': None, 'messageContent': None})

    def test_preserves_unrelated_notices(self):
        entry = {'displayMessage': True, 'messageTitle': 'Manutenção', 'messageContent': 'Aviso local'}
        self.assertEqual(notices.plan(self.phases, entry, date(2026, 12, 24)), {})
        self.assertEqual(notices.plan(self.phases, entry, date(2027, 3, 1)), {})

    def test_writes_notice_fields_only_and_confirms_read_back(self):
        entry = {'name': 'RU Santa Mônica', 'status': 'online'}
        missing_path = 'menus/unused/rus/missing'

        class FakeFirebase:
            def call(_self, path, data=None):
                if data is None:
                    return dict(entry) if path == self.path else None
                self.assertEqual(path, '')
                for key, value in data.items():
                    self.assertTrue(key.startswith(self.path + '/'))
                    entry[key.rsplit('/', 1)[1]] = value

        with patch.dict(notices.NOTICES, {self.path: self.phases, missing_path: self.phases}, clear=True):
            notices.apply(FakeFirebase(), date(2026, 12, 24))
        self.assertTrue(entry['displayMessage'])
        self.assertEqual(entry['status'], 'online')
