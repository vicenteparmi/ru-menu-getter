import copy
import datetime as dt
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'RU-AI-GETTER'))
from collect_weekly_menus import main as collect_ufsc_menu
from collection_pauses import parse_pauses
from scrapers.pdf_menu import cca_table, parse_cca_tables, joinville_table, dates_in_text, NO_MEALS
from scrapers.base_scraper import RestaurantScraper
from scrapers.florianopolis_trindade_scraper import (
    BREAKFAST_UNPUBLISHED, FlorianopolisTrindadeScraper,
)

FIXTURES = Path(__file__).parent / 'fixtures'

class PdfMenuTests(unittest.TestCase):
    def fixture(self, name):
        return json.loads((FIXTURES / f'ufsc-{name}-2026-10-26.json').read_text())

    def test_cca_real_table_and_explicit_holiday(self):
        fixture = self.fixture('cca')
        result = cca_table(fixture['table'], fixture['text'])
        self.assertEqual(len(result), 5)
        self.assertEqual(result['2026-10-28']['menu'], [[NO_MEALS]]*3)
        meal = result['2026-10-29']['menu']
        self.assertEqual(meal[1][0], 'Frango assado')
        self.assertIn('Farofa de cebola', meal[1])
        self.assertEqual(meal[1], meal[2])
        self.assertEqual(meal[0], [NO_MEALS])

    def test_cca_current_seven_day_pdf_and_wrapped_dishes(self):
        fixture = json.loads((FIXTURES / 'ufsc-cca-2026-12-21.json').read_text())
        result = parse_cca_tables(fixture['tables'], fixture['text'])
        self.assertEqual(len(result), 7)
        self.assertEqual(result['2026-12-21']['menu'][1][0], 'Ensopado de calabresa')
        lunch = result['2026-12-22']['menu'][1]
        self.assertIn('Carne moída com vegetais', lunch)
        self.assertIn('Macarrão ao alho e óleo', lunch)
        self.assertEqual(result['2026-12-22']['menu'][2], lunch)
        self.assertIn('Mix de carnes', result['2026-12-23']['menu'][1])
        for day in range(24, 28):
            self.assertEqual(result[f'2026-12-{day}']['menu'], [[NO_MEALS]] * 3)

    def test_cca_rejects_unexplained_blank_day_and_ambiguous_tables(self):
        fixture = json.loads((FIXTURES / 'ufsc-cca-2026-12-21.json').read_text())
        table = fixture['tables'][1]
        with self.assertRaisesRegex(ValueError, 'Expected one CCA'):
            parse_cca_tables([table, table], fixture['text'])
        next(row for row in table if row[10] == 'FECHADO')[10] = ''
        with self.assertRaisesRegex(ValueError, 'Incomplete CCA'):
            parse_cca_tables(fixture['tables'], fixture['text'])

    def test_joinville_real_table_preserves_weekend_breakfast_closure(self):
        result = joinville_table(self.fixture('joinville')['table'])
        self.assertEqual(len(result), 7)
        for date in ['2026-10-31', '2026-11-01']:
            self.assertEqual(result[date]['menu'][0], [NO_MEALS])
            self.assertTrue(result[date]['menu'][1])
        self.assertIn('Pão tipo francês c/ geléia', result['2026-10-29']['menu'][0])
        self.assertIn('Exclusivo para alunos isentos de pagamento', result['2026-10-29']['menu'][0])

    def joinville_lunch_only_table(self):
        # Mirrors the merged-cell layout in the official PDF for 14–20 Dec 2026.
        return [
            [(dt.date(2026, 12, 14) + dt.timedelta(days=n)).strftime('%d/%m/%Y')
             for n in range(7)],
            ['CAFÉ DA MANHÃ'] + [None] * 6,
            ['SEM ATENDIMENTO'] + [None] * 6,
            ['SOMENTE ALMOÇO (11:00 ÀS 13:30)'] + [None] * 6,
            *[[dish] * 5 + ['SEM ATENDIMENTO' if i == 0 else '', None]
              for i, dish in enumerate(['Arroz', 'Feijão', 'Salada', 'Frango', 'Fruta'])],
        ]

    def test_joinville_lunch_only_with_merged_closures(self):
        result = joinville_table(self.joinville_lunch_only_table())
        for day in range(14, 19):
            breakfast, lunch, dinner = result[f'2026-12-{day}']['menu']
            self.assertEqual(breakfast, [NO_MEALS])
            self.assertIn('Arroz', lunch)
            self.assertEqual(dinner, [NO_MEALS])
        for day in (19, 20):
            self.assertEqual(result[f'2026-12-{day}']['menu'], [[NO_MEALS]] * 3)

    def test_joinville_lunch_only_does_not_assume_a_blank_weekend_is_closed(self):
        table = self.joinville_lunch_only_table()
        table[4][5] = ''
        with self.assertRaisesRegex(ValueError, 'Incomplete Joinville lunch/dinner'):
            joinville_table(table)

    def test_changed_layout_is_rejected(self):
        with self.assertRaises(ValueError):
            cca_table([['unknown']], 'Cardápio de 26 à 30/10/2026')
        with self.assertRaises(ValueError):
            joinville_table([['unknown']])

    def test_misordered_dates_are_rejected(self):
        table = copy.deepcopy(self.fixture('joinville')['table'])
        table[2][1] = '27/10/2025'
        with self.assertRaises(ValueError):
            joinville_table(table)

    def test_cca_validates_full_cross_year_range_with_both_years(self):
        table = self.fixture('cca')['table']
        result = cca_table(table, 'Cardápio de 28/12/2026 a 01/01/2027')
        self.assertEqual(list(result), ['2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01'])

    def test_cca_cross_year_pdf_with_two_digit_start_year(self):
        fixture = json.loads((FIXTURES / 'ufsc-cca-2026-12-28.json').read_text())
        result = parse_cca_tables(fixture['tables'], fixture['text'])
        self.assertEqual(list(result), [
            '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31',
            '2027-01-01', '2027-01-02', '2027-01-03',
        ])
        self.assertEqual(result['2026-12-28']['menu'][1][0], 'Fricassê de frango')
        self.assertIn('Macarrão ao alho poró', result['2026-12-28']['menu'][1])
        self.assertIn('Macarrão com espinafre', result['2026-12-30']['menu'][1])
        self.assertEqual(result['2026-12-29']['menu'][2], result['2026-12-29']['menu'][1])
        for day in ('2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03'):
            self.assertEqual(result[day]['menu'], [[NO_MEALS]] * 3)

    def test_cca_rejects_closed_marker_mixed_with_dishes(self):
        fixture = self.fixture('cca')
        table = copy.deepcopy(fixture['table'])
        next(row for row in table if row[7] == 'FERIADO')[0] = 'FERIADO'
        with self.assertRaisesRegex(ValueError, 'Fechamento e itens'):
            cca_table(table, fixture['text'])

    def test_joinville_rejects_closed_marker_mixed_with_dishes(self):
        table = copy.deepcopy(self.fixture('joinville')['table'])
        next(row for row in table if row[0] == 'Café passado')[0] = 'SEM ATENDIMENTO'
        with self.assertRaisesRegex(ValueError, 'Fechamento e itens'):
            joinville_table(table)
        table = copy.deepcopy(self.fixture('joinville')['table'])
        next(row for row in table if row[0] == 'Salada de pepino')[0] = 'SEM ATENDIMENTO'
        with self.assertRaisesRegex(ValueError, 'Fechamento e itens'):
            joinville_table(table)

    def test_explicit_year_and_cross_month_range(self):
        dates = dates_in_text('Cardápio de 28.09 a 02.10.2026')
        self.assertEqual(dates[0], dt.date(2026, 9, 28))
        self.assertEqual(dates[-1], dt.date(2026, 10, 2))
        self.assertEqual(dates_in_text('Cardápio de 26 a 30/10'), [])

    def test_two_digit_years_and_cross_year_week_range(self):
        expected = [dt.date(2026, 12, 28) + dt.timedelta(days=n) for n in range(7)]
        for header in (
            'Cardápio de 28/12/26 a 03/01/2027',
            'Cardápio de 28/12/2026 a 03/01/27',
            'Cardápio de 28/12/26 a 03/01/27',
            'Cardápio de 28.12.26 a 03.01.2027',
            'Cardápio de 28/12/2026 a 03/01/2027',
        ):
            with self.subTest(header=header):
                self.assertEqual(dates_in_text(header), expected)
        self.assertEqual(dates_in_text('28/12/26'), [dt.date(2026, 12, 28)])
        self.assertEqual(dates_in_text('03/01/2027'), [dt.date(2027, 1, 3)])
        self.assertEqual(
            dates_in_text('Cardápio de 21 a 27/12/26'),
            [dt.date(2026, 12, 21) + dt.timedelta(days=n) for n in range(7)],
        )

    def test_trindade_publishes_main_pdf_without_borrowing_previous_breakfast(self):
        monday = dt.date(2026, 11, 30)
        saturday = monday + dt.timedelta(days=5)
        scraper = FlorianopolisTrindadeScraper()
        html = (
            '<a href="previous.pdf">CARDÁPIO CAFÉ DA MANHÃ 23-27.11</a>'
            '<a href="current.pdf">CARDÁPIO RESTAURANTE UNIVERSITÁRIO 30.11-06.12</a>'
        )
        rows = {monday: ['Carne: Frango (almoço)/ Peixe (jantar)'], saturday: ['Arroz']}
        with patch.object(scraper, 'fetch_html', return_value=html), \
             patch.object(scraper, 'download_pdf') as download, \
             patch('scrapers.florianopolis_trindade_scraper.daily_rows', return_value=rows):
            result = scraper.get_menu_data(monday)
        download.assert_called_once_with('https://ru.ufsc.br/ru/current.pdf')
        self.assertEqual(result[monday.isoformat()]['menu'],
                         [[BREAKFAST_UNPUBLISHED], ['Carne: Frango'], ['Carne: Peixe']])
        self.assertEqual(result[saturday.isoformat()]['menu'][0], [NO_MEALS])

    def test_trindade_finds_breakfast_with_named_month_even_on_weekend(self):
        monday = dt.date(2026, 11, 16)
        saturday = monday + dt.timedelta(days=5)
        scraper = FlorianopolisTrindadeScraper()
        html = (
            '<a href="main.pdf">CARDÁPIO RESTAURANTE UNIVERSITÁRIO 16-22.11</a>'
            '<a href="breakfast.pdf">CARDÁPIO CAFÉ 16 A 20 NOVEMBRO</a>'
        )
        with patch.object(scraper, 'fetch_html', return_value=html), \
             patch.object(scraper, 'download_pdf'), \
             patch('scrapers.florianopolis_trindade_scraper.daily_rows',
                   side_effect=[{monday: ['PÃES', 'Pão']}, {monday: ['Arroz'], saturday: ['Arroz']}]):
            result = scraper.get_menu_data(saturday)
        self.assertEqual(result[monday.isoformat()]['menu'][0],
                         ['Pão', 'Exclusivo para estudantes isentos'])

    pauses = ((dt.date(2026, 12, 21), dt.date(2027, 2, 21)),)

    def test_trindade_closure_skips_collection_on_both_boundary_dates(self):
        for day in ('2026-12-21', '2027-02-21'):
            with self.subTest(day=day), \
                 patch.object(sys, 'argv', ['collect_weekly_menus.py', 'trindade', '--date', day]), \
                 patch('collect_weekly_menus.load_collection_pauses', return_value=self.pauses), \
                 patch.object(FlorianopolisTrindadeScraper, 'get_menu_data') as fetch, \
                 patch('sys.stdout', new_callable=io.StringIO) as output:
                collect_ufsc_menu()
                fetch.assert_not_called()
                self.assertIn('RU fechado', output.getvalue())

    def test_trindade_closure_does_not_skip_adjacent_dates(self):
        for day in ('2026-12-20', '2027-02-22'):
            with self.subTest(day=day), \
                 patch.object(sys, 'argv', ['collect_weekly_menus.py', 'trindade', '--date', day]), \
                 patch('collect_weekly_menus.load_collection_pauses', return_value=self.pauses), \
                 patch.object(FlorianopolisTrindadeScraper, 'get_menu_data', return_value={
                     day: {'menu': [[NO_MEALS], ['Arroz'], [NO_MEALS]]},
                 }) as fetch, patch('sys.stdout', new_callable=io.StringIO):
                collect_ufsc_menu()
                fetch.assert_called_once_with(dt.date.fromisoformat(day))

    def test_on_open_day_publish_drops_paused_days_of_same_week(self):
        monday, tuesday = '2026-12-21', '2026-12-22'
        menus = {day: {'menu': [[NO_MEALS], ['Arroz'], [NO_MEALS]]} for day in (monday, tuesday)}
        with patch.object(sys, 'argv', ['collect_weekly_menus.py', 'trindade', '--date', monday, '--upload']), \
             patch('collection_pauses.os.environ', {'BASE_URL': 'https://example.org', 'FIREBASE_KEY': 'fake'}), \
             patch('collection_pauses.Firebase') as firebase, \
             patch.object(FlorianopolisTrindadeScraper, 'get_menu_data', return_value=menus), \
             patch('collect_weekly_menus.publish') as publish:
            firebase.return_value.call.return_value = {'break': {'startDate': tuesday, 'endDate': tuesday}}
            collect_ufsc_menu()
            firebase.return_value.call.assert_called_once_with('menus/ufsc-flo/rus/trindade/collectionPauses')
            publish.assert_called_once_with('trindade', 'ufsc-flo', {monday: menus[monday]})

    def test_pause_config_failure_aborts_before_collecting_or_publishing(self):
        for invalid in (OSError('failure'), {'bad': {'startDate': '2026-02-30', 'endDate': '2026-02-31'}}):
            with self.subTest(invalid=invalid), \
                 patch.object(sys, 'argv', ['collect_weekly_menus.py', 'trindade', '--upload']), \
                 patch('collection_pauses.os.environ', {'BASE_URL': 'https://example.org', 'FIREBASE_KEY': 'fake'}), \
                 patch('collection_pauses.Firebase') as firebase, \
                 patch.object(FlorianopolisTrindadeScraper, 'get_menu_data') as fetch, \
                 patch('collect_weekly_menus.publish') as publish, \
                 patch('sys.stderr', new_callable=io.StringIO):
                if isinstance(invalid, OSError):
                    firebase.return_value.call.side_effect = invalid
                else:
                    firebase.return_value.call.return_value = invalid
                with self.assertRaises(SystemExit) as exc:
                    collect_ufsc_menu()
                self.assertEqual(exc.exception.code, 1)
                fetch.assert_not_called()
                publish.assert_not_called()

    def test_absent_config_and_multiple_intervals(self):
        self.assertEqual(parse_pauses(None), ())
        self.assertEqual(len(parse_pauses({
            'one': {'startDate': '2026-12-21', 'endDate': '2026-12-23'},
            'two': {'startDate': '2027-02-21', 'endDate': '2027-02-21'},
        })), 2)
        for value in ([], {'one': {'startDate': '2027-02-22', 'endDate': '2027-02-21'}}):
            with self.assertRaises(ValueError):
                parse_pauses(value)

    def test_exact_pdf_after_removed_or_invalid_link(self):
        date = dt.date(2026, 10, 26)
        scraper = RestaurantScraper()
        missing = requests.Response()
        missing.status_code = 404
        match = 'Cardápio de 26 a 30/10/2026'
        html = '<a href="gone.pdf">a</a><a href="notpdf.pdf">b</a><a href="current.pdf">c</a>'
        pdf = io.BytesIO(b'%PDF-')
        with patch.object(scraper, 'fetch_html', return_value=html), \
             patch.object(scraper, 'download_pdf', side_effect=[
                 requests.HTTPError(response=missing), ValueError('não é PDF'), pdf
             ]) as download, patch.object(scraper, 'extract_text_from_pdf', return_value=match):
            self.assertEqual(scraper.current_pdf('https://ru.example/', date), (pdf, match))
        self.assertEqual(download.call_count, 3)

    def test_transient_pdf_error_keeps_failure_visible(self):
        scraper = RestaurantScraper()
        with patch.object(scraper, 'fetch_html', return_value='<a href="menu.pdf">a</a>'), \
             patch.object(scraper, 'download_pdf', side_effect=requests.ConnectTimeout):
            with self.assertRaises(requests.ConnectTimeout):
                scraper.current_pdf('https://ru.example/', dt.date(2026, 10, 26))

    def test_trindade_still_requires_main_pdf(self):
        scraper = FlorianopolisTrindadeScraper()
        with patch.object(scraper, 'fetch_html', return_value=''):
            with self.assertRaisesRegex(ValueError, 'PDF de almoço e jantar ausente'):
                scraper.get_menu_data(dt.date(2026, 11, 30))

    def test_current_pdf_uses_content_dates_instead_of_first_link(self):
        scraper = RestaurantScraper()
        with patch.object(scraper, 'fetch_html', return_value='<a href="old.pdf">old</a><a href="new.pdf">new</a>'), \
             patch.object(scraper, 'download_pdf', side_effect=[io.BytesIO(b'old'), io.BytesIO(b'new')]), \
             patch.object(scraper, 'extract_text_from_pdf', side_effect=['26/10/2025', '26/10/2026']):
            pdf, _ = scraper.current_pdf('https://example.com', dt.date(2026, 10, 26))
            self.assertEqual(pdf.getvalue(), b'new')

    def test_old_document_is_not_a_fallback(self):
        scraper = RestaurantScraper()
        with patch.object(scraper, 'fetch_html', return_value='<a href="old.pdf">old</a>'), \
             patch.object(scraper, 'download_pdf', return_value=io.BytesIO(b'old')), \
             patch.object(scraper, 'extract_text_from_pdf', return_value='26/10/2025'):
            with self.assertRaises(ValueError):
                scraper.current_pdf('https://example.com', dt.date(2026, 10, 26))

if __name__ == '__main__':
    unittest.main()
