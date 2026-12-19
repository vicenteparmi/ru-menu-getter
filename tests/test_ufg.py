import unittest
from datetime import date
from email.message import Message
from io import BytesIO
from unittest.mock import patch

import ufg_menus


def fixture(content, period="28/12 a 03/01/2027"):
    return f"""<main><p>Câmpus Goiânia</p><h2>Cardápio e ingredientes</h2>
       {content}<h2>Cardápio e ingredientes</h2>
       <div><p>Semana oficial</p><span>{period}</span><a>Baixar cardápio</a></div>
       <div>Cardápio da semana anterior 21/12 a 27/12/2026</div>
       </main>"""


MENU = """<h3>Almoço</h3><details><summary>Consultar cardápio em texto</summary>
<p>Segunda-feira</p><p><strong>Saladas:</strong> Alface com cenoura, tomate e limão</p>
<p>Quinta-feira</p><p>Fechado</p>
<p>Sábado</p><p>Prato proteico: Frango</p></details>"""


class UFGMenuTest(unittest.TestCase):
    def test_date_rollover_preserves_recipelike_commas_and_skips_closure(self):
        self.assertEqual(ufg_menus.parse_menu(fixture(MENU)), {
            "2026-12-28": {"lunch": {"Saladas": ["Alface com cenoura, tomate e limão"]}},
            "2027-01-02": {"lunch": {"Prato proteico": ["Frango"]}},
        })

    def test_no_publication_without_verifiable_dates(self):
        with self.assertRaises(ValueError):
            ufg_menus.parse_menu(fixture(MENU, "Semana atual"))

    def test_no_publication_of_contradictory_menu(self):
        with self.assertRaisesRegex(ValueError, "fechada e preenchida"):
            ufg_menus.parse_menu(fixture(MENU.replace("Fechado</p>", "Fechado</p><p>Prato proteico: Frango</p>")))

    def test_collect_uses_inclusive_dates_and_keeps_units_independent(self):
        raw = BytesIO(fixture(MENU).encode())
        raw.headers = Message()
        with patch.object(ufg_menus, "urlopen", return_value=raw):
            result = ufg_menus.collect(date(2027, 1, 2), date(2027, 1, 2))
        self.assertEqual(set(result), set(ufg_menus.UNITS))
        first, second = result.values()
        self.assertEqual(set(first), {"2027-01-02"})
        self.assertEqual(first, second)
        self.assertIsNot(first["2027-01-02"], second["2027-01-02"])


if __name__ == "__main__":
    unittest.main()
