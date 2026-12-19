#!/usr/bin/env python3
"""Collect UFC public HTML menus and publish them to CampusDine."""
import argparse
import datetime as dt
import json
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup, NavigableString

from UFV import Firebase, NO_MEALS, WEEKDAYS
from collection_pauses import is_paused, load_collection_pauses

@dataclass(frozen=True)
class Campus:
    city_key: str
    city_name: str
    source_slug: str
    restaurant_name: str
    address: str

    @property
    def source(self):
        return f'https://ufc2012.ufc.br/restaurante/cardapio/{self.source_slug}'

    @property
    def city(self):
        return f'menus/{self.city_key}'

    @property
    def restaurant(self):
        return f'{self.city}/rus/ru-ufc'

    def metadata(self):
        return {
            f'{self.city}/name': self.city_name,
            f'{self.city}/university': 'UFC',
            **{
                f'{self.restaurant}/{field}': value
                for field, value in {
                    'name': self.restaurant_name,
                    'address': self.address,
                    'url': self.source,
                    'displayMessage': False,
                    'isNew': True,
                    'status': 'beta',
                    'updateFrequency': 'daily',
                    'updateModeIsAuto': True,
                }.items()
            },
        }


CAMPUSES = {
    'fortaleza': Campus('ufc-for', 'Fortaleza, Ceará',
                        '1-restaurante-universitario-de-fortaleza',
                        'Restaurante Universitário', 'Refeitórios da UFC - Fortaleza, CE'),
    'crateus': Campus('ufc-crateus', 'Crateús, Ceará',
                      '6-restaurante-universitario-de-crateus',
                      'Restaurante Universitário', 'Av. Professor Machadinha Lima, s/n, Príncipe Imperial, Crateús, CE'),
    'quixada': Campus('ufc-quixada', 'Quixadá, Ceará',
                      '5-restaurante-universitario-de-quixada',
                      'Restaurante Universitário', 'Av. José de Freitas Queiroz, 5003, Cedro, Quixadá, CE'),
    'russas': Campus('ufc-russas', 'Russas, Ceará',
                     '3-restaurante-universitario-de-russas',
                     'Restaurante Universitário', 'Rua Felipe Santiago, 411, Cidade Universitária, Russas, CE'),
    'sobral': Campus('ufc-sobral', 'Sobral, Ceará',
                     '9-restaurante-universitario-de-sobral',
                     'Restaurante Universitário', 'Rua Coronel Estanislau Frota, 563, Centro, Sobral, CE'),
}


def parse_day(html, day):
    page = BeautifulSoup(html, 'html.parser').select_one('.c-cardapios')
    if page is None:
        raise ValueError(f'Página de cardápio ausente em {day}')

    date_header = page.select_one('table thead th:nth-child(2)')
    if date_header is None or f'({day:%d/%m})' not in date_header.get_text():
        raise ValueError(f'Data do cardápio não corresponde a {day}')

    if 'Não há cardápio cadastrado para este dia' in page.get_text(' ', strip=True):
        return None

    # Sobral publishes this explicit holiday row instead of the generic no-menu message.
    # Never discard real dishes on a page that also mentions the academic break.
    if not page.select_one('table.refeicao') and any(
        cell.get_text(' ', strip=True).casefold() == 'férias acadêmicas'
        for cell in page.select('td')
    ):
        return None
    menu = []
    for period in ('desjejum', 'almoco', 'jantar'):
        table = page.select_one(f'table.refeicao.{period}')
        items = []
        if table is not None:
            categories = set()
            for row in table.select('tr.item'):
                category, dishes = row.find_all('td', recursive=False)
                categories.add(category.get_text(strip=True).casefold())
                # HTML source whitespace is not a new dish; only visible <br> is.
                for node in dishes.find_all(string=True):
                    if type(node) is NavigableString:
                        node.replace_with(re.sub(r'\s+', ' ', str(node)))
                for line_break in dishes.find_all('br'):
                    line_break.replace_with('\n')
                for line in dishes.get_text().splitlines():
                    item = ' '.join(line.split())
                    if item:
                        items.append(f'{category.get_text(strip=True)}: {item}')
            # The portal can print complete category templates even for an unserved meal.
            blank_templates = {
                'desjejum': {'bebidas', 'pães', 'frutas', 'especial'},
                'jantar': {'principal', 'vegetariano', 'salada', 'guarnição', 'acompanhamento', 'suco', 'sobremesa'},
            }
            if not items and categories != blank_templates.get(period):
                raise ValueError(f'Tabela de {period} vazia em {day}')
        menu.append(items or [NO_MEALS])

    if all(meal == [NO_MEALS] for meal in menu):
        raise ValueError(f'Nenhuma tabela de refeição encontrada em {day}')
    return {'weekday': WEEKDAYS[day.weekday()], 'menu': menu}


