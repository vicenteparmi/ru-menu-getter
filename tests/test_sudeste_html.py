from datetime import date
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import UFES
import UFU


FIXTURES = Path(__file__).parent / 'fixtures'
UFES_DAY = date(2026, 12, 18)
UFU_DAY = date(2026, 12, 19)


class TestUfes(unittest.TestCase):
    def setUp(self):
        self.html = (FIXTURES / 'ufes_goiabeiras_maruipe.html').read_text(encoding='utf-8')

    def test_shared_date_and_explicit_meals(self):
        result = UFES.parse_menus(self.html, target_date=UFES_DAY)
        self.assertEqual(set(result), {'goiabeiras', 'maruipe'})
        meals = result['goiabeiras'][UFES_DAY.isoformat()]
        self.assertEqual(set(meals), {'breakfast', 'lunch', 'dinner'})
        self.assertEqual(meals['lunch']['Salada'], ['Alface com Laranja', 'Repolhonese'])
        self.assertEqual(meals['lunch']['Opção vegetariana'],
                         ['Torta de Proteína de Soja com Queijo (contém glúten / contém lactose)'])
        self.assertIn('contém glúten', meals['breakfast']['Pão'][0])
        self.assertEqual(result['goiabeiras'], result['maruipe'])

    def test_wrong_date_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'data divergente'):
            UFES.parse_menus(self.html, target_date=UFU_DAY)

    def test_explicit_campus_scope_not_extended(self):
        result = UFES.parse_menus(self.html.replace('Goiabeiras e Maruipe', 'Goiabeiras'),
                                  target_date=UFES_DAY)
        self.assertEqual(set(result), {'goiabeiras'})

    @patch('UFES.requests.get')
    def test_fetches_each_date_and_does_not_fabricate_gap(self, fetch):
        fetch.side_effect = [Mock(text=self.html), Mock(text='<div class="view-cardapio"></div>')]
        result = UFES.collect(UFES_DAY, UFU_DAY)
        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(fetch.call_args.args[0].endswith('/2026-12-19'))
        self.assertEqual(set(result['goiabeiras']), {'2026-12-18'})


class TestUfu(unittest.TestCase):
    def setUp(self):
        self.html = (FIXTURES / 'ufu_campus_cards.html').read_text(encoding='utf-8')

    def test_filters_date_and_leaves_missing_dinner_missing(self):
        result = UFU.parse_menus(self.html, start=UFU_DAY, end=UFU_DAY)
        self.assertEqual(set(result), {'santa-monica', 'umuarama', 'pontal', 'monte-carmelo'})
        day = UFU_DAY.isoformat()
        self.assertEqual(result['santa-monica'][day]['lunch']['Prato Principal'], ['Vaca Atolada'])
        self.assertEqual(set(result['santa-monica'][day]), {'lunch', 'dinner'})
        self.assertEqual(set(result['pontal'][day]), {'lunch'})
        self.assertEqual(set(result['santa-monica']), {day})

    def test_unknown_units_are_not_published(self):
        source = self.html.replace('Restaurante Universitário - Pontal',
                                   'Restaurante Universitário - Glória')
        self.assertNotIn('pontal', UFU.parse_menus(source, start=UFU_DAY, end=UFU_DAY))
        self.assertNotIn('gloria', UFU.parse_menus(source, start=UFU_DAY, end=UFU_DAY))

    @patch('UFU.requests.get')
    def test_collect_checks_http_then_parses(self, fetch):
        fetch.return_value = Mock(text=self.html)
        self.assertIn('santa-monica', UFU.collect(UFU_DAY, UFU_DAY))
        fetch.return_value.raise_for_status.assert_called_once()

    def test_unrelated_page_is_not_a_valid_gap(self):
        with self.assertRaisesRegex(ValueError, 'página de cardápio ausente'):
            UFU.parse_menus('<h1>Service unavailable</h1>', start=UFU_DAY, end=UFU_DAY)


if __name__ == '__main__':
    unittest.main()
