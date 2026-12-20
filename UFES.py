"""Read public UFES menus for Goiabeiras and Maruípe, without publishing."""
from datetime import date, timedelta
import re
import unicodedata

from bs4 import BeautifulSoup

from public_menu_http import fetch_menu_page

SOURCE = 'https://restaurante.ufes.br/cardapio'
UNIVERSITY = 'UFES'
UNITS = {
    'goiabeiras': ('ufes-vitoria', 'Vitória, Espírito Santo',
                   'Av. Fernando Ferrari, 514, Campus Goiabeiras', 'RU Goiabeiras'),
    'maruipe': ('ufes-vitoria', 'Vitória, Espírito Santo',
                'Av. Marechal Campos, 1468, Campus de Maruípe, Vitória, ES', 'RU Maruípe'),
}
MENU_URLS = dict.fromkeys(UNITS, SOURCE)
_UNIT_LABELS = {
    'goiabeiras': ('goiabeiras',),
    'maruipe': ('maruipe',),
    'goiabeiras e maruipe': ('goiabeiras', 'maruipe'),
}
_MEALS = {'desjejum': 'breakfast', 'cafe da manha': 'breakfast',
          'almoco': 'lunch', 'jantar': 'dinner'}


def _fold(text):
    return ''.join(char for char in unicodedata.normalize('NFD', text.casefold())
                   if not unicodedata.combining(char))


def _text(element):
    return ' '.join(element.get_text().split()) if element else ''


def parse_menus(html, *, target_date):
    """Return unit -> ISO date -> meal -> category -> source dish names."""
    page = BeautifulSoup(html, 'html.parser').select_one('.view-cardapio')
    if page is None:
        raise ValueError('UFES: página de cardápio ausente')
    output = {}
    expected = target_date.isoformat()
    for title in page.select('.views-field-title'):
        text = _text(title)
        heading = re.match(r'^([^()]+)\(([^()]+)\)', text)
        if not heading:
            continue
        meal, label = (_fold(v.strip()) for v in heading.groups())
        if meal not in _MEALS or label not in _UNIT_LABELS:
            continue
        timestamp = title.select_one('.date-display-single[content]')
        if not timestamp or timestamp['content'].split('T', 1)[0] != expected:
            raise ValueError(f'UFES: data divergente para o cardápio de {expected}')
        body = title.find_next_sibling(class_='views-field-body')
        if not body:
            raise ValueError('UFES: cardápio sem o bloco de pratos esperado')
        categories, category = {}, None
        paragraphs = body.select('.field-content p')
        vegetarian_markers = {
            match[1] for paragraph in paragraphs
            if (match := re.fullmatch(r'(\*+)\s*Preparação vegetariana\.?', _text(paragraph), re.I))
        }
        for paragraph in paragraphs:
            line = _text(paragraph)
            if not line:
                continue
            if line.startswith('*'):
                category = None
                continue
            bold = paragraph.find(['strong', 'b'])
            if bold and _text(bold) == line:
                category = line.rstrip(':')
            elif category:
                marker = re.search(r'\*+$', line)
                display_category = category
                if marker and marker[0] in vegetarian_markers:
                    line = line[:marker.start()].rstrip()
                    if _fold(category.casefold()) == 'opcao':
                        display_category = 'Opção vegetariana'
                    else:
                        line += ' (opção vegetariana)'
                categories.setdefault(display_category, []).append(line)
        if not categories:
            continue
        for unit in _UNIT_LABELS[label]:
            meals = output.setdefault(unit, {}).setdefault(expected, {})
            key = _MEALS[meal]
            if key in meals and meals[key] != categories:
                raise ValueError(f'UFES: cardápios conflitantes para {unit}/{expected}/{key}')
            meals[key] = categories
    return output


def collect(start: date, end: date):
    """Collect available dates, preserving menus when another date is unavailable."""
    return collect_dates(start + timedelta(days=offset) for offset in range((end - start).days + 1))


def collect_dates(dates):
    output = {}
    for day in dates:
        html = fetch_menu_page(f'{SOURCE}/{day.isoformat()}', label=f'UFES {day}')
        if html is None:
            continue
        for unit, days in parse_menus(html, target_date=day).items():
            output.setdefault(unit, {}).update(days)
    return output
