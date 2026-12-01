import datetime as dt
import re
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from .base_scraper import RestaurantScraper
from .pdf_menu import clean, dates_in_text, payload


MONTHS = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
          'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
BREAKFAST_UNPUBLISHED = 'Cardápio do café da manhã não divulgado'


def listed_end(label):
    named = re.findall(r'\b(\d{1,2})\s+(?:de\s+)?(' + '|'.join(MONTHS) + r')\b', label)
    numeric = re.findall(r'(\d{1,2})[./](\d{2})(?!\d)', label)
    if named:
        day, month = named[-1]
        return int(day), MONTHS.index(month) + 1
    if numeric:
        return tuple(map(int, numeric[-1]))
    return None


def daily_rows(pdf):
    with pdfplumber.open(pdf) as document:
        rows = document.pages[0].extract_table() or []
    result = {}
    for row in rows:
        dates = dates_in_text(clean(row[0]))
        if not dates:
            continue
        items = [clean(line) for line in (row[1] or '').splitlines() if clean(line)]
        if len(dates) != 1 or not items or dates[0] in result:
            raise ValueError('Linha diária inesperada no PDF de Trindade')
        result[dates[0]] = items
    return result


def lunch_and_dinner(items):
    lunch, dinner = [], []
    for item in items:
        if re.search(r'\((almoço|jantar)\)', item, re.I):
            match = re.fullmatch(r'(.*?)(?:\s*\(almoço\)\s*/\s*)(.*?)\s*\(jantar\)', item, re.I)
            if not match:
                raise ValueError('Separação de almoço e jantar inesperada em Trindade')
            lunch.append(match[1])
            label, separator, _ = match[1].partition(':')
            dinner.append(f'{label}: {match[2]}' if separator else match[2])
        else:
            lunch.append(item)
            dinner.append(item)
    return lunch, dinner


class FlorianopolisTrindadeScraper(RestaurantScraper):
    BASE_URL = 'https://ru.ufsc.br/ru/'

    def current_tables(self, date):
        soup = BeautifulSoup(self.fetch_html(self.BASE_URL), 'html.parser')
        tables = {}
        monday = date - dt.timedelta(days=date.weekday())
        week = {monday + dt.timedelta(days=n) for n in range(7)}
        week_dates = {(day.day, day.month) for day in week}
        for anchor in reversed(soup.select('a[href]')):
            if not anchor['href'].lower().endswith('.pdf'):
                continue
            label = anchor.get_text(' ', strip=True).lower()
            period = 'café' if 'café' in label else 'principal'
            if 'cardápio' not in label or period in tables:
                continue
            end = listed_end(label)
            if end not in week_dates:
                continue
            pdf = self.download_pdf(urljoin(self.BASE_URL, anchor['href']))
            rows = daily_rows(pdf)
            if date in rows or (period == 'café' and week.intersection(rows)):
                tables[period] = rows
            if len(tables) == 2:
                break
        return tables

    def get_menu_data(self, date=None):
        date = date or dt.date.today()
        tables = self.current_tables(date)
        if 'principal' not in tables:
            raise ValueError(f'Trindade: PDF de almoço e jantar ausente para {date}')
        result = {}
        for day, items in tables['principal'].items():
            breakfast = tables.get('café', {}).get(day, [])
            if breakfast:
                breakfast = [item for item in breakfast if item not in ('PÃES', 'COMPLEMENTOS:')]
                breakfast.append('Exclusivo para estudantes isentos')
            elif day.weekday() < 5:
                breakfast = [BREAKFAST_UNPUBLISHED]
            result[day.isoformat()] = payload(day, [breakfast, *lunch_and_dinner(items)])
        return result

    def get_menu_text(self, date=None):
        return '\n'.join(f"{day}: {data['menu']}" for day, data in self.get_menu_data(date).items())
