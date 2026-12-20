#!/usr/bin/env python3
"""Collect the public UPCoimbra canteen menus and publish to CampusDine."""
import argparse
import datetime as dt
import io
import json
import os
import re
import time
import unicodedata
from urllib.parse import unquote, urljoin, urlsplit
from zoneinfo import ZoneInfo

import pdfplumber
from bs4 import BeautifulSoup

from UFV import Firebase, NO_MEALS, WEEKDAYS, request
from menu_format import format_meal

SOURCE = 'https://www.ipc.pt/acao-social/alimentacao-cantinas-cafetarias/'
CITY = 'coimbra-pt'
LOCATION = 'Coimbra, Portugal'
UNIVERSITY = 'Universidade Politécnica de Coimbra'
RESTAURANTS = {'esac': 'Cantina da ESAC', 'isec': 'Cantina do ISEC', 'esec': 'Cantina da ESEC'}
MEALS = {'almoco': 1, 'jantar': 2}
CATEGORIES = {'sopa', 'peixe', 'carne', 'vegetariano', 'sobremesa', 'prato'}
CLOSED = {'feriado', 'encerrado', 'encerrada', 'sem servico'}
# Calendários 2026/2027 das três cantinas, na seção de horários do portal.
RECESS_END = dt.date(2027, 1, 3)
RECESS_NOTICE = {
    'messageTitle': 'Encerramento no período de Natal',
    'messageContent': 'A cantina estará encerrada de 21/12/2026 a 03/01/2027, '
                      'com reabertura em 04/01/2027, segundo o calendário oficial.',
}
MONTHS = {
    name: number for number, name in enumerate(
        'janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro'.split(), 1
    )
}
MONTH = '|'.join(MONTHS)
PERIOD = re.compile(
    rf'\b(\d{{1,2}})(?: (?:de )?({MONTH}))? (?:a|ate) (\d{{1,2}}) '
    rf'(?:de )?({MONTH})(?: (?:de )?(20\d{{2}}))?\b'
)


def clean(text):
    return ' '.join((text or '').split())


def normalize(text):
    return ''.join(
        char for char in unicodedata.normalize('NFD', text.lower())
        if not unicodedata.combining(char)
    )


def parse_period(text, reference=None):
    match = PERIOD.search(normalize(text))
    if not match:
        raise ValueError('Período da ementa não identificado')
    first_day, first_month, last_day, last_month, year = match.groups()
    last_month = MONTHS[last_month]
    first_month = MONTHS[first_month] if first_month else last_month
    last_day = int(last_day)
    if year:
        year = int(year)
    elif reference:
        # An early January menu can be published in December, and vice versa.
        year = min(
            (reference.year - 1, reference.year, reference.year + 1),
            key=lambda candidate: abs((dt.date(candidate, last_month, 1) - reference).days),
        )
    else:
        raise ValueError('Ano ausente no PDF')
    start = dt.date(year - (first_month > last_month), first_month, int(first_day))
    end = dt.date(year, last_month, last_day)
    if not 0 <= (end - start).days < 7:
        raise ValueError('Intervalo inválido para uma ementa semanal')
    return start, end


def units_in(text):
    return set(re.findall(r'\b(?:esac|isec|esec)\b', normalize(text)))


def discover_documents(page, start, end):
    soup = BeautifulSoup(page, 'html.parser')
    heading = soup.find('h2', string=lambda text: text and clean(text) == 'Ementas semanais')
    if not heading:
        raise ValueError('Seção oficial de ementas semanais não encontrada')
    section = heading.find_parent('section').find_next_sibling('section')
    if not section or 'module-article--accordion' not in section.get('class', []):
        raise ValueError('Lista oficial de PDFs não encontrada')
    for link in section.select('a[href]'):
        url = urljoin(SOURCE, link['href'])
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        match = re.fullmatch(r'/wp-content/uploads/(20\d{2})/(\d{2})/([^/]+)\.pdf', path, re.I)
        if parsed.scheme != 'https' or parsed.netloc != 'www.ipc.pt' or not match:
            continue
        year, month, name = match.groups()
        if not re.match(r'ementa[-_ ]+semanal(?:[-_ ]|$)', normalize(name)):
            continue
        title = link.select_one('.title-md')
        label = clean(title.get_text()) if title else ''
        description = normalize(re.sub(r'[-_.]+', ' ', f'{label} {name}'))
        if re.search(r'\bestgoh\b', description):
            continue
        meals = set(re.findall(r'\b(?:almoco|jantar)\b', description))
        if len(meals) != 1:
            continue
        period = parse_period(description, dt.date(int(year), int(month), 15))
        if period[0] <= end and period[1] >= start:
            yield url, meals.pop(), units_in(description), period


