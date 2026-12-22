"""Migrate confirmed recesses and reconcile their Firebase notices during daily collection."""
from datetime import date, datetime, timedelta
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from UFV import Firebase
from collection_pauses import parse_pauses

FIRST_DAY = date(2026, 12, 20)
MIGRATION = 'reviewed-2026-2027'
RECESS = 'Recesso'
SPECIAL = 'Horário especial'
JAN4 = date(2027, 1, 4)
MAR1 = date(2027, 3, 1)

NOTICES = {
    # Portaria 44/2026/PRAE: https://prae.ufsc.br/portarias/
    'menus/ufsc-cur/rus/curitibanos': (
        (date(2027, 2, 1), RECESS, 'Fechado de 19/12 a 31/01.'),
        (MAR1, SPECIAL, 'Em fevereiro, atendimento de segunda a sexta, apenas almoço.'),
    ),
    'menus/ufsc-flo/rus/cca': (
        (date(2026, 12, 24), SPECIAL, 'Fechado de 24 a 27/12 e de 31/12 a 03/01.'),
        (date(2026, 12, 28), RECESS, 'Fechado de 24 a 27/12. Retorno em 28/12.'),
        (date(2026, 12, 31), SPECIAL, 'Fechado de 31/12 a 03/01.'),
        (JAN4, RECESS, 'Fechado de 31/12 a 03/01. Retorno em 04/01.'),
    ),
    # https://proap.ufabc.edu.br/nutricao-e-restaurantes-universitarios/cardapio-semanal
    'menus/abc/rus/abc': (
        (date(2027, 1, 5), RECESS, 'RUs fechados para manutenção e recesso de fim de ano. '
         'Santo André reabre em 05/01 e São Bernardo do Campo em 01/02.'),
        (date(2027, 2, 1), SPECIAL, 'São Bernardo do Campo permanece fechado até 31/01. '
         'Em Santo André, durante o recesso acadêmico, o jantar é servido das 17h30 às 19h.'),
    ),
    # https://proae.ufu.br/acontece/2026/12/funcionamento-dos-rus-no-final-de-2026-e-durante-o-recesso
    'menus/ufu-uberlandia/rus/santa-monica': (
        (date(2026, 12, 24), SPECIAL, 'Até 23/12, almoço das 12h às 13h30 e jantar das 17h30 às 19h. '
         'Fechado de 24/12 a 03/01.'),
        (JAN4, RECESS, 'Fechado de 24/12 a 03/01.'),
        (MAR1, SPECIAL, 'De 04/01 a 28/02, almoço das 12h às 13h30 e jantar das 17h30 às 19h, todos os dias.'),
    ),
    'menus/ufu-uberlandia/rus/umuarama': (
        (JAN4, RECESS, 'Fechado de 20/12 a 03/01.'),
        (MAR1, SPECIAL, 'De 04/01 a 28/02, somente almoço, das 12h às 13h30, de segunda a sexta.'),
    ),
    **{path: ((MAR1, RECESS, 'Sem atendimento de 20/12 a 28/02. Retorno em 01/03.'),)
       for path in ('menus/ufu-ituiutaba/rus/pontal', 'menus/ufu-monte-carmelo/rus/monte-carmelo')},
    # https://restaurante.ufes.br/sabadovitoria
    **{f'menus/ufes-vitoria/rus/{unit}': (
        (date(2026, 12, 27), RECESS, 'Sem atendimento no sábado, 26/12, conforme o calendário do RU.'),
    ) for unit in ('goiabeiras', 'maruipe')},
    # https://unipampa.edu.br/jaguarao/horarios-de-funcionamento-do-ru
    'menus/jaguarao/rus/unipampa-jaguarao': (
        (JAN4, RECESS, 'Fechado para recesso de 21 a 31/12. Retorno em 04/01, '
         'com almoço e jantar em horário reduzido.'),
    ),
    # https://ufcinforma.ufc.br/pt/noticias/como-fica-o-acesso-a-ru-onibus-bibliotecas-e-campi-durante-as-ferias-academicas
    'menus/ufc-for/rus/ru-ufc': (
        (JAN4, RECESS, 'Pici 1, Benfica, Porangabuçu e Labomar reabrem em 04/01, em regime de férias.'),
        (MAR1, SPECIAL, 'Acesso sujeito às regras de férias da UFC. O jantar é servido das 17h às 19h '
         'no Pici 1 e no Benfica.'),
    ),
    **{f'menus/ufc-{unit}/rus/ru-ufc': (
        (MAR1, RECESS, 'O comunicado de férias da UFC informa atendimento até 18/12. '
         'Consulte a unidade para confirmar o retorno.'),
    ) for unit in ('crateus', 'quixada', 'russas', 'sobral')},
}


