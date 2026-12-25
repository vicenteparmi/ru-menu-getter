#!/usr/bin/env python3
"""Collect official weekly menus for UnB's university dining halls."""
import argparse
import datetime as dt
import io
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import pdfplumber
from pdfminer.pdfexceptions import PDFException

from collection_pauses import is_paused, load_collection_pauses
from UFV import Firebase, WEEKDAYS, request

SOURCE = 'https://ru.unb.br/cardapio-refeitorio/'
CITY = 'unb-brasilia'
RESTAURANTS = {
    'ru-darcy-ribeiro': ('Darcy Ribeiro', '/cardapio/'),
    'ru-planaltina': ('Planaltina', '/cardapio-planaltina/'),
    'ru-ceilandia': ('Ceilândia', '/cardapio-ceilandia/'),
    'ru-gama': ('Gama', '/cardapio-gama/'),
    'ru-fazenda-agua-limpa': ('Fazenda Água Limpa', '/cardapio-fazenda-agua-limpa/'),
}
MEALS = ('cafédamanhã', 'almoço', 'jantar')
DATE = r'\d{2}/\d{2}/\d{4}'


def parse_date(value):
    return dt.datetime.strptime(value, '%d/%m/%Y').date()


def week_dates(monday):
    if monday.weekday() != 0:
        raise ValueError(f'A semana deve começar na segunda-feira: {monday}')
    return [monday + dt.timedelta(days=offset) for offset in range(7)]


def discover_weeks(html, unit):
    page = BeautifulSoup(html, 'html.parser')
    title = page.find('h1')
    headings = [heading for heading in page.find_all('h2')
                if heading.get_text(' ', strip=True).casefold() == 'confira o cardápio da semana:']
    expected_title = f'Cardápio {unit}'.casefold()
    if (not title or title.get_text(' ', strip=True).casefold().split(' (', 1)[0] != expected_title
            or len(headings) != 1):
        raise ValueError(f'Seção oficial de {unit} ausente ou duplicada')

    weeks = {}
    closed = False
    for element in headings[0].find_all_next(['h2', 'h3', 'a', 'p']):
        if element.name in ('h2', 'h3'):
            break
        if element.name == 'p':
            closed |= element.get_text(' ', strip=True).casefold() == 'fechado'
            continue
        url = urljoin(SOURCE, element.get('href', ''))
        address = urlsplit(url)
        if not address.path.lower().endswith('.pdf'):
            continue
        if address.scheme != 'https' or address.netloc != 'ru.unb.br':
            raise ValueError('PDF fora da origem oficial')
        dates = re.findall(DATE, element.get_text(' ', strip=True))
        if len(dates) != 2:
            raise ValueError('Link de cardápio sem período explícito')
        start, end = map(parse_date, dates)
        if week_dates(start)[-1] != end or weeks.get(start, url) != url:
            raise ValueError(f'Período semanal inconsistente: {start} a {end}')
        weeks[start] = url
    if closed == bool(weeks):
        raise ValueError(f'Publicação ausente ou contraditória em {unit}')
    return weeks


class UnitHeaderMismatch(ValueError):
    pass


def parse_meal(page, dates, unit):
    text = page.extract_text() or ''
    if not re.search(rf'^CARDÁPIO SEMANAL\s*[–—-]\s*{re.escape(unit)}[ \t]*$', text, re.I | re.M):
        raise UnitHeaderMismatch(f'O PDF não identifica o RU {unit}')
    table = page.find_table()
    if table is None:
        raise ValueError('Tabela de cardápio ausente')

    rows = [list(zip(row.cells, values)) for row, values in zip(table.rows, table.extract())]
    headers = [(index, [(box, parse_date(value.strip('()'))) for box, value in row
                        if value and re.fullmatch(rf'\({DATE}\)', value)])
               for index, row in enumerate(rows)]
    headers = [(index, columns) for index, columns in headers if columns]
    if len(headers) != 1 or [date for _, date in headers[0][1]] != dates:
        raise ValueError('Datas da tabela divergem do período no portal')

    header_index, columns = headers[0]
    left = columns[0][0][0]
    labels = [value for row in rows[:header_index] for box, value in row
              if value and box[2] <= left]
    # The official template prints the meal vertically, bottom to top.
    meal_labels = {candidate for value in labels
                   for candidate in (''.join(value.lower().split()),
                                     ''.join(reversed(value.lower().split())))
                   if candidate in MEALS}
    if len(meal_labels) != 1 or 'COMPOSIÇÃO' not in labels:
        raise ValueError('Refeição ou coluna de composição não identificada')

    cells = [(box, ' '.join(value.split())) for row in rows[header_index + 1:]
             for box, value in row if value and value.strip()]
    categories = [(box, value) for box, value in cells if box[2] == left]
    column_lefts = {column[0] for column, _ in columns}
    column_rights = {column[2] for column, _ in columns}
    items = {date: [] for date in dates}
    for box, value in cells:
        if box[0] < left:
            continue
        days = [date for column, date in columns if box[0] <= column[0] and column[2] <= box[2]]
        # A merged dish cell covers multiple dates. A merged category can cover multiple dishes.
        if not days or box[0] not in column_lefts or box[2] not in column_rights:
            raise ValueError(f'Célula de cardápio desalinhada: {value}')
        middle = (box[1] + box[3]) / 2
        matching = [label for bounds, label in categories if bounds[1] <= middle < bounds[3]]
        if len(matching) != 1:
            raise ValueError(f'Categoria não identificada: {value}')
        category = matching[0].removesuffix(' (Refresco de)').capitalize()
        for date in days:
            items[date].append(f'{category}: {value}')
    if any(not day for day in items.values()):
        raise ValueError('Tabela semanal contém dia sem refeições identificáveis')
    return MEALS.index(meal_labels.pop()), items


