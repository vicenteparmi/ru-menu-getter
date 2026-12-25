import copy
import datetime as dt
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from UNB import CITY, closure_notice, collect, discover_weeks, parse_pdf, upload

RESTAURANT = 'ru-darcy-ribeiro'

FIXTURES = Path(__file__).parent / 'fixtures' / 'unb'


class UnBTests(unittest.TestCase):
    def test_discovery_reads_the_unit_page(self):
        html = """
            <h1>Cardápio Planaltina (FUP)</h1>
            <h2>Confira o cardápio da semana:</h2>
            <a href="/planaltina.pdf">ISM – 14/12/2026 À 20/12/2026</a>
            <h3>Últimas notícias</h3>
            <a href="/unrelated.pdf">ISM – 21/12/2026 À 27/12/2026</a>
        """
        self.assertEqual(discover_weeks(html, 'Planaltina'), {
            dt.date(2026, 12, 14): 'https://ru.unb.br/planaltina.pdf',
        })

    def test_discovery_requires_explicit_closure(self):
        heading = '<h1>Cardápio Ceilândia (FCTS)</h1><h2>Confira o cardápio da semana:</h2>'
        self.assertEqual(discover_weeks(heading + '<p>FECHADO</p>', 'Ceilândia'), {})
        with self.assertRaisesRegex(ValueError, 'Publicação ausente'):
            discover_weeks(heading, 'Ceilândia')

    def test_two_official_weeks_preserve_dates_and_meals(self):
        for restaurant, unit in ((RESTAURANT, 'Darcy Ribeiro'), ('ru-planaltina', 'Planaltina')):
            with self.subTest(unit=unit):
                self.check_official_weeks(restaurant, unit)

    def check_official_weeks(self, restaurant, unit):
        # One independently checked item from each of the 42 PDF meal columns.
        expected = [
            ('Abacaxi', 'Frango com creme de milho', 'Bife de panela'),
            ('Melão', 'Suíno com cebola caramelizada', 'Filé de frango ao molho bechamel'),
            ('Melancia', 'Frango assado', 'Peixe ao molho de moqueca'),
            ('Banana', 'Ragu de carne', 'Strogonoff de frango'),
            ('Maçã', 'Feijoada', 'Isca de carne acebolada'),
            ('Salada de frutas', 'Torta de carne com calabresa', 'Suíno africano'),
            ('Mamão', 'Isca de frango acebolada', 'Almôndegas de carne sugo'),
            ('Banana', 'Silveirinha de carne', 'Frango a pizzaiolo'),
            ('Melancia', 'Frango assado', 'Cubo de carne ao molho de vinho'),
            ('Maçã', 'Lasanha à bolonhesa', 'Suíno ao molho de mostarda'),
            ('Mamão', 'Cubos de frango ao molho sugo', 'Peru assado'),
            ('Salada de frutas', 'Peixe ao molho bechamel gratinado', 'Frango assado ao molho barbecue'),
            ('Abacaxi', 'Bife bovino ao molho sugo', 'Escondidinho de carne moída com polenta'),
            ('Melão', 'Suíno tropical', 'Empadão de frango'),
        ]
        start = dt.date(2026, 12, 14)
        menus = {}
        for monday in (start, start + dt.timedelta(weeks=1)):
            menus.update(parse_pdf((FIXTURES / restaurant / f'{monday}.pdf').read_bytes(), monday, unit))
        self.assertEqual(len(menus), 14)
        for offset, (fruit, lunch, dinner) in enumerate(expected):
            day = (start + dt.timedelta(days=offset)).isoformat()
            with self.subTest(day=day):
                self.assertEqual(set(menus[day]), {'menu', 'timestamp', 'weekday'})
                breakfast, lunch_items, dinner_items = menus[day]['menu']
                self.assertIn(f'Fruta: {fruit}', breakfast)
                self.assertTrue(any(item.casefold() == 'bebidas: café ou chá' for item in breakfast))
                self.assertIn(f'Prato principal padrão: {lunch}', lunch_items)
                self.assertIn(f'Prato principal padrão: {dinner}', dinner_items)
                extras = {'Prato principal padrão: Suíno à califórnia',
                          'Guarnição: Farofa rica', 'Bebida: Refrigerante'}
                self.assertEqual(extras.intersection(dinner_items),
                                 extras if day == '2026-12-24' else set())

    def test_rejects_pdf_for_wrong_week(self):
        content = (FIXTURES / RESTAURANT / '2026-12-14.pdf').read_bytes()
        with self.assertRaisesRegex(ValueError, 'Datas da tabela divergem'):
            parse_pdf(content, dt.date(2026, 12, 21), 'Darcy Ribeiro')
        with self.assertRaisesRegex(ValueError, 'não identifica o RU Planaltina'):
            parse_pdf(content, dt.date(2026, 12, 14), 'Planaltina')

    def test_planaltina_shared_breakfast_requires_verified_same_week_reference(self):
        monday = dt.date(2026, 12, 28)
        darcy = (FIXTURES / RESTAURANT / f'{monday}.pdf').read_bytes()
        planaltina = (FIXTURES / 'ru-planaltina' / f'{monday}.pdf').read_bytes()
        reference = parse_pdf(darcy, monday, 'Darcy Ribeiro')
        with self.assertRaisesRegex(ValueError, 'não identifica o RU Planaltina'):
            parse_pdf(planaltina, monday, 'Planaltina')
        parsed = parse_pdf(planaltina, monday, 'Planaltina', darcy_reference=reference)
        self.assertEqual(parsed, reference)
        self.assertEqual(len(parsed), 7)
        self.assertIn('Fruta: Abacaxi', parsed[str(monday)]['menu'][0])
        self.assertIn('Prato principal padrão: Frango assado com manjericão', parsed[str(monday)]['menu'][1])
        self.assertIn('Prato principal padrão: Lagarto ao molho escuro', parsed[str(monday)]['menu'][2])
        inconsistent = copy.deepcopy(reference)
        inconsistent[str(monday)]['menu'][0].append('Fruta: Incorreta')
        for invalid in ({}, inconsistent):
            with self.subTest(reference=bool(invalid)), self.assertRaisesRegex(ValueError, 'não corresponde ao café oficial'):
                parse_pdf(planaltina, monday, 'Planaltina', darcy_reference=invalid)
        # A full Darcy document must not be accepted as Planaltina, even if its
        # food contents happen to match: lunch and dinner need their own headers.
        with self.assertRaisesRegex(ValueError, 'não corresponde ao café oficial'):
            parse_pdf(darcy, monday, 'Planaltina', darcy_reference=reference)
        with self.assertRaisesRegex(ValueError, 'Datas da tabela divergem'):
            parse_pdf(planaltina, monday + dt.timedelta(weeks=1), 'Planaltina', darcy_reference=reference)

    def test_collect_validates_shared_breakfast_against_independent_pdf(self):
        monday = dt.date(2026, 12, 28)
        darcy = (FIXTURES / RESTAURANT / f'{monday}.pdf').read_bytes()
        planaltina = (FIXTURES / 'ru-planaltina' / f'{monday}.pdf').read_bytes()
        def html(unit, path):
            return (f'<h1>Cardápio {unit}</h1><h2>Confira o cardápio da semana:</h2>'
                    f'<a href="/{path}.pdf">28/12/2026 À 03/01/2027</a>')
        with patch('UNB.RESTAURANTS', {
            RESTAURANT: ('Darcy Ribeiro', '/cardapio/'),
            'ru-planaltina': ('Planaltina', '/cardapio-planaltina/'),
        }), patch('UNB.request', side_effect=[html('Darcy Ribeiro', 'darcy'), darcy,
                                             html('Planaltina', 'planaltina'), planaltina]):
            menus, closed = collect(monday, 1)
        self.assertEqual(closed, set())
        self.assertEqual(menus[RESTAURANT], menus['ru-planaltina'])
        self.assertEqual(len(menus['ru-planaltina']), 7)

    def test_upload_preserves_admin_fields_and_verifies_atomic_patch(self):
        catalog_path = f'menus/{CITY}'
        restaurant_path = f'{catalog_path}/rus/{RESTAURANT}'
        day = '2026-12-14'
        menu_path = f'archive/{restaurant_path}/menus/{day}'
        store = {catalog_path: {'university': 'UnB', 'rus': {RESTAURANT: {'status': 'online'}}},
                 menu_path: {'adminField': 'keep'}}
        firebase = Mock()

        def call(path, data=None):
            if data is not None:
                self.assertEqual(path, '')
                store.update(data)
            return store.get(path)

        firebase.call.side_effect = call
        self.assertEqual(upload(firebase, {
            RESTAURANT: {
                day: {'weekday': 'Segunda-Feira', 'menu': [['Café'], ['Almoço'], ['Jantar']], 'timestamp': 0},
            },
            'ru-ceilandia': {},
        }), 1)
        self.assertEqual(store[f'{catalog_path}/rus/ru-ceilandia/status'], 'beta')
        self.assertFalse(any('archive/' in path and 'ru-ceilandia' in path for path in store))
        self.assertEqual(store[menu_path]['adminField'], 'keep')
        self.assertNotIn(f'{restaurant_path}/status', store)
        self.assertGreater(store[menu_path]['timestamp'], 0)
        self.assertEqual(sum(call.args[0] == '' for call in firebase.call.call_args_list), 1)
        self.assertGreaterEqual(sum(call.args[0] == menu_path for call in firebase.call.call_args_list), 2)

    def test_scheduled_collection_uses_only_published_weeks(self):
        monday = dt.date(2026, 12, 14)
        pdf = (FIXTURES / RESTAURANT / '2026-12-14.pdf').read_bytes()
        with patch('UNB.RESTAURANTS', {
            RESTAURANT: ('Darcy Ribeiro', '/cardapio/'),
            'ru-gama': ('Gama', '/cardapio-gama/'),
        }), patch('UNB.request', side_effect=[
            '<h1>Cardápio Darcy Ribeiro</h1><h2>Confira o cardápio da semana:</h2>'
            '<a href="/darcy.pdf">14/12/2026 À 20/12/2026</a>',
            pdf,
            '<h1>Cardápio Gama</h1><h2>Confira o cardápio da semana:</h2><p>FECHADO</p>',
        ]):
            menus, closed = collect(monday, 2, allow_unpublished=True)
        self.assertEqual(closed, {'ru-gama'})
        self.assertEqual(len(menus[RESTAURANT]), 7)
        self.assertEqual(menus['ru-gama'], {})

    def test_closure_notices_are_verified_and_only_owned_notices_are_removed(self):
        catalog_path = f'menus/{CITY}'
        units = {
            'ru-gama': {**closure_notice('Gama'), 'displayMessage': True},
            'ru-planaltina': {'messageTitle': 'Aviso do campus', 'displayMessage': True},
            'ru-ceilandia': {'displayMessage': False},
        }
        store = {catalog_path: {'university': 'UnB', 'rus': units}}
        firebase = Mock()

        def call(path, data=None):
            if data is not None:
                store.update(data)
            return store.get(path)

        firebase.call.side_effect = call
        upload(firebase, dict.fromkeys(units, {}), closed={'ru-ceilandia'},
               serving_today={'ru-gama', 'ru-planaltina'})
        self.assertIs(store[f'{catalog_path}/rus/ru-ceilandia/displayMessage'], True)
        self.assertIs(store[f'{catalog_path}/rus/ru-gama/displayMessage'], False)
        self.assertNotIn(f'{catalog_path}/rus/ru-planaltina/displayMessage', store)
        notice_path = f'{catalog_path}/rus/ru-ceilandia/messageContent'
        self.assertEqual(store[notice_path], closure_notice('Ceilândia')['messageContent'])
        firebase.call.assert_any_call(notice_path)
