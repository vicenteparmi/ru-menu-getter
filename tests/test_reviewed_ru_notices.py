from datetime import date
import unittest
from unittest.mock import patch

from collection_pauses import is_paused, parse_pauses
from scripts import publish_reviewed_ru_notices as notices


class ReviewedRuNoticesTest(unittest.TestCase):
    path = 'menus/ufu-uberlandia/rus/santa-monica'
    phases = notices.NOTICES[path]

    def test_notice_and_pause_share_dates_while_special_hours_keep_collection(self):
        periods = notices.initial_entries(self.path, self.phases)
        closed = notices.plan(periods, {}, self.phases, date(2026, 12, 24))
        self.assertEqual(closed['messageTitle'], 'Recesso')
        self.assertTrue(is_paused(date(2026, 12, 24), parse_pauses(periods)))
        reopened = notices.plan(periods, closed, self.phases, date(2027, 1, 4))
        self.assertEqual(reopened['messageTitle'], 'Horário especial')
        self.assertFalse(is_paused(date(2027, 1, 4), parse_pauses(periods)))
        self.assertFalse(notices.plan(periods, reopened, self.phases, date(2027, 3, 1))['displayMessage'])

    def test_ufsc_official_disjoint_cca_closures_and_curitibanos(self):
        cca = 'menus/ufsc-flo/rus/cca'
        pauses = parse_pauses(notices.initial_entries(cca, notices.NOTICES[cca]))
        for day in ('2026-12-24', '2026-12-27', '2026-12-31', '2027-01-03'):
            self.assertTrue(is_paused(date.fromisoformat(day), pauses))
        for day in ('2026-12-23', '2026-12-28', '2026-12-30', '2027-01-04'):
            self.assertFalse(is_paused(date.fromisoformat(day), pauses))
        cur = 'menus/ufsc-cur/rus/curitibanos'
        periods = notices.initial_entries(cur, notices.NOTICES[cur])
        pauses = parse_pauses(periods)
        self.assertTrue(is_paused(date(2026, 12, 19), pauses))
        self.assertTrue(is_paused(date(2027, 1, 31), pauses))
        self.assertFalse(is_paused(date(2027, 2, 1), pauses))
        self.assertEqual(notices.plan(periods, {}, notices.NOTICES[cur], date(2027, 2, 1))['messageTitle'],
                         'Horário especial')

    def test_preserves_unrelated_notices(self):
        entry = {'displayMessage': True, 'messageTitle': 'Manutenção', 'messageContent': 'Aviso local'}
        periods = notices.initial_entries(self.path, self.phases)
        self.assertEqual(notices.plan(periods, entry, self.phases, date(2026, 12, 24)), {})
        self.assertEqual(notices.plan(periods, entry, self.phases, date(2027, 3, 1)), {})

    def test_migration_preserves_existing_pauses_and_does_not_recreate_deleted_entries(self):
        from copy import deepcopy

        manual = {'startDate': '2026-12-21', 'endDate': '2026-12-22'}
        root = {'name': 'RU Santa Mônica', 'status': 'online', 'collectionPauses': {'manual': manual}}

        class FakeFirebase:
            def call(_self, path, data=None):
                if data is None:
                    current = root
                    keys = path.removeprefix(self.path).strip('/').split('/') if path != self.path else []
                    for key in keys:
                        current = current.get(key, {})
                    return deepcopy(current)
                self.assertEqual(path, '')
                for key, value in data.items():
                    self.assertTrue(key.startswith(self.path + '/'))
                    fields = key.removeprefix(self.path + '/').split('/')
                    current = root
                    for field in fields[:-1]:
                        current = current.setdefault(field, {})
                    current[fields[-1]] = deepcopy(value)

        firebase = FakeFirebase()
        today = date(2026, 12, 24)
        with patch.dict(notices.NOTICES, {self.path: self.phases}, clear=True):
            notices.apply(firebase, today)
            self.assertTrue(root['displayMessage'])
            self.assertEqual(root['collectionPauses']['manual'], manual)
            self.assertEqual(root['status'], 'online')
            root['collectionPauses'] = {'manual': manual}
            notices.apply(firebase, today)
        self.assertEqual(root['collectionPauses'], {'manual': manual})
        self.assertFalse(root['displayMessage'])
