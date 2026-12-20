"""Read dated UFU Drupal menu cards, without publishing."""
from datetime import date

from bs4 import BeautifulSoup

from public_menu_http import fetch_menu_page

SOURCE = 'https://proae.ufu.br/ru'
UNIVERSITY = 'UFU'
UNITS = {
    'santa-monica': ('ufu-uberlandia', 'Uberlândia, Minas Gerais',
                     'Av. João Naves de Ávila, 2121, bloco 5Y', 'RU Santa Mônica'),
    'umuarama': ('ufu-uberlandia', 'Uberlândia, Minas Gerais',
                 'Rua Prof. José Inácio de Souza, 3166, bloco 2X', 'RU Umuarama'),
    'pontal': ('ufu-ituiutaba', 'Ituiutaba, Minas Gerais',
               'Rua 20, 1600, bloco 1A', 'RU Pontal'),
    'monte-carmelo': ('ufu-monte-carmelo', 'Monte Carmelo, Minas Gerais',
                      'Rodovia LMG-746, km 1, bloco 1B', 'RU Monte Carmelo'),
}
MENU_URLS = dict.fromkeys(UNITS, SOURCE)
_UNIT_LABELS = {f'Restaurante Universitário - {meta[3][3:]}': unit
                for unit, meta in UNITS.items()}
_MEALS = {'café da manhã': 'breakfast', 'desjejum': 'breakfast',
          'almoço': 'lunch', 'jantar': 'dinner'}
_NO_FOOD = {'-', '–', '—', 'fechado', 'sem expediente',
            'não haverá atendimento', 'não há atendimento', 'não haverá refeição'}


def _text(element):
    return ' '.join(element.get_text().split()) if element else ''


def parse_menus(html, *, start, end):
    """Return only explicitly labeled units and dates in the inclusive window."""
    page = BeautifulSoup(html, 'html.parser')
    cards = page.select('.node-cardapio-diario')
    if not cards and not page.select_one('#quicktabs-cardapios, .view-cardapio-diario'):
        raise ValueError('UFU: página de cardápio ausente')
    output = {}
    for card in cards:
        unit_label = _text(card.select_one('.field-name-field-unidade-ru .field-item'))
        unit = _UNIT_LABELS.get(unit_label)
        if unit is None:
            continue
        timestamp = card.select_one('.field-name-field-data-cardapio-diario .date-display-single[content]')
        if not timestamp:
            raise ValueError(f'UFU: data ausente no cardápio de {unit}')
        day = date.fromisoformat(timestamp['content'].split('T', 1)[0])
        if not start <= day <= end:
            continue
        for header in card.find_all('h3'):
            meal = _MEALS.get(_text(header).casefold())
            if meal is None:
                continue
            categories = {}
            for field in header.parent.find_all(class_='field', recursive=False):
                category = _text(field.select_one('.field-label')).rstrip(':')
                dishes = [_text(item) for item in field.select('.field-items > .field-item')]
                dishes = [dish for dish in dishes if dish and dish.casefold().strip('.!') not in _NO_FOOD]
                if category and dishes:
                    categories.setdefault(category, []).extend(dishes)
            if not categories:
                continue
            meals = output.setdefault(unit, {}).setdefault(day.isoformat(), {})
            if meal in meals and meals[meal] != categories:
                raise ValueError(f'UFU: cardápios conflitantes para {unit}/{day}/{meal}')
            meals[meal] = categories
    return output


def collect(start: date, end: date):
    if start > end:
        return {}
    html = fetch_menu_page(SOURCE, label=UNIVERSITY)
    if html is None:
        return {}
    return parse_menus(html, start=start, end=end)
