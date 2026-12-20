from datetime import date
import unittest
from unittest.mock import patch

import ufpe_menus as ufpe


def menu(slug="recife", period="28/12/2026 a 03/01/2027", day="sexta", rows=None):
    row = """
    <div role="row" class="weekly-menu-table-row">
      <div role="rowheader">Almoço</div>
      <div role="cell">
         <span class="weekly-menu-cell-label">Prato principal</span>
         <li class="weekly-menu-content-item"><span>Moqueca &amp; legumes</span>
            <div><span>Vegetariano</span></div></li>
      </div>
      <div role="cell"><span class="weekly-menu-cell-label">Bebida</span> —</div>
    </div>
    <div role="row" class="weekly-menu-table-row">
      <div role="rowheader">Jantar</div>
      <div role="cell" class="weekly-menu-service-notice">Não haverá atendimento</div>
    </div>"""
    return f"""<main><header><h1>Cardápio</h1><p>{period}</p></header>
       <div data-menu-unit="{slug}">
          <section role="tabpanel" id="weekly-menu-panel-{day}">{row if rows is None else rows}</section>
       </div></main>"""


class UfpeMenuTests(unittest.TestCase):
    def setUp(self):
        self.new_year = date(2027, 1, 1)

    def test_year_rollover_partial_closure_and_badges(self):
        result = ufpe.parse_menu(menu(), "recife", self.new_year, self.new_year)
        self.assertEqual(result, {"2027-01-01": {"lunch": {"Prato principal": ["Moqueca & legumes (opção vegetariana)"]}}})

    def test_never_relabels_a_prior_week(self):
        later = date(2027, 1, 8)
        self.assertEqual(ufpe.parse_menu(menu(), "recife", later, later), {})

    def test_rejects_wrong_unit_and_ambiguous_dates(self):
        for document in (menu(slug="caa"), menu(period="Ontem"), menu(period="28/12/2026 a 05/01/2027")):
            with self.subTest(document=document), self.assertRaises(ValueError):
                ufpe.parse_menu(document, "recife", self.new_year, self.new_year)

    def test_rejects_closed_meal_with_dishes(self):
        closed = menu().replace('<div role="cell">', '<div role="cell" class="weekly-menu-service-notice">', 1)
        with self.assertRaisesRegex(ValueError, "closed meal has dishes"):
            ufpe.parse_menu(closed, "recife", self.new_year, self.new_year)

    @patch("ufpe_menus.urlopen")
    def test_collect_entry_point_fetches_both_independent_units(self, urlopen):
        response = urlopen.return_value.__enter__.return_value
        response.headers.get_content_type.return_value = "text/html"
        response.headers.get_content_charset.return_value = "utf-8"
        response.read.side_effect = [menu().encode(), menu(slug="caa").encode()]
        result = ufpe.collect(self.new_year, self.new_year)
        self.assertEqual(set(result), set(ufpe.UNITS))
        self.assertEqual(result["ufpe_recife"], result["ufpe_caa"])
        self.assertEqual([call.args[0].full_url for call in urlopen.call_args_list],
                         ["https://ru.ufpe.br/recife/cardapio/", "https://ru.ufpe.br/caa/cardapio/"])
