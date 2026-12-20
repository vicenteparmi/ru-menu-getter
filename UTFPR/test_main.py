#!/usr/bin/env python3

import datetime as dt
import json
import unittest
from unittest.mock import patch

from main import main, process_pdf_menu
from local_pdf_parser import UnsupportedLayout


class ProcessPdfMenuTests(unittest.TestCase):
    def setUp(self):
        local = patch("main.parse_pdf", side_effect=UnsupportedLayout("unknown layout"))
        local.start()
        self.addCleanup(local.stop)

    @patch("main.process_pdf_inline")
    def test_formats_validated_fallback_menu(self, process_pdf_inline):
        process_pdf_inline.return_value = json.dumps({
            "2026-08-10": {
                "menu": [
                    ["Sem refeições disponíveis"],
                    ["ARROZ", "OPÇÃO VEGANA: ENSOPADO DE PTS", "PRATO PRINCIPAL: FRANGO GRELHADO"],
                    ["SOPA"],
                ],
                "timestamp": 0,
                "weekday": "Segunda-Feira",
            }
        })

        result = process_pdf_menu("menu.pdf")

        self.assertEqual(list(result), ["2026-08-10"])
        self.assertEqual(result["2026-08-10"]["menu"], [
            ["Sem refeições disponíveis"],
            ["Frango grelhado", "Ensopado de PTS (opção vegana)", "Arroz"],
            ["Sopa"],
        ])

    @patch("main.process_pdf_inline")
    def test_rejects_entire_response_when_any_day_is_invalid(self, process_pdf_inline):
        process_pdf_inline.return_value = json.dumps({
            "2026-08-10": {
                "menu": [["Sem refeições disponíveis"], ["Arroz"], ["Sopa"]],
                "timestamp": 0,
                "weekday": "Segunda-Feira",
            },
            "2026-08-11": {
                "menu": [["Sem refeições disponíveis"], ["Arroz"]],
                "timestamp": 0,
                "weekday": "Terça-Feira",
            },
        })

        self.assertIsNone(process_pdf_menu("menu.pdf"))


class MenuPauseTests(unittest.TestCase):
    @patch('main.download_pdfs_from_folder')
    @patch('main.load_collection_pauses')
    def test_full_pause_skips_drive(self, load_pauses, download):
        load_pauses.return_value = ((dt.date(2000, 1, 1), dt.date(2099, 1, 1)),)
        self.assertEqual(main(), 0)
        load_pauses.assert_called_once_with('utf', 'ru-utfpr', required=True)
        download.assert_not_called()

    @patch('main.Path.exists', return_value=True)
    @patch('main.upload_utfpr_menu_to_firebase', return_value=True)
    @patch('main.process_pdf_menu')
    @patch('main.load_collection_pauses')
    def test_pdf_only_sends_unpaused_dates(self, load_pauses, process, upload, exists):
        closed = dt.date(2026, 12, 21)
        load_pauses.return_value = ((closed, closed),)
        process.return_value = {'2026-12-21': {'menu': 'closed'}, '2026-12-22': {'menu': 'open'}}
        self.assertEqual(main(), 0)
        upload.assert_called_once_with(menu_data={'2026-12-22': {'menu': 'open'}})


if __name__ == "__main__":
    unittest.main()