def parse_pdf(content, monday, unit, *, darcy_reference=None):
    dates = week_dates(monday)
    meals = {}
    with pdfplumber.open(io.BytesIO(content)) as document:
        for page in document.pages:
            try:
                slot, items = parse_meal(page, dates, unit)
            except UnitHeaderMismatch as error:
                # The official Planaltina PDF occasionally reuses Darcy Ribeiro's
                # breakfast page. Both units officially share the menu, but only
                # accept this header mix-up if every breakfast cell matches the
                # independently validated Darcy PDF for the exact same week.
                # Lunch and dinner must still explicitly identify Planaltina.
                if unit != 'Planaltina' or darcy_reference is None:
                    raise
                slot, items = parse_meal(page, dates, 'Darcy Ribeiro')
                if slot != 0 or any(
                    date.isoformat() not in darcy_reference
                    or items[date] != darcy_reference[date.isoformat()]['menu'][0]
                    for date in dates
                ):
                    raise ValueError('Página com cabeçalho Darcy Ribeiro não corresponde ao café oficial da mesma semana') from error
            if slot in meals:
                raise ValueError('Refeição duplicada no PDF')
            meals[slot] = items
    if len(meals) != len(MEALS):
        raise ValueError('PDF sem as três refeições esperadas')
    return {
        date.isoformat(): {'menu': [meals[slot][date] for slot in range(len(MEALS))],
                           'weekday': WEEKDAYS[date.weekday()], 'timestamp': 0}
        for date in dates
    }


def collect(start, count, *, allow_unpublished=False):
    menus = {}
    closed = set()
    for restaurant, (unit, source) in RESTAURANTS.items():
        links = discover_weeks(request(urljoin(SOURCE, source)), unit)
        days = {}
        if not links:
            closed.add(restaurant)
        for offset in range(count):
            monday = start + dt.timedelta(weeks=offset)
            if not links:  # The official source explicitly reports closure.
                break
            if monday not in links:
                if allow_unpublished:
                    print(f'[UnB] {unit}: semana de {monday} ainda sem PDF oficial.', file=sys.stderr)
                    continue
                raise ValueError(f'Sem PDF oficial de {unit} para a semana de {monday}')
            try:
                options = {'darcy_reference': menus.get('ru-darcy-ribeiro')} if unit == 'Planaltina' else {}
                days.update(parse_pdf(request(links[monday]), monday, unit, **options))
            except (PDFException, ValueError) as error:
                raise ValueError(f'PDF de {unit} da semana de {monday}: {error}') from error
        menus[restaurant] = days
    return menus, closed


def verify_fixtures(menus, directory):
    for restaurant, days in menus.items():
        unit = RESTAURANTS[restaurant][0]
        expected = {}
        for pdf in sorted((directory / restaurant).glob('*.pdf')):
            monday = dt.date.fromisoformat(pdf.stem)
            options = {}
            if unit == 'Planaltina':
                reference = directory / 'ru-darcy-ribeiro' / pdf.name
                if reference.is_file():
                    options['darcy_reference'] = parse_pdf(reference.read_bytes(), monday, 'Darcy Ribeiro')
            expected.update(parse_pdf(pdf.read_bytes(), monday, unit, **options))
        if days != expected:
            raise ValueError(f'O cardápio oficial de {unit} diverge do JSON validado para o piloto')


