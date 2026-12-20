from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import html_ru


DAY = date(2026, 12, 18)
ISO = DAY.isoformat()
RAW = {'ref_1': {ISO: {'lunch': {'Principal': [' Arroz  integral ', 'Arroz integral']}}}}
SOURCE = SimpleNamespace(UNIVERSITY='UNI', UNITS={'ref_1': ('uni-cidade', 'Cidade, UF', 'Campus A', 'RU A')})


class HtmlCollectorTest(unittest.TestCase):
    def test_formats_flutter_payload_and_keeps_meal_positions(self):
        result = html_ru.format_menus(SOURCE, RAW, DAY, DAY, {})
        self.assertEqual(result['ref_1'][ISO], {'weekday': 'Sexta-Feira',
            'menu': [[html_ru.NO_MEALS], ['Principal: Arroz integral'], [html_ru.NO_MEALS]],
            'timestamp': 0})

    def test_rejects_out_of_range_dates_and_unknown_unit(self):
        with self.assertRaises(ValueError):
            html_ru.format_menus(SOURCE, RAW, date(2026, 12, 19), date(2026, 12, 20), {})
        with self.assertRaises(ValueError):
            html_ru.format_menus(SOURCE, {'wrong': RAW['ref_1']}, DAY, DAY, {})

    def test_no_menu_or_paused_date_does_not_produce_payload(self):
        self.assertEqual(html_ru.format_menus(SOURCE, {'ref_1': {ISO: {}}}, DAY, DAY, {}), {})
        self.assertEqual(html_ru.format_menus(SOURCE, RAW, DAY, DAY, {'ref_1': ((DAY, DAY),)}), {})

    def test_does_not_make_network_request_if_entire_range_is_paused(self):
        src = SimpleNamespace(UNIVERSITY='UNI', UNITS=SOURCE.UNITS, collect=Mock())
        catalogs = {'uni-cidade': {'rus': {'ref_1': {'collectionPauses': {'x': {
            'startDate': ISO, 'endDate': ISO}}}}}}
        self.assertEqual(html_ru.collect(src, DAY, DAY, catalogs), {})
        src.collect.assert_not_called()

    def test_daily_source_does_not_fetch_paused_date_inside_collection_window(self):
        src = SimpleNamespace(UNIVERSITY='UNI', UNITS=SOURCE.UNITS, collect_dates=Mock(return_value={}))
        catalogs = {'uni-cidade': {'rus': {'ref_1': {'collectionPauses': {'x': {
            'startDate': '2026-12-19', 'endDate': '2026-12-19'}}}}}}
        end = date(2026, 12, 20)
        self.assertEqual(html_ru.collect(src, DAY, end, catalogs), {})
        src.collect_dates.assert_called_once_with([DAY, end])

    def test_does_not_blindly_publish_to_wrong_university(self):
        db = Mock()
        db.call.return_value = {'university': 'Other'}
        with self.assertRaises(ValueError):
            html_ru.read_catalog(db, SOURCE)
        db.call.assert_called_once_with('menus/uni-cidade')

    def test_catalog_can_seed_without_menus_and_preserves_existing_metadata(self):
        src = SimpleNamespace(UNIVERSITY='UNI', UNITS=SOURCE.UNITS,
                              MENU_URLS={'ref_1': 'https://example.com/menu'})
        old = {'uni-cidade': {'rus': {'ref_1': {'address': '', 'status': 'maintenance',
                                            'displayMessage': True}}}}
        changes = html_ru.catalog_updates(src, src.UNITS, old)
        base = 'menus/uni-cidade/rus/ref_1'
        self.assertEqual(changes[f'{base}/address'], 'Campus A')
        self.assertEqual(changes[f'{base}/url'], 'https://example.com/menu')
        self.assertNotIn(f'{base}/status', changes)
        self.assertNotIn(f'{base}/displayMessage', changes)
        self.assertFalse(any(key.startswith('archive/') for key in changes))

    def test_writes_only_missing_catalog_and_current_paths_and_verifies(self):
        db = Mock()
        written = {}
        def call(path, values=None):
            if values is not None:
                self.assertEqual(path, '')
                written.update(values)
            return written.get(path)
        db.call.side_effect = call
        catalogs = {'uni-cidade': {'university': 'UNI', 'name': 'Existing', 'rus': {'ref_1': {
            'name': 'Name set by admin', 'status': 'maintenance', 'displayMessage': True}}}}
        result = html_ru.format_menus(SOURCE, RAW, DAY, DAY, {})
        html_ru.upload(db, SOURCE, result, catalogs, 42)
        self.assertNotIn('menus/uni-cidade/name', written)
        self.assertNotIn('menus/uni-cidade/rus/ref_1/name', written)
        self.assertNotIn('menus/uni-cidade/rus/ref_1/status', written)
        self.assertNotIn('menus/uni-cidade/rus/ref_1/displayMessage', written)
        self.assertEqual(written[f'archive/menus/uni-cidade/rus/ref_1/menus/{ISO}']['timestamp'], 42)
        self.assertEqual(db.call.call_count, 1 + len(written))


if __name__ == '__main__':
    unittest.main()
