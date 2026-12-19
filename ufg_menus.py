"""Read the official shared weekly menu for the two UFG units in Goiânia."""
from copy import deepcopy
from datetime import date, timedelta
from html.parser import HTMLParser
import re
import unicodedata
from urllib.request import Request, urlopen

UNIVERSITY = "UFG"
URL = "https://prae.ufg.br/p/46332-cardapio-semanal-dos-restaurantes-universitarios"
# UFG terms of reference mandate identical meal preparations at both units:
# https://files.cercomp.ufg.br/weby/up/93/o/TERMO_REFERENCIA_2023.pdf#page=4
UNITS = {
    "ufg-samambaia": ("goiania", "Goiânia, Goiás", "Avenida Esperança, 1533, Chácaras Califórnia, Goiânia - GO", "UFG • Samambaia"),
    "ufg-colemar": ("goiania", "Goiânia, Goiás", "Praça Universitária, 400, Setor Leste Universitário, Goiânia - GO", "UFG • Colemar Natal e Silva"),
}
MENU_URLS = dict.fromkeys(UNITS, URL)
_MEALS = {"cafe da manha": "breakfast", "almoco": "lunch", "jantar": "dinner"}
_WEEKDAYS = {day: i for i, day in enumerate(
    ("segunda-feira", "terca-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sabado", "domingo")
)}
_SEPARATORS = frozenset(("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "br", "div", "section", "td", "tr", "summary"))
_DATE = re.compile(r"(?<!\d)(\d{2})/(\d{2})\s+(?:a|até|–|-)\s+(\d{2})/(\d{2})/(\d{4})(?!\d)", re.I)
_OFF = {"fechado", "sem atendimento", "nao havera atendimento", "nao informado", "sem funcionamento", "feriado", "recesso"}


def _normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


class _Lines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in _SEPARATORS and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in _SEPARATORS and not self.hidden:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(" ".join(data.split()) + " ")

    def lines(self):
        return [clean for raw in "".join(self.parts).splitlines() if (clean := " ".join(raw.split()))]


def parse_menu(html):
    reader = _Lines()
    reader.feed(html)
    lines = reader.lines()
    normalized = [_normalize(line) for line in lines]
    try:
        scope = normalized.index("campus goiania")
        begin = normalized.index("cardapio e ingredientes", scope)
        finish = normalized.index("cardapio e ingredientes", begin + 1)
    except ValueError as exc:
        raise ValueError("UFG: não encontrei a seção datada de Goiânia") from exc
    current = None
    for line in lines[finish + 1:]:
        if line.startswith("Campus "):
            break
        if "anterior" in _normalize(line):
            continue
        match = _DATE.search(line)
        if match:
            d1, m1, d2, m2, year = map(int, match.groups())
            this_range = (date(year - (m1 > m2), m1, d1), date(year, m2, d2))
            if current and current != this_range:
                raise ValueError("UFG: intervalos conflitantes no cardápio atual")
            current = this_range
    if not current or current[0].weekday() != 0 or not 0 <= (current[1] - current[0]).days <= 6:
        raise ValueError("UFG: semana atual não tem intervalo verificável")

    result = {}
    meal = day = None
    known_meals = set()
    declared = set()
    closed = set()
    for row, label in zip(lines[begin + 1:finish], normalized[begin + 1:finish]):
        if label in _MEALS:
            meal, day = _MEALS[label], None
            if meal in known_meals:
                raise ValueError("UFG: refeição repetida na seção")
            known_meals.add(meal)
        elif label in _WEEKDAYS and meal:
            day = current[0] + timedelta(days=_WEEKDAYS[label])
            key = (day, meal)
            if key in declared or day > current[1]:
                raise ValueError("UFG: data repetida ou fora da semana indicada")
            declared.add(key)
        elif meal and day and ":" in row:
            raw_category, value = row.split(":", 1)
            category, value = raw_category.strip(), value.strip()
            if value and _normalize(value) not in _OFF:
                if (day, meal) in closed:
                    raise ValueError("UFG: refeição simultaneamente fechada e preenchida")
                dishes = result.setdefault(day.isoformat(), {}).setdefault(meal, {})
                if category in dishes:
                    raise ValueError("UFG: categoria repetida no mesmo dia/refeição")
                # Commas often belong to a single recipe, not to item separators.
                dishes[category] = [value]
        elif meal and day and label in _OFF:
            closed.add((day, meal))
            if result.get(day.isoformat(), {}).get(meal):
                raise ValueError("UFG: refeição simultaneamente fechada e preenchida")
        elif label not in ("consultar cardapio em texto",):
            # Unexpected structured content should not be relabeled as a known day.
            if day is not None:
                raise ValueError(f"UFG: conteúdo não reconhecido dentro de uma refeição: {row!r}")
    if not result or not known_meals:
        raise ValueError("UFG: cardápio da semana sem refeições interpretáveis")
    return result


def collect(start: date, end: date):
    if start > end:
        raise ValueError("Data inicial posterior à final")
    request = Request(URL, headers={"User-Agent": "CampusDine RU Menu Getter"})
    with urlopen(request, timeout=20) as response:
        body = response.read(3_000_001)
        if len(body) > 3_000_000:
            raise ValueError("UFG: página ultrapassou o tamanho esperado")
        parsed = parse_menu(body.decode(response.headers.get_content_charset() or "utf-8"))
    selected = {day: meals for day, meals in parsed.items() if start <= date.fromisoformat(day) <= end}
    return {unit: deepcopy(selected) for unit in UNITS} if selected else {}