def parse_pdf(data, meal, expected_units, period):
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) != 1:
            raise ValueError('Esperava uma ementa de uma página')
        page = pdf.pages[0]
        text = page.extract_text() or ''
        header = re.split(r'\bEMENTA\s*[-–]', text, maxsplit=1, flags=re.I)[0]
        units = units_in(header)
        if not units or (expected_units and units != expected_units):
            raise ValueError('Cantinas no PDF divergem do portal')
        tables = [t for t in page.extract_tables() if t and 'EMENTA' in (t[0][0] or '')]
        if len(tables) != 1:
            raise ValueError('Tabela de refeições não identificada')
    title, columns, *rows = tables[0]
    heading = clean(title[0])
    if not re.match(rf'ementa\s*[-–]\s*{meal}\b', normalize(heading)):
        raise ValueError('Refeição no PDF diverge do portal')
    if parse_period(heading) != period:
        raise ValueError('Período no PDF diverge do portal')
    if len(columns) != 3 or columns[:2] != ['DIA', 'PRATO']:
        raise ValueError('Colunas inesperadas na tabela de refeições')
    return units, parse_rows(rows, *period)


def parse_rows(rows, start, end):
    days = {}
    date = None
    for raw_day, raw_category, raw_food in rows:
        label, category, food = map(clean, (raw_day, raw_category, raw_food))
        if not (label or category or food):
            continue
        if label:
            weekday = re.fullmatch(r'([2-6])ª\s*[- ]?\s*FEIRA', label, re.I)
            if not weekday:
                raise ValueError(f'Dia não reconhecido: {label}')
            date = start if date is None else date + dt.timedelta(days=1)
            if date > end or date.weekday() != int(weekday[1]) - 2:
                raise ValueError('Dia da semana incompatível com o período da ementa')
            days[date] = []
        if date is None:
            raise ValueError('Prato sem dia associado')
        category = category.rstrip('*').strip()
        if normalize(category) in CLOSED or normalize(food) in CLOSED:
            if days[date]:
                raise ValueError('Encerramento e pratos no mesmo turno')
            days[date] = [NO_MEALS]
        elif normalize(category) in CATEGORIES and food and days[date] != [NO_MEALS]:
            days[date].append(f'{category}: {food}')
        else:
            raise ValueError(f'Linha de ementa inesperada para {date}: {category}')
    if date != end or any(not items for items in days.values()):
        raise ValueError('Ementa incompleta para o período anunciado')
    return {date: format_meal(items) for date, items in days.items()}


def collect(start, end, pauses=None):
    from collection_pauses import is_paused

    pauses = pauses or {}

    def active(units, first, last):
        return any(not is_paused(first + dt.timedelta(days=offset), pauses.get(unit, ()))
                   for unit in units for offset in range((last - first).days + 1))

    if not active(RESTAURANTS, start, end):
        return {}
    menus = {}
    seen = set()
    for url, meal, units, period in discover_documents(request(SOURCE), start, end):
        if url in seen or not active(units or RESTAURANTS, max(start, period[0]), min(end, period[1])):
            continue
        seen.add(url)
        try:
            units, days = parse_pdf(request(url), meal, units, period)
        except (ValueError, RuntimeError) as error:
            raise ValueError(f'{url.rsplit("/", 1)[-1]}: {error}') from error
        for unit in units:
            for date, items in days.items():
                if start <= date <= end and not is_paused(date, pauses.get(unit, ())):
                    slots = menus.setdefault(unit, {}).setdefault(date.isoformat(), {})
                    previous = slots.setdefault(MEALS[meal], items)
                    if previous != items:
                        raise ValueError(f'Ementas conflitantes: {unit}, {date}, {meal}')
    return menus


