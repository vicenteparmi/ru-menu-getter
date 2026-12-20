import datetime as dt
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from UPCOIMBRA import (
    CITY, NO_MEALS, RECESS_NOTICE, UNIVERSITY, collect, discover_documents, parse_pdf,
    parse_rows, upload,
)

MONDAY = dt.date(2026, 12, 14)
FRIDAY = dt.date(2026, 12, 18)
PORTAL = """
<section><h2>Ementas semanais</h2></section>
<section class="module-article--accordion">
<a href="/wp-content/uploads/2026/12/Ementa-Semanal_Almoco_14-a-18-de-dezembro_ISEC.ESEC_.pdf">
  <span class="title-md">Ementa Semanal_Almoço_14 a 18 de dezembro_ISEC.ESEC</span>
</a>
<a href="/wp-content/uploads/2026/12/Ementa-Semanal_Jantar_14-a-18-de-dezembro_ESEC.pdf"></a>
<a href="/wp-content/uploads/2026/11/Ementa-Semanal_Jantar_9-a-13-de-novembro.pdf"></a>
<a href="/wp-content/uploads/2026/12/Ementa-Semanal_Almoco_14-a-18-de-dezembro_ESTGOH.pdf"></a>
</section>
"""


class ParserTests(unittest.TestCase):
    def test_discovery_ignores_out_of_range_and_out_of_scope_pdfs(self):
        results = list(discover_documents(PORTAL, MONDAY, FRIDAY))
        self.assertEqual([(meal, units, period) for _, meal, units, period in results], [
            ('almoco', {'isec', 'esec'}, (MONDAY, FRIDAY)),
            ('jantar', {'esec'}, (MONDAY, FRIDAY)),
        ])

    def test_shared_lunch_and_restaurant_specific_dinner(self):
        with patch('UPCOIMBRA.request', side_effect=[PORTAL, b'PDF', b'PDF']), patch(
            'UPCOIMBRA.parse_pdf', side_effect=[
                ({'isec', 'esec'}, {MONDAY: ['Sopa: Legumes']}),
                ({'esec'}, {MONDAY: ['Carne: Frango']}),
            ],
        ):
            menus = collect(MONDAY, FRIDAY)
        self.assertEqual(menus, {
            'isec': {'2026-12-14': {1: ['Sopa: Legumes']}},
            'esec': {'2026-12-14': {1: ['Sopa: Legumes'], 2: ['Carne: Frango']}},
        })

    @patch('UPCOIMBRA.pdfplumber.open')
    def test_pdf_date_must_match_portal(self, open_pdf):
        page = Mock()
        page.extract_text.return_value = 'Cantina na ESEC\nEMENTA - Jantar'
        page.extract_tables.return_value = [[
            ['EMENTA - Jantar\n7 a 11 de dezembro de 2026', None, None],
            ['DIA', 'PRATO', None],
        ]]
        open_pdf.return_value.__enter__.return_value = SimpleNamespace(pages=[page])
        with self.assertRaisesRegex(ValueError, 'Período no PDF diverge'):
            parse_pdf(b'PDF', 'jantar', {'esec'}, (MONDAY, FRIDAY))

    def test_multiline_dish_and_explicit_holiday(self):
        tuesday = MONDAY + dt.timedelta(days=1)
        self.assertEqual(parse_rows([
            ['2ª FEIRA', 'Sopa*', 'Creme de\nlegumes'],
            [None, 'Vegetariano', 'Arroz de lentilhas'],
            ['3ª FEIRA', 'Feriado', None],
        ], MONDAY, tuesday), {
            MONDAY: ['Sopa: creme de legumes', 'Arroz de lentilhas (opção vegetariana)'],
            tuesday: [NO_MEALS],
        })
        with self.assertRaisesRegex(ValueError, 'incompleta'):
            parse_rows([['2ª FEIRA', 'Sopa', 'Creme de legumes']], MONDAY, FRIDAY)


class FirebaseTests(unittest.TestCase):
    def test_partial_update_preserves_existing_dinner_and_admin_notice(self):
        catalog = f'menus/{CITY}'
        path = f'archive/{catalog}/rus/esec/menus/2026-12-14'
        restaurant = {
            'name': 'ESEC', 'address': 'Local', 'status': 'beta', 'updateFrequency': 'weekly',
            'isNew': False, 'updateModeIsAuto': True, 'displayMessage': True,
            'messageTitle': 'Aviso local',
        }
        stored = {
            catalog: {'name': 'Coimbra, Portugal', 'university': UNIVERSITY, 'rus': {'esec': restaurant}},
            path: {'menu': [[NO_MEALS], ['Anterior'], ['Jantar existente']], 'timestamp': 1},
        }
        firebase = MagicMock()

        def call(key, data=None):
            if data is not None:
                self.assertEqual(list(data), [path])
                stored.update(data)
            else:
                return stored.get(key)

        firebase.call.side_effect = call
        menus = {'esec': {'2026-12-14': {1: ['Novo almoço']}}}
        self.assertEqual(upload(firebase, menus, MONDAY), 1)
        self.assertEqual(stored[path]['menu'], [[NO_MEALS], ['Novo almoço'], ['Jantar existente']])
        self.assertEqual(upload(firebase, menus, MONDAY), 0)

    def test_recess_notice_expires_even_without_published_menus(self):
        catalog = f'menus/{CITY}'
        path = f'{catalog}/rus/esac/displayMessage'
        stored = {
            catalog: {
                'name': 'Coimbra, Portugal', 'university': UNIVERSITY,
                'rus': {'esac': {
                    'name': 'ESAC', 'address': 'Local', 'status': 'beta', 'updateFrequency': 'weekly',
                    'isNew': False, 'updateModeIsAuto': True, 'displayMessage': True, **RECESS_NOTICE,
                }},
            },
        }

        def call(key, data=None):
            if data is not None:
                stored.update(data)
            else:
                return stored.get(key)

        firebase = Mock()
        firebase.call.side_effect = call
        self.assertEqual(upload(firebase, {}, dt.date(2027, 1, 4)), 0)
        self.assertIs(stored[path], False)