# Inclusive intervals with confirmed full closure. Restricted service stays collectable.
CLOSURES = {
    'menus/ufsc-cur/rus/curitibanos': ('2026-12-19', '2027-01-31'),
    'menus/ufsc-flo/rus/cca': ('2026-12-24', '2026-12-27'),
    'menus/abc/rus/abc': ('2026-12-20', '2027-01-04'),
    'menus/ufu-uberlandia/rus/santa-monica': ('2026-12-24', '2027-01-03'),
    'menus/ufu-uberlandia/rus/umuarama': ('2026-12-20', '2027-01-03'),
    'menus/ufu-ituiutaba/rus/pontal': ('2026-12-20', '2027-02-28'),
    'menus/ufu-monte-carmelo/rus/monte-carmelo': ('2026-12-20', '2027-02-28'),
    'menus/ufes-vitoria/rus/goiabeiras': ('2026-12-26', '2026-12-26'),
    'menus/ufes-vitoria/rus/maruipe': ('2026-12-26', '2026-12-26'),
    'menus/jaguarao/rus/unipampa-jaguarao': ('2026-12-21', '2027-01-03'),
}


ADDITIONAL_CLOSURES = {
    'menus/ufsc-flo/rus/cca': (('2026-12-31', '2027-01-03'),),
}


def initial_entries(path, phases):
    entries = {}
    start = FIRST_DAY
    for end, title, content in phases:
        entries[f'{MIGRATION}-notice-{start.isoformat()}'] = {
            'startDate': start.isoformat(), 'endDate': (end - timedelta(days=1)).isoformat(),
            'pauseCollection': False, 'notice': {'title': title, 'content': content},
        }
        start = end
    if path in CLOSURES:
        start, end = CLOSURES[path]
        entries[f'{MIGRATION}-closure'] = {
            'startDate': start, 'endDate': end, 'reason': RECESS,
        }
    for start, end in ADDITIONAL_CLOSURES.get(path, ()):
        entries[f'{MIGRATION}-closure-{start}'] = {
            'startDate': start, 'endDate': end, 'reason': RECESS,
        }
    return entries


def plan(entries, entry, phases, today):
    parse_pauses(entries)
    active = []
    for period in entries.values():
        if not period['startDate'] <= today.isoformat() <= period['endDate'] or 'notice' not in period:
            continue
        notice = period['notice']
        if not isinstance(notice, dict) or any(
                not isinstance(notice.get(field), str) or not notice[field].strip()
                for field in ('title', 'content')):
            raise ValueError('collectionPauses: aviso inválido')
        active.append((period['startDate'], notice['title'], notice['content']))
    active.sort(reverse=True)
    actual = {'title': entry.get('messageTitle'), 'content': entry.get('messageContent')}
    previous = entry.get('collectionPauseNotice')
    owns_notice = previous == actual or (
        not entry.get('collectionPauseMigrations', {}).get(MIGRATION)
        and any(actual == {'title': title, 'content': content} for _, title, content in phases)
    )
    if not active:
        if owns_notice:
            return {'displayMessage': False, 'messageTitle': None, 'messageContent': None,
                    'collectionPauseNotice': None}
        return {'collectionPauseNotice': None} if previous else {}
    if entry.get('displayMessage') and not owns_notice:
        return {'collectionPauseNotice': None} if previous else {}
    _, title, content = active[0]
    return {'displayMessage': True, 'messageTitle': title, 'messageContent': content,
            'collectionPauseNotice': {'title': title, 'content': content}}


def apply(firebase, today):
    changes = {}
    for path, phases in NOTICES.items():
        entry = firebase.call(path)
        if not isinstance(entry, dict) or not entry.get('name'):
            print(f'{path}: unidade ausente no catálogo')
            continue
        stored = entry.get('collectionPauses')
        parse_pauses(stored)
        entries = dict(stored or {})
        if not entry.get('collectionPauseMigrations', {}).get(MIGRATION) and FIRST_DAY <= today < MAR1:
            for key, period in initial_entries(path, phases).items():
                if key not in entries:
                    entries[key] = period
                    changes[f'{path}/collectionPauses/{key}'] = period
            changes[f'{path}/collectionPauseMigrations/{MIGRATION}'] = True
        desired = plan(entries, entry, phases, today)
        changes.update({f'{path}/{field}': value for field, value in desired.items()
                        if entry.get(field) != value})
    if changes:
        firebase.call('', changes)
    for path, value in changes.items():
        if firebase.call(path) != value:
            raise RuntimeError(f'{path}: divergência ao reler a configuração do recesso')
    print(f'Configuração de recesso sincronizada: {len(changes)} campo(s) atualizados e verificados.')


if __name__ == '__main__':
    today = datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    apply(Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY')), today)