def upload(firebase, menus, today):
    catalog_path = f'menus/{CITY}'
    catalog = firebase.call(catalog_path) or {}
    if catalog and catalog.get('university') != UNIVERSITY:
        raise ValueError('A chave de Coimbra já pertence a outra instituição')
    if not catalog and not menus:
        return 0
    changes = {}
    for key, value in {'name': LOCATION, 'university': UNIVERSITY}.items():
        if key not in catalog:
            changes[f'{catalog_path}/{key}'] = value

    timestamp = int(time.time())
    total = 0
    for unit, name in RESTAURANTS.items():
        restaurant_path = f'{catalog_path}/rus/{unit}'
        stored_restaurant = (catalog.get('rus') or {}).get(unit) or {}
        days = menus.get(unit, {})
        if not (days or stored_restaurant):
            continue
        metadata = {
            'name': name, 'address': f'{name}, {LOCATION}',
            'displayMessage': False, 'isNew': False, 'status': 'beta',
            'updateFrequency': 'weekly', 'updateModeIsAuto': True,
        }
        if dt.date(2026, 12, 12) <= today <= RECESS_END and not stored_restaurant:
            metadata.update(RECESS_NOTICE, displayMessage=True)
        for key, value in metadata.items():
            if key not in stored_restaurant:
                changes[f'{restaurant_path}/{key}'] = value
        if today > RECESS_END and stored_restaurant.get('displayMessage') is True and all(
            stored_restaurant.get(key) == value for key, value in RECESS_NOTICE.items()
        ):
            changes[f'{restaurant_path}/displayMessage'] = False
        for day, slots in days.items():
            path = f'archive/menus/{CITY}/rus/{unit}/menus/{day}'
            stored = firebase.call(path) or {}
            stored_meals = stored.get('menu', [[NO_MEALS], [NO_MEALS], [NO_MEALS]])
            if not isinstance(stored_meals, list) or len(stored_meals) != 3:
                raise ValueError(f'Formato inesperado no Firebase: {unit}, {day}')
            meals = [slots.get(index, items) for index, items in enumerate(stored_meals)]
            weekday = WEEKDAYS[dt.date.fromisoformat(day).weekday()]
            if meals != stored.get('menu') or weekday != stored.get('weekday') or not stored.get('timestamp'):
                changes[path] = dict(stored, weekday=weekday, menu=meals, timestamp=timestamp)
                total += 1

    if changes:
        firebase.call('', changes)
        for path, value in changes.items():
            if firebase.call(path) != value:
                raise RuntimeError(f'Falha na leitura de verificação: {path}')
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    today = dt.datetime.now(ZoneInfo('Europe/Lisbon')).date()
    parser.add_argument('--start', type=dt.date.fromisoformat, default=today)
    parser.add_argument('--days', type=int, default=10)
    parser.add_argument('--output', help='Salvar o resultado da coleta em JSON')
    parser.add_argument('--upload', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.days <= 31:
        parser.error('--days deve estar entre 1 e 31')
    from collection_pauses import load_collection_pauses

    pauses = {unit: load_collection_pauses(CITY, unit, required=args.upload) for unit in RESTAURANTS}
    menus = collect(args.start, args.start + dt.timedelta(days=args.days - 1), pauses)
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as output:
            json.dump(menus, output, ensure_ascii=False, indent=2)
    for unit, days in sorted(menus.items()):
        print(f'[UPCoimbra] {unit.upper()}: {len(days)} dias, {sum(map(len, days.values()))} turnos.')
    if not menus:
        print('[UPCoimbra] Nenhuma ementa publicada no intervalo consultado.')
    if args.upload:
        firebase = Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY'))
        total = upload(firebase, menus, today)
        print(f'[UPCoimbra] {total} cardápios diários gravados e verificados no Firebase.')


if __name__ == '__main__':
    main()
