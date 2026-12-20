"""Validate and read per-restaurant collection pauses without writing to Firebase."""
import datetime as dt
import json
import os
import re
import sys

from UFV import Firebase


def parse_pauses(value):
    if value is None:
        return ()
    if not isinstance(value, dict):
        raise ValueError('collectionPauses deve ser um mapa')
    intervals = []
    for entry in value.values():
        if not isinstance(entry, dict):
            raise ValueError('Intervalo inválido em collectionPauses')
        raw_dates = [entry.get(field) for field in ('startDate', 'endDate')]
        if any(not isinstance(date, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', date)
               for date in raw_dates):
            raise ValueError('collectionPauses: datas devem usar YYYY-MM-DD')
        start, end = map(dt.date.fromisoformat, raw_dates)
        if start > end:
            raise ValueError('collectionPauses: início posterior ao fim')
        pause_collection = entry.get('pauseCollection', True)
        if not isinstance(pause_collection, bool):
            raise ValueError('collectionPauses: pauseCollection deve ser booleano')
        if pause_collection:
            intervals.append((start, end))
    return tuple(intervals)


def load_collection_pauses(city, restaurant, fixture=None, required=False):
    if fixture is not None:
        try:
            value = json.loads(fixture.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, ValueError):
            raise ValueError('Não foi possível ler o arquivo local de collectionPauses') from None
    else:
        base, key = os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY')
        if not base and not key and not required:
            print('Dry-run: pausas do Firebase não consultadas; use --pause-config para simular.', file=sys.stderr)
            return ()
        if not base or not key:
            raise ValueError('Configure BASE_URL e FIREBASE_KEY para consultar collectionPauses')
        # Do not include the exception URL (which may contain credentials) in diagnostics.
        try:
            value = Firebase(base, key).call(f'menus/{city}/rus/{restaurant}/collectionPauses')
        except (OSError, ValueError, RuntimeError):
            raise RuntimeError('Não foi possível consultar collectionPauses no Firebase') from None
    return parse_pauses(value)


def is_paused(date, intervals):
    return any(start <= date <= end for start, end in intervals)
