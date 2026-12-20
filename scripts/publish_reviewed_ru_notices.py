"""Publish the confirmed 2026–2027 RU recess notices and remove them at expiry."""
from datetime import date, datetime
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from UFV import Firebase

RECESS = 'Recesso'
SPECIAL = 'Horário especial'
JAN4 = date(2027, 1, 4)
MAR1 = date(2027, 3, 1)

NOTICES = {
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


def plan(phases, entry, today):
    actual = (entry.get('messageTitle'), entry.get('messageContent'))
    owns_notice = actual in {(title, content) for _, title, content in phases}
    current = next(((title, content) for end, title, content in phases if today < end), None)
    if current is None:
        return {'displayMessage': False, 'messageTitle': None, 'messageContent': None} if owns_notice else {}
    if entry.get('displayMessage') and not owns_notice:
        return {}
    title, content = current
    return {'displayMessage': True, 'messageTitle': title, 'messageContent': content}


def apply(firebase, today):
    changes = {}
    expected = {}
    for path, phases in NOTICES.items():
        entry = firebase.call(path)
        if not isinstance(entry, dict) or not entry.get('name'):
            print(f'{path}: unidade ausente no catálogo')
            continue
        desired = plan(phases, entry, today)
        if not desired:
            continue
        expected[path] = desired
        changes.update({f'{path}/{field}': value for field, value in desired.items()
                        if entry.get(field) != value})
    if changes:
        firebase.call('', changes)
    for path, desired in expected.items():
        saved = firebase.call(path)
        if not isinstance(saved, dict) or any(saved.get(key) != value for key, value in desired.items()):
            raise RuntimeError(f'{path}: divergência ao reler o aviso')
        state = 'publicado' if desired['displayMessage'] else 'retirado'
        print(f'{path}: aviso {state} e verificado')


if __name__ == '__main__':
    today = datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    if date(2026, 12, 20) <= today <= date(2027, 3, 2):
        apply(Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY')), today)