def upload(firebase, menus, campus=CAMPUSES['fortaleza']):
    city = firebase.call(campus.city) or {}
    if city.get('university', 'UFC') != 'UFC':
        raise RuntimeError(f'A chave {campus.city_key} já pertence a outra universidade')
    restaurant = (city.get('rus') or {}).get('ru-ufc') or {}
    # Never seed a new interior RU without a validated menu, even in an existing city.
    if not restaurant and not menus and campus != CAMPUSES['fortaleza']:
        print(f'[UFC] {campus.city_name}: sem cardápio publicado; cadastro não criado.')
        return
    stored = {f'{campus.city}/{key}': value for key, value in city.items()}
    stored.update({f'{campus.restaurant}/{key}': value for key, value in restaurant.items()})

    changes = {path: value for path, value in campus.metadata().items() if path not in stored}
    timestamp = int(time.time())
    for day, payload in menus.items():
        changes[f'archive/{campus.restaurant}/menus/{day}'] = dict(payload, timestamp=timestamp)

    if changes:
        firebase.call('', changes)
        for path, expected in changes.items():
            if firebase.call(path) != expected:
                raise RuntimeError(f'Falha na verificação do Firebase em {path}')
    print(f'[UFC] Cadastro e {len(menus)} cardápio(s) publicados e verificados.')


def main():
    today = dt.datetime.now(ZoneInfo('America/Fortaleza')).date()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campus', choices=tuple(CAMPUSES), default='fortaleza')
    parser.add_argument('--start', type=dt.date.fromisoformat, default=today)
    parser.add_argument('--end', type=dt.date.fromisoformat)
    parser.add_argument('--upload', action='store_true')
    args = parser.parse_args()
    end = args.end or args.start + dt.timedelta(days=6)
    if end < args.start:
        parser.error('--end deve ser igual ou posterior a --start')

    campus = CAMPUSES[args.campus]
    pauses = load_collection_pauses(campus.city_key, 'ru-ufc', required=args.upload)
    days = [args.start + dt.timedelta(days=offset) for offset in range((end - args.start).days + 1)]
    days = [day for day in days if not is_paused(day, pauses)]
    if not days:
        print('[UFC] RU em pausa no intervalo consultado; nada coletado.')
        return
    menus = {}
    with requests.Session() as session:
        for day in days:
            url = f'{campus.source}/{day}'
            response = session.get(url, timeout=20)
            response.raise_for_status()
            expected, actual = urlsplit(url), urlsplit(response.url)
            if actual.hostname != expected.hostname or actual.path.rstrip('/') != expected.path:
                raise ValueError(f'Endereço inesperado para {campus.city_name} em {day}: {response.url}')
            payload = parse_day(response.content, day)
            if payload:
                menus[day.isoformat()] = payload

    if args.upload:
        upload(Firebase(os.getenv('BASE_URL'), os.getenv('FIREBASE_KEY')), menus, campus)
    else:
        print(json.dumps(menus, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
