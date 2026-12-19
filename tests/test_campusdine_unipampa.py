import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import campusdine_unipampa as source


HEADER = "<tr>" + "".join(f"<th>{col}</th>" for col in (
    "Data", "Tipo", "Prato Principal", "Acompanhamento", "Guarnição",
    "Opção Vegetariana", "Salada", "Sobremesa", "Suco")) + "</tr>"


def menu_row(day, meal="Almoço", dish="Frango"):
    # The live page omits several closing tr tags.
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in (
        f"Segunda-feira<br>{day}", meal, dish, "Arroz e feijão", "",
        "Lentilha", "-", "Banana", "Água"
    ))


def section(unit, rows):
    return (f'<table><tr><td colspan="9"><b>RU - {unit} -  De </b>'
            f"14/12/2026 <b> a </b>19/12/2026</td></tr>{HEADER}{rows}</table>")


class UnipampaTests(unittest.TestCase):
    def setUp(self):
        self.start, self.end = date(2026, 12, 14), date(2026, 12, 20)

    def test_real_shape_multiple_units_and_meals_with_unclosed_tr(self):
        html = section("Bagé", menu_row("14/12/2026") +
                       menu_row("14/12/2026", "Janta", "Peixe") +
                       menu_row("15/12/2026"))
        html += section("Santana do Livramento", menu_row("14/12/2026"))
        result = source.parse_menu(html, self.start, self.end)
        bage = result["unipampa-bage"]
        self.assertEqual(bage["2026-12-14"]["dinner"]["Prato Principal"], ["Peixe"])
        self.assertEqual(bage["2026-12-15"]["lunch"]["Acompanhamento"], ["Arroz e feijão"])
        self.assertNotIn("Salada", bage["2026-12-14"]["lunch"])
        self.assertIn("unipampa-santana-do-livramento", result)

    def test_ignores_unknown_unit_outside_week_or_request_and_unrecognized_meal(self):
        html = section("Bagé", menu_row("13/12/2026") + menu_row("14/12/2026") +
                       menu_row("16/12/2026", "Lanche") + menu_row("20/12/2026"))
        html += section("Município não mapeado", menu_row("14/12/2026"))
        self.assertEqual(source.parse_menu(html, date(2026, 12, 15), self.end), {})
        self.assertNotIn("unipampa-municipio-nao-mapeado",
                         source.parse_menu(html, self.start, self.end))

    def test_explicit_holiday_and_conflicting_duplicate_are_not_published(self):
        html = section("Alegrete", menu_row("14/12/2026", dish="Feriado") +
                       menu_row("14/12/2026", dish="Frango") +
                       menu_row("15/12/2026", dish="Frango") +
                       menu_row("15/12/2026", dish="Peixe"))
        self.assertEqual(source.parse_menu(html, self.start, self.end), {})

    def test_empty_snapshot_does_not_invent_menu(self):
        self.assertEqual(source.parse_menu("<html>Sem menus</html>", self.start, self.end), {})

    def test_fetch_keeps_tls_verification_and_rejects_redirect(self):
        with patch.object(source.subprocess, 'run', return_value=SimpleNamespace(stdout=b'<html>x</html>\n302')) as run:
            with self.assertRaisesRegex(ValueError, 'resposta HTTP'):
                source.collect(self.start, self.end)
            flags = run.call_args.args[0]
            self.assertEqual(flags[-1], source.SOURCE_URL)
            self.assertEqual(flags[1], '--disable')
            self.assertNotIn('--insecure', flags)
            self.assertNotIn('--location', flags)
