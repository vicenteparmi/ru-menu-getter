import datetime as dt
import unittest

from scripts.publish_ufpr_recess_notice import (
    CLOSED_TITLE, GENERAL_TITLE, JAN2, JAN4, JAN11, NOTICES, POLY, POLY_OLD, REBOUCAS, SPECIAL_TITLE,
    SHARED_UTFPR, WITHDRAWN_TITLE, apply, plan,
)

NOW = dt.date(2026, 12, 16)
CENTRAL = 'menus/cwb/rus/ru-central'
CEM = 'menus/pon/rus/ru-cem'


class FakeFirebase:
    def __init__(self, reboucas=False):
        self.entries = {path: {'name': path, 'status': 'beta', 'displayMessage': False}
                        for path in NOTICES if path != REBOUCAS or reboucas}
        self.entries[POLY].update(displayMessage=True, messageTitle=POLY_OLD[0],
                                  messageContent=POLY_OLD[1])
        self.entries['menus/utf/rus/ru-utfpr'] = {'name': 'UTFPR Centro', 'status': 'online'}

    def call(self, path, data=None):
        if path == 'menus/cwb/rus':
            return {key.rsplit('/', 1)[-1]: value for key, value in self.entries.items()
                    if key.startswith(path + '/')}
        if data is not None:
            assert path == ''
            for name, value in data.items():
                key, field = name.rsplit('/', 1)
                self.entries[key][field] = value
        return dict(self.entries[path]) if path else {}


class UfprRecessTests(unittest.TestCase):
    def test_publish_phase_and_expire_without_touching_utfpr_or_status(self):
        db = FakeFirebase()
        apply(db, NOW)
        self.assertEqual(sum(bool(x.get('displayMessage')) for x in db.entries.values()), 10)
        self.assertIn('19/12/2026', db.entries[POLY]['messageContent'])
        self.assertEqual(db.entries[POLY]['messageTitle'], CLOSED_TITLE)
        self.assertEqual(db.entries[CENTRAL]['messageTitle'], SPECIAL_TITLE)
        self.assertEqual(db.entries[POLY]['status'], 'beta')
        self.assertIn('24, 25 e 31/12', db.entries[CEM]['messageContent'])
        apply(db, JAN2)
        self.assertNotIn('24, 25 e 31/12', db.entries[CEM]['messageContent'])
        apply(db, JAN4)
        self.assertFalse(db.entries[CENTRAL]['displayMessage'])
        self.assertTrue(db.entries[POLY]['displayMessage'])
        apply(db, JAN11)
        self.assertFalse(db.entries[POLY]['displayMessage'])
        self.assertEqual(db.entries['menus/utf/rus/ru-utfpr'], {'name': 'UTFPR Centro', 'status': 'online'})

    def test_reboucas_is_skipped_even_if_a_dedicated_record_exists(self):
        db = FakeFirebase(reboucas=True)
        apply(db, NOW)
        self.assertFalse(db.entries[REBOUCAS]['displayMessage'])

    def test_remove_only_withdrawn_voucher_banner_from_shared_unit(self):
        db = FakeFirebase()
        entry = db.entries[SHARED_UTFPR]
        entry.update(displayMessage=True, messageTitle=WITHDRAWN_TITLE,
                     messageContent=NOTICES[REBOUCAS][0][1])
        apply(db, NOW)
        self.assertFalse(entry['displayMessage'])
        self.assertIsNone(entry['messageTitle'])
        self.assertIsNone(entry['messageContent'])
        self.assertEqual(entry['status'], 'online')
        entry.update(displayMessage=True, messageTitle='Aviso da UTFPR', messageContent='Outro')
        apply(db, NOW)
        self.assertEqual(entry['messageContent'], 'Outro')
        self.assertTrue(entry['displayMessage'])

    def test_migrate_previous_title_without_changing_the_body(self):
        body = NOTICES[CENTRAL][0][1]
        entry = {'displayMessage': True, 'messageTitle': GENERAL_TITLE, 'messageContent': body}
        self.assertEqual(plan(CENTRAL, entry, NOW), {
            'displayMessage': True, 'messageTitle': SPECIAL_TITLE, 'messageContent': body,
        })

    def test_preserve_other_active_notice(self):
        db = FakeFirebase()
        other = {'displayMessage': True, 'messageTitle': GENERAL_TITLE, 'messageContent': 'Outro aviso'}
        db.entries[POLY].update(other)
        with self.assertRaisesRegex(RuntimeError, 'outro aviso ativo preservado'):
            apply(db, NOW)
        self.assertEqual(db.entries[POLY]['messageContent'], 'Outro aviso')
        self.assertTrue(db.entries[CENTRAL]['displayMessage'])
        self.assertEqual(plan(POLY, other, JAN11), {})
