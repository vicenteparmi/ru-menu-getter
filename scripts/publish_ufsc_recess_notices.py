"""Publish the official 2026–2027 UFSC recess notices to the app catalog."""
import datetime as dt
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from UFV import Firebase

NOTICES = {
    # https://ru.blumenau.ufsc.br/2026/12/08/ru-tera-alteracoes-no-atendimento-durante-o-recesso-escolar/
    'menus/ufsc-blu/rus/blumenau': (
        dt.date(2027, 3, 1),
        'De 14 a 18/12/2026, apenas almoço. Fechado de 21/12/2026 a 17/01/2027. '
        'De 18/01 a 26/02/2027, apenas almoço de segunda a sexta. '
        'Atendimento integral a partir de 01/03/2027.',
    ),
    # https://restaurante.joinville.ufsc.br/2026/11/12/funcionamento-restaurantes-recesso-20262027/
    'menus/ufsc-joi/rus/joinville': (
        dt.date(2027, 2, 15),
        'De 12 a 18/12/2026, apenas almoço. Fechado de 19/12/2026 a 10/01/2027. '
        'De 11/01 a 12/02/2027, apenas almoço de segunda a sexta. '
        'Atendimento integral a partir de 15/02/2027.',
    ),
}


def main():
    today = dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    firebase = Firebase(os.environ.get('BASE_URL'), os.environ.get('FIREBASE_KEY'))
    changes = {}
    for path, (reopening, content) in NOTICES.items():
        if today >= reopening:
            continue
        if not firebase.call(path):
            raise ValueError(f'Unidade ausente no catálogo: {path}')
        changes[f'{path}/displayMessage'] = True
        changes[f'{path}/messageTitle'] = 'Horário do RU durante o recesso'
        changes[f'{path}/messageContent'] = content
    if not changes:
        return
    firebase.call('', changes)
    for path, value in changes.items():
        if firebase.call(path) != value:
            raise RuntimeError(f'Divergência ao reler {path}')
        print(f'{path}: gravado e verificado')


if __name__ == '__main__':
    main()