def closure_notice(unit):
    return {
        'messageTitle': 'Fechado',
        'messageContent': f'A UnB informa que o RU {unit} está fechado. '
                          'Consulte a página oficial da unidade para atualizações.',
    }


def upload(firebase, menus, *, closed=(), serving_today=()):
    catalog_path = f'menus/{CITY}'
    catalog = firebase.call(catalog_path) or {}
    if catalog.get('university', 'UnB') != 'UnB':
        raise ValueError('A chave de Brasília pertence a outra instituição')
    changes = {f'{catalog_path}/{key}': value
               for key, value in {'name': 'Brasília, Distrito Federal', 'university': 'UnB'}.items()
               if key not in catalog}
    timestamp = int(time.time())
    confirmed_notices = []
    for restaurant, days in menus.items():
        unit, source = RESTAURANTS[restaurant]
        restaurant_path = f'{catalog_path}/rus/{restaurant}'
        stored = (catalog.get('rus') or {}).get(restaurant) or {}
        metadata = {
            'name': f'RU {unit}', 'address': f'{unit}, Distrito Federal',
            'url': urljoin(SOURCE, source), 'displayMessage': False,
            'isNew': True, 'status': 'beta', 'updateFrequency': 'weekly',
            'updateModeIsAuto': True,
        }
        if stored.get('updateModeIsAuto') is False:
            changes[f'{restaurant_path}/updateModeIsAuto'] = True
        notice = closure_notice(unit)
        owns_notice = all(stored.get(key) == value for key, value in notice.items())
        notice_changes = {}
        if restaurant in closed and (owns_notice or not stored.get('displayMessage')):
            notice_changes = {**notice, 'displayMessage': True}
            confirmed_notices.append(restaurant)
        elif restaurant in serving_today and owns_notice and stored.get('displayMessage'):
            notice_changes = {'displayMessage': False}
        updates = {key: value for key, value in metadata.items() if key not in stored}
        updates.update(notice_changes)
        changes.update({f'{restaurant_path}/{key}': value for key, value in updates.items()
                        if stored.get(key) != value})
        for date, payload in days.items():
            path = f'archive/{restaurant_path}/menus/{date}'
            existing = firebase.call(path) or {}
            matches = existing.get('menu') == payload['menu'] and existing.get('weekday') == payload['weekday']
            if not matches or not existing.get('timestamp'):
                changes[path] = {**existing, **payload, 'timestamp': timestamp}

    if changes:
        firebase.call('', changes)
        for path, value in changes.items():
            if firebase.call(path) != value:
                raise RuntimeError(f'Falha na verificação do Firebase em {path}')
    for restaurant in confirmed_notices:
        print(f'[UnB] Aviso Fechado publicado e verificado: {restaurant}')
    return sum(len(days) for days in menus.values())


def main():
    today = dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', type=dt.date.fromisoformat,
                        default=today - dt.timedelta(days=today.weekday()))
    parser.add_argument('--weeks', type=int, choices=range(1, 5), default=1)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--allow-unpublished', action='store_true',
                        help='Coletar apenas as semanas que já têm PDF oficial')
    parser.add_argument('--verify-fixtures', type=Path)
    parser.add_argument('--upload', action='store_true', help='Publicar e reler os dados no Firebase')
    args = parser.parse_args()
    try:
        week_dates(args.start)
        menus, closed = collect(args.start, args.weeks, allow_unpublished=args.allow_unpublished)
        serving_today = {restaurant for restaurant, days in menus.items()
                         if today.isoformat() in days}
        if args.verify_fixtures:
            verify_fixtures(menus, args.verify_fixtures)
        if args.upload:
            for restaurant, days in menus.items():
                if days:
                    pauses = load_collection_pauses(CITY, restaurant, required=True)
                    menus[restaurant] = {day: menu for day, menu in days.items()
                                         if not is_paused(dt.date.fromisoformat(day), pauses)}
        result = json.dumps({CITY: menus}, ensure_ascii=False, indent=2)
        if args.output:
            args.output.write_text(result + '\n', encoding='utf-8')
        if args.upload:
            firebase = Firebase(os.getenv('BASE_URL'), os.getenv('FIREBASE_KEY'))
            total = upload(firebase, menus, closed=closed, serving_today=serving_today)
            if closed:
                print('[UnB] Fechamento oficial confirmado em ' + ', '.join(sorted(closed)))
            print(f'[UnB] {len(menus)} unidades e {total} cardápios diários confirmados no Firebase.')
        elif not args.output:
            print(result)
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f'[UnB] {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
