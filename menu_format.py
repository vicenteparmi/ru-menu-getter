"""Format the display strings within one meal using explicit source labels."""

import re
import unicodedata

MAIN = {'principal', 'prato', 'prato principal', 'prato principal padrao', 'carne', 'peixe'}
ALTERNATIVE = {'opcao', '2ª opcao', 'opcao ao prato principal (ovo)'}
DIETS = {
    **dict.fromkeys(('opcao vegana', 'vegano', 'vegana', 'prato vegano'), 'opção vegana'),
    **dict.fromkeys(('opcao vegetariana', 'vegetariano', 'vegetariana', 'prato vegetariano'),
                    'opção vegetariana'),
}
ACRONYMS = re.compile(r'\b(?:bbq|cpf|msg|pts|pvt|ru|uht)\b', re.I)


def sentence_case(text):
    text = text.lower()
    text = re.sub(r'[^\W\d_]', lambda match: match[0].upper(), text, count=1)
    return ACRONYMS.sub(lambda match: match[0].upper(), text)


def format_meal(items):
    """Put identified mains and alternatives first, preserving order within each group."""
    mains, alternatives, other, original_order = [], [], [], []
    for raw in items:
        item = ' '.join(raw.split())
        label, _, dish = item.partition(':')
        key = ''.join(char for char in unicodedata.normalize('NFD', label.strip().casefold())
                      if not unicodedata.combining(char))
        if dish.strip() and key in MAIN:
            value = sentence_case(dish.strip())
            mains.append(value)
        elif dish.strip() and key in DIETS:
            value = sentence_case(dish.strip())
            suffix = f' ({DIETS[key]})'
            if not value.endswith(suffix):
                value += suffix
            alternatives.append(value)
        else:
            value = item if key in {'observacao', 'observacoes'} else sentence_case(item)
            (alternatives if dish.strip() and key in ALTERNATIVE else other).append(value)
        original_order.append(value)
    # Without a labeled main, an option could otherwise jump ahead of an unlabeled main.
    return mains + alternatives + other if mains else original_order
