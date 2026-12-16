"""Publish and expire the UFPR end-of-year 2026/2027 notices in CampusDine."""
import datetime as dt
import os
from pathlib import Path
import sys
import unicodedata
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from UFV import Firebase

GENERAL_TITLE = 'Horário do RU no recesso 2026/2027'
POLY = 'menus/cwb/rus/ru-politecnico'
POLY_OLD = ('Recesso do RU Politécnico',
            'Fechado de 21/12/2026 a 10/01/2027, conforme comunicado da UFPR.')
REBOUCAS = 'menus/cwb/rus/ru-reboucas'
SHARED_REBOUCAS = 'menus/utf/rus/ru-utfpr'
VOUCHER_TITLE = 'Vouchers da UFPR no RU Rebouças'
# UFPR serves its Rebouças users at the UTFPR Centro cafeteria:
# https://p4e.ufpr.br/ru/unidades/
JAN2, JAN4, JAN11, JAN27, FEB15 = (dt.date.fromisoformat(day) for day in
    ('2027-01-02', '2027-01-04', '2027-01-11', '2027-01-27', '2027-02-15'))

# Dates and exceptions transcribed from the UFPR holiday timetable.
BOX = 'Horário de fim de semana e feriado. A marmita do jantar é retirada no horário do almoço.'
BOX_FERIADOS = (' Em 24, 25 e 31/12 e 01/01, somente marmitas de almoço e jantar, '
                'mediante formulário de interesse na unidade.')
MAT = 'Horário de fim de semana e feriado desde 12/12, inclusive a partir de 02/01.'
PAL = ('A partir de 04/01, horário de fim de semana, com retirada da marmita do jantar '
       'das 17h às 18h.')
NOTICES = {
    'menus/cwb/rus/ru-central': (
        (JAN4, 'Atendimento normal até 18/12. De 19/12 a 03/01, horário de fim de semana. '
         'Em 24 e 25/12 e 01/01, retirada no horário do almoço das marmitas de almoço e jantar. '
         'É necessário preencher o formulário de interesse; para o Natal, em 21/12. '
         'Atendimento normal a partir de 04/01.'),),
    POLY: ((JAN11, 'Sem atendimento de 19/12/2026 a 10/01/2027. '
                   'Atendimento normal a partir de 11/01.'),),
    **{f'menus/cwb/rus/{key}': (
        (FEB15, 'Fechado para recesso e manutenção de 19/12/2026 a 14/02/2027. '
         'Atendimento normal a partir de 15/02.'),)
       for key in ('ru-botanico', 'ru-agrarias')},
    REBOUCAS: ((dt.date(2026, 12, 19), 'Almoço e jantar até 18/12; o jantar de 18/12 encerra mais cedo. '
                'Sem venda de vouchers de 19/12 a 14/02. As vendas retornam em 15/02.'),
               (FEB15, 'Sem venda de vouchers de 19/12/2026 a 14/02/2027. '
                'As vendas retornam em 15/02.')),
    'menus/mat/rus/ru-mat': (
        (JAN2, MAT + ' Em 24 e 25/12 e 01/01, retirada no horário do almoço das marmitas de almoço e jantar. '
         'Preencha o formulário de interesse na unidade.'), (None, MAT)),
    **{f'menus/pon/rus/{key}': (
        (JAN2, 'Desde 05/12: ' + BOX + BOX_FERIADOS), (None, BOX))
       for key in ('ru-cem', 'ru-mir')},
    'menus/pal/rus/ru-pal': (
        (JAN4, 'Horário normal até 18/12. Em 31/12 e 01/01, horário de fim de semana: café das 8h às 9h, '
         'almoço às 11h e retirada de marmita no horário do jantar. Para marmitas de Natal ou Ano Novo, '
         'preencha o formulário divulgado pela unidade. ' + PAL), (None, PAL)),
    'menus/tol/rus/ru-toledo': (
        (JAN27, 'Fechado para recesso e manutenção de 12/12/2026 a 26/01/2027. '
         'Atendimento normal a partir de 27/01.'),),
    'menus/jan/rus/ru-jandaia': (
        (JAN2, 'Desde 16/12: ' + BOX + BOX_FERIADOS), (None, BOX)),
}


def plan(path, entry, today):
    phases = NOTICES[path]
    title = VOUCHER_TITLE if path == REBOUCAS else GENERAL_TITLE
    actual = (entry.get('messageTitle'), entry.get('messageContent'))
    owns_notice = actual in {(title, note) for _, note in phases}
    owns_notice = owns_notice or (path == REBOUCAS and
                                  actual in {(GENERAL_TITLE, note) for _, note in phases})
    owns_notice = owns_notice or (path == POLY and actual == POLY_OLD)
    current = next((note for end, note in phases if end is None or today < end), None)
    if current is None:
        return {'displayMessage': False, 'messageTitle': None, 'messageContent': None} if owns_notice else {}
    if entry.get('displayMessage') and not owns_notice:
        raise ValueError('outro aviso ativo preservado')
    return {'displayMessage': True, 'messageTitle': title, 'messageContent': current}


def dedicated_reboucas(firebase):
    # Prefer a dedicated ficha when present. The shared fallback changes
    # only the UFPR voucher notice, never the cafeteria's general hours.
    restaurants = firebase.call('menus/cwb/rus') or {}
    matches = []
    for key, entry in restaurants.items():
        if not isinstance(entry, dict) or not entry.get('name'):
            continue
        name = unicodedata.normalize('NFKD', entry['name'].lower())
        name = ''.join(ch for ch in name if not unicodedata.combining(ch))
        if 'reboucas' in name or key == 'ru-reboucas':
            matches.append(f'menus/cwb/rus/{key}')
    return matches[0] if len(matches) == 1 else None


def apply(firebase, today):
    changes, expected, issues = {}, {}, []
    for key in NOTICES:
        path = (dedicated_reboucas(firebase) or SHARED_REBOUCAS) if key == REBOUCAS else key
        entry = firebase.call(path)
        if not entry or not entry.get('name'):
            issues.append(f'{path}: unidade ausente no catálogo')
            continue
        try:
            desired = plan(key, entry, today)
        except ValueError as error:
            issues.append(f'{path}: {error}')
            continue
        if not desired:
            continue
        changes.update({f'{path}/{field}': value for field, value in desired.items()
                        if entry.get(field) != value})
        expected[path] = desired
    if changes:
        firebase.call('', changes)
    for path, desired in expected.items():
        saved = firebase.call(path)
        if not saved or any(saved.get(key) != value for key, value in desired.items()):
            issues.append(f'{path}: divergência ao reler')
        else:
            state = 'publicado' if desired['displayMessage'] else 'retirado'
            print(f'{path}: aviso {state} e verificado')
    if issues:
        raise RuntimeError('; '.join(issues))


if __name__ == '__main__':
    today = dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    if dt.date(2026, 12, 16) <= today <= dt.date(2027, 2, 16):
        apply(Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY')), today)
