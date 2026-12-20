"""Validate and collect public university menus; upload is explicit."""
import argparse
from datetime import date, datetime, timedelta
import importlib
import json
import os
from pathlib import Path
import re
import sys
import time
from zoneinfo import ZoneInfo

from collection_pauses import is_paused, parse_pauses
from UFV import Firebase, NO_MEALS, WEEKDAYS
from menu_format import format_meal

MEALS = ('breakfast', 'lunch', 'dinner')
BRT = ZoneInfo('America/Sao_Paulo')
SLUG = re.compile(r'[a-z0-9]+(?:[-_][a-z0-9]+)*\Z')
SOURCES = {
    'unipampa': 'campusdine_unipampa', 'ufpe': 'ufpe_menus',
    'ufes': 'UFES', 'ufu': 'UFU', 'ufg': 'ufg_menus',
}


def read_catalog(db, source):
    catalogs = {}
    for city, _label, _address, _name in source.UNITS.values():
        if not SLUG.fullmatch(city):
            raise ValueError(f'Local inválido: {city}')
        if city not in catalogs:
            current = db.call(f'menus/{city}')
            if current is None:
                current = {}
            if not isinstance(current, dict) or current.get('university', source.UNIVERSITY) != source.UNIVERSITY:
                raise ValueError(f'Catálogo incompatível em {city}')
            if not isinstance(current.get('rus', {}), dict):
                raise ValueError(f'Restaurantes inválidos em {city}')
            catalogs[city] = current
    return catalogs


def get_pauses(source, catalogs):
    pauses = {}
    for key, (city, _label, _address, _name) in source.UNITS.items():
        if not SLUG.fullmatch(key):
            raise ValueError(f'Identificador de RU inválido: {key}')
        unit = (catalogs[city].get('rus') or {}).get(key, {})
        if not isinstance(unit, dict):
            raise ValueError(f'Cadastro inválido em {city}/{key}')
        pauses[key] = parse_pauses(unit.get('collectionPauses'))
    return pauses


def format_menus(source, raw, start, end, pauses):
    if not isinstance(raw, dict):
        raise ValueError('Resultado do coletor não é um mapa')
    out = {}
    for unit, days in raw.items():
        if not isinstance(unit, str) or not SLUG.fullmatch(unit) or unit not in source.UNITS or not isinstance(days, dict):
            raise ValueError(f'RU desconhecido ou dados inválidos: {unit}')
        for day, served in days.items():
            current = date.fromisoformat(day)
            if current.isoformat() != day or not start <= current <= end:
                raise ValueError(f'Data fora do intervalo: {day}')
            if not isinstance(served, dict) or set(served) - set(MEALS):
                raise ValueError(f'Refeição desconhecida: {unit} {day}')
            if is_paused(current, pauses.get(unit, ())):
                continue
            meals = []
            for meal in MEALS:
                items = []
                categories = served.get(meal, {})
                if not isinstance(categories, dict):
                    raise ValueError(f'Categorias inválidas: {unit} {day} {meal}')
                for category, dishes in categories.items():
                    if not isinstance(category, str) or not isinstance(dishes, list):
                        raise ValueError(f'Categoria inválida: {unit} {day} {meal}')
                    label = ' '.join(category.split())
                    for dish in dishes:
                        if not isinstance(dish, str) or not dish.strip():
                            raise ValueError(f'Prato inválido: {unit} {day} {meal}')
                        clean = ' '.join(dish.split())
                        if clean.casefold() == NO_MEALS.casefold():
                            continue
                        item = f'{label}: {clean}' if label else clean
                        if item not in items:
                            items.append(item)
                meals.append(list(dict.fromkeys(format_meal(items))))
            if any(meals):
                out.setdefault(unit, {})[day] = {
                    'weekday': WEEKDAYS[current.weekday()],
                    'menu': [items or [NO_MEALS] for items in meals],
                    'timestamp': 0,
                }
    return out


def collect(source, start, end, catalogs=None):
    pauses = get_pauses(source, catalogs) if catalogs is not None else {}
    dates = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    available = [day for day in dates if any(not is_paused(day, pauses.get(u, ())) for u in source.UNITS)]
    if not available:
        return {}
    # Weekly HTML may include individually paused RUs; filter again after collection.
    first, last = available[0], available[-1]
    collect_dates = getattr(source, 'collect_dates', None)
    raw = collect_dates(available) if collect_dates is not None else source.collect(first, last)
    return format_menus(source, raw, first, last, pauses)


def catalog_updates(source, units, catalogs):
    changes = {}
    for unit in units:
        city, label, address, name = source.UNITS[unit]
        current = catalogs[city]
        for field, value in {'name': label, 'university': source.UNIVERSITY}.items():
            if field not in current:
                changes[f'menus/{city}/{field}'] = value
        old = current.get('rus', {}).get(unit, {})
        for field, value in {
                'name': name, 'address': address, 'status': 'beta', 'isNew': True,
                'displayMessage': False, 'updateModeIsAuto': True, 'updateFrequency': 'daily',
            'url': getattr(source, 'MENU_URLS', {}).get(unit, ''),
        }.items():
            missing = field not in old or (field in {'name', 'address', 'url'} and not old[field])
            if value != '' and missing:
                changes[f'menus/{city}/rus/{unit}/{field}'] = value
    return changes


def upload(db, source, menus, catalogs, timestamp):
    changes = catalog_updates(source, menus, catalogs)
    expected = {}
    for unit, days in menus.items():
        city = source.UNITS[unit][0]
        for day, payload in days.items():
            path = f'archive/menus/{city}/rus/{unit}/menus/{day}'
            expected[path] = {**payload, 'timestamp': timestamp}
            changes[path] = expected[path]
    if not changes:
        return
    db.call('', changes)
    for path, value in changes.items():
        if db.call(path) != value:
            raise RuntimeError(f'Leitura após gravação divergiu: {path}')
    print(f'{source.UNIVERSITY}: {len(expected)} cardápios por RU/dia conferidos no Firebase.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=sorted(SOURCES))
    parser.add_argument('--start', type=date.fromisoformat, default=datetime.now(BRT).date())
    parser.add_argument('--days', type=int, default=8)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--upload', action='store_true',
                        help='Gravar no Firebase; sem esta opção o comando só lê a fonte pública.')
    args = parser.parse_args()
    if not 1 <= args.days <= 14:
        parser.error('--days precisa estar entre 1 e 14')
    source = importlib.import_module(SOURCES[args.source])
    end = args.start + timedelta(days=args.days - 1)
    try:
        db = Firebase(os.getenv('BASE_URL'), os.getenv('FIREBASE_KEY')) if args.upload else None
        catalogs = read_catalog(db, source) if db is not None else None
        menus = collect(source, args.start, end, catalogs)
        summary = {unit: sorted(days) for unit, days in menus.items()}
        print(json.dumps(summary, ensure_ascii=False))
        missing = sorted(set(source.UNITS) - set(menus))
        if missing:
            print(f'Sem cardápio válido no período para: {", ".join(missing)}. Nenhum status foi alterado.')
        if args.output:
            args.output.write_text(json.dumps(menus, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if db is not None and menus:
            upload(db, source, menus, catalogs, int(time.time()))
    except (ValueError, RuntimeError, OSError) as exc:
        print(f'Coleta {args.source} interrompida ({type(exc).__name__}); consulte a fonte.', file=sys.stderr)
        if not args.upload:
            print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
