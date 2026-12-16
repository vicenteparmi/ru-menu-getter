"""Publish and expire the verified end-of-year notice for UFPR Politécnico."""
import datetime as dt
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from UFV import Firebase

PATH = 'menus/cwb/rus/ru-politecnico'
EXPIRES = dt.date(2027, 1, 11)
# https://p4e.ufpr.br/ru/cardapio-ru-centro-politecnico/
TITLE = 'Recesso do RU Politécnico'
CONTENT = 'Fechado de 21/12/2026 a 10/01/2027, conforme comunicado da UFPR.'


def plan(entry, today):
    owns_notice = (entry.get('messageTitle') == TITLE and
                   entry.get('messageContent') == CONTENT)
    if today >= EXPIRES:
        return {'displayMessage': False, 'messageTitle': None, 'messageContent': None} if owns_notice else {}
    if entry.get('displayMessage') and not owns_notice:
        raise RuntimeError('Já há outro aviso ativo no RU Politécnico; não foi substituído.')
    return {'displayMessage': True, 'messageTitle': TITLE, 'messageContent': CONTENT}


def apply(firebase, today):
    entry = firebase.call(PATH)
    if not entry or not entry.get('name'):
        raise RuntimeError(f'Unidade ausente no catálogo: {PATH}')
    desired = plan(entry, today)
    changes = {key: value for key, value in desired.items() if entry.get(key) != value}
    if changes:
        firebase.call(PATH, changes)
    saved = firebase.call(PATH)
    if not saved or any(saved.get(key) != value for key, value in desired.items()):
        raise RuntimeError(f'Divergência ao reler {PATH}')
    if desired:
        print(f'{PATH}: aviso {"publicado" if desired["displayMessage"] else "retirado"} e verificado')
    else:
        print(f'{PATH}: nenhum aviso deste recesso a retirar')


if __name__ == '__main__':
    apply(Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY')),
          dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date())
