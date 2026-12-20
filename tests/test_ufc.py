import datetime as dt
import unittest
from unittest.mock import MagicMock, patch

from UFC import CAMPUSES, NO_MEALS, main, parse_day, upload


def page(content, date='24/11'):
    return f'''
    <div class="c-cardapios">
      <table><thead><tr><th></th><th>Terça ({date})</th><th></th></tr></thead></table>
      {content}
    </div>
    '''


class UfcParserTest(unittest.TestCase):
    day = dt.date(2026, 11, 24)

    def test_prioritizes_mains_and_preserves_allergen_association(self):
        html = page('''
          <table class="refeicao almoco">
            <tr class="item"><td>Salada</td><td>ALFACE</td></tr>
            <tr class="item"><td>Principal</td>
              <td><span>Frango</span><br><span>Creme</span><span> (Contém Lactose)</span></td>
            </tr>
            <tr class="item"><td>Vegetariano</td><td>Soja</td></tr>
          </table>
        ''')
        self.assertEqual(parse_day(html, self.day)['menu'], [
            [NO_MEALS],
            ['Frango', 'Creme (contém lactose)', 'Soja (opção vegetariana)', 'Salada: alface'],
            [NO_MEALS],
        ])

    def test_html_indentation_does_not_separate_an_allergen_from_its_dish(self):
        html = page(
            "<table class='refeicao almoco'><tr class='item'><td>Principal</td>"
            "<td><span>Creme</span>\n    <span>(Contém lactose)</span>\n<br>\n"
            "<span>Frango</span></td></tr></table>"
        )
        self.assertEqual(parse_day(html, self.day)['menu'][1], [
            'Creme (contém lactose)', 'Frango',
        ])

    def test_unpublished_day_returns_no_payload(self):
        self.assertIsNone(parse_day(page('Não há cardápio cadastrado para este dia.'), self.day))

    def test_academic_break_marker_does_not_create_menu_or_discard_real_meals(self):
        notice = '<table><tr><td colspan="3">Férias acadêmicas</td></tr></table>'
        self.assertIsNone(parse_day(page(notice), self.day))
        meal = '<table class="refeicao almoco"><tr class="item"><td>Principal</td><td>Frango</td></tr></table>'
        self.assertEqual(parse_day(page(notice + meal), self.day)['menu'][1], ['Frango'])

    def test_official_empty_breakfast_placeholder_preserves_published_lunch(self):
        rows = ''.join(f'<tr class="item"><td>{category}</td><td>&nbsp;</td></tr>'
                       for category in ('Bebidas', 'Pães', 'Frutas', 'Especial'))
        breakfast = f'<table class="refeicao desjejum">{rows}</table>'
        lunch = '<table class="refeicao almoco"><tr class="item"><td>Principal</td><td>Frango</td></tr></table>'
        self.assertEqual(parse_day(page(breakfast + lunch), self.day)['menu'],
                         [[NO_MEALS], ['Frango'], [NO_MEALS]])
        with self.assertRaisesRegex(ValueError, 'Tabela de almoco vazia'):
            parse_day(page(breakfast + lunch.replace('Frango', '')), self.day)
        with self.assertRaisesRegex(ValueError, 'Nenhuma tabela'):
            parse_day(page(breakfast), self.day)

    def test_official_empty_dinner_placeholder_preserves_russas_lunch(self):
        categories = ('Principal', 'Vegetariano', 'Salada', 'Guarnição', 'Acompanhamento', 'Suco', 'Sobremesa')
        rows = ''.join(f'<tr class="item"><td>{category}</td><td> </td></tr>' for category in categories)
        dinner = f'<table class="refeicao jantar">{rows}</table>'
        lunch = '<table class="refeicao almoco"><tr class="item"><td>Principal</td><td>Frango</td></tr></table>'
        self.assertEqual(parse_day(page(lunch + dinner), self.day)['menu'],
                         [[NO_MEALS], ['Frango'], [NO_MEALS]])

    def test_unexpected_markup_and_wrong_date_raise(self):
        for html in (page(''), page('', date='25/11'), '<html></html>'):
            with self.subTest(html=html), self.assertRaises(ValueError):
                parse_day(html, self.day)


class UfcCampusTest(unittest.TestCase):
    def test_production_ids_and_source_routes_are_distinct(self):
        self.assertEqual({name: (campus.city_key, campus.source_slug.split('-')[0])
                          for name, campus in CAMPUSES.items()},
                         {'fortaleza': ('ufc-for', '1'), 'crateus': ('ufc-crateus', '6'),
                          'quixada': ('ufc-quixada', '5'), 'russas': ('ufc-russas', '3'),
                          'sobral': ('ufc-sobral', '9')})
        self.assertEqual(CAMPUSES['fortaleza'].restaurant, 'menus/ufc-for/rus/ru-ufc')

    def test_empty_menu_does_not_seed_new_city(self):
        firebase = MagicMock()
        firebase.call.return_value = None
        campus = CAMPUSES['russas']
        upload(firebase, {}, campus)
        firebase.call.assert_called_once_with(campus.city)

    def test_existing_metadata_preserved_and_only_target_paths_written(self):
        campus = CAMPUSES['quixada']
        firebase = MagicMock()
        data = {campus.city: {'name': 'Nome alterado', 'university': 'UFC',
                              'rus': {'ru-ufc': {'displayMessage': True, 'status': 'offline'}}}}
        patch_paths = {}
        def call(path, changes=None):
            if changes is not None:
                self.assertEqual(path, '')
                patch_paths.update(changes)
                data.update(changes)
            return data.get(path)
        firebase.call.side_effect = call
        upload(firebase, {'2026-12-18': {'menu': [['café'], ['almoço'], ['jantar']]}}, campus)
        self.assertTrue(all(path.startswith((campus.city + '/', 'archive/' + campus.restaurant + '/'))
                            for path in patch_paths))
        self.assertNotIn(f'{campus.city}/name', patch_paths)
        self.assertNotIn(f'{campus.restaurant}/status', patch_paths)
        self.assertNotIn(f'{campus.restaurant}/displayMessage', patch_paths)
        self.assertIn(f'archive/{campus.restaurant}/menus/2026-12-18', patch_paths)

    def test_reject_redirect_to_other_campus_before_parsing(self):
        argv = ['UFC.py', '--campus', 'sobral', '--start', '2026-12-18', '--end', '2026-12-18']
        with patch('sys.argv', argv), patch('UFC.requests.Session') as session, \
             patch('UFC.load_collection_pauses', return_value=()) as pauses, \
             patch('UFC.parse_day') as parse:
            request = session.return_value.__enter__.return_value.get
            request.return_value.url = f"{CAMPUSES['fortaleza'].source}/2026-12-18"
            with self.assertRaisesRegex(ValueError, 'Endereço inesperado'):
                main()
            pauses.assert_called_once_with('ufc-sobral', 'ru-ufc', required=False)
            request.assert_called_once_with(f"{CAMPUSES['sobral'].source}/2026-12-18", timeout=20)
            parse.assert_not_called()
