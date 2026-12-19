"""Public GURI menu collector for Unipampa, with no Firebase side effects."""
from datetime import date, datetime
import re
import subprocess
import unicodedata

from bs4 import BeautifulSoup

UNIVERSITY = "Unipampa"
SOURCE_URL = "https://guri.unipampa.edu.br/run/publico/"
_CAMPUS = {
    "alegrete": ("Alegrete", "Av. Tiarajú, 810, Ibirapuitã"),
    "bage": ("Bagé", "Av. Maria Anunciação Gomes de Godoy, 1650, Malafaia"),
    "dom-pedrito": ("Dom Pedrito", "Rua 21 de Abril, 80, São Gregório"),
    "itaqui": ("Itaqui", "Rua Luiz Joaquim de Sá Brito, s/n, Promorar"),
    "jaguarao": ("Jaguarão", "Rua Conselheiro Diana, s/n"),
    "santana-do-livramento": ("Santana do Livramento", "Rua Barão do Triunfo, 1048, Centro"),
    "sao-borja": ("São Borja", "Rua Vereador Alberto Benevenuto, 3200, Passo"),
    "uruguaiana": ("Uruguaiana", "BR-472, km 585"),
}
UNITS = {
    f"unipampa-{slug}": (slug, f"{city}, Rio Grande do Sul", address, f"Unipampa – {city}")
    for slug, (city, address) in _CAMPUS.items()
}
MENU_URLS = dict.fromkeys(UNITS, SOURCE_URL)

_COLUMNS = ("data", "tipo", "prato principal", "acompanhamento", "guarnicao",
            "opcao vegetariana", "salada", "sobremesa", "suco")
_CATEGORIES = ("Prato Principal", "Acompanhamento", "Guarnição",
               "Opção Vegetariana", "Salada", "Sobremesa", "Bebida")
_MEALS = {"cafe": "breakfast", "cafe da manha": "breakfast",
          "almoco": "lunch", "janta": "dinner", "jantar": "dinner"}
_MISSING = {"", "-", "--", "—", "n/a", "nao se aplica", "sem opcao", "nenhum"}
_CLOSED = re.compile(r"\b(feriado|recesso|fechado|sem expediente|sem atendimento|sem funcionamento|nao havera atendimento|nao havera refeicao)\b", re.I)
_TITLE = re.compile(r"^RU\s*-\s*(.+?)\s*-\s*De\s+(\d{2}/\d{2}/\d{4})\s+a\s+(\d{2}/\d{2}/\d{4})$", re.I)
_DAY = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")


def _normalized(value: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", value.lower())
                   if not unicodedata.combining(ch)).strip()


def _date(value: str) -> date:
    return datetime.strptime(value, "%d/%m/%Y").date()


def parse_menu(html: bytes | str, start: date, end: date) -> dict:
    """Publish only explicit valid dates in recognized units, weeks and meals."""
    if start > end:
        raise ValueError("start after end")
    page = BeautifulSoup(html, "html.parser")
    output: dict = {}
    conflicts: set[tuple[str, str, str]] = set()
    active = None
    have_header = False
    for row in page.find_all("tr"):
        cells = [" ".join(" ".join(cell.stripped_strings).split())
                 for cell in row.find_all(["td", "th"], recursive=False)]
        # GURI may nest menu tables inside layout rows; do not read parent text.
        if not cells:
            continue
        nonempty = [value for value in cells if value]
        title = _TITLE.fullmatch(nonempty[0]) if len(nonempty) == 1 else None
        if title:
            slug = _normalized(title[1]).replace(" ", "-")
            try:
                active = (f"unipampa-{slug}", _date(title[2]), _date(title[3]))
            except ValueError:
                active = None
            have_header = False
            continue
        if nonempty and re.match(r"^RU\s*-", nonempty[0], re.I):
            active = None
            have_header = False
            continue
        if tuple(map(_normalized, cells)) == _COLUMNS:
            have_header = True
            continue
        if not have_header or not active or active[0] not in UNITS or len(cells) != len(_COLUMNS):
            continue
        day = _DAY.search(cells[0])
        meal = _MEALS.get(_normalized(cells[1]))
        if not day or not meal:
            continue
        try:
            when = _date(day[0])
        except ValueError:
            continue
        unit, week_start, week_end = active
        if not (start <= when <= end and week_start <= when <= week_end):
            continue
        day_key = when.isoformat()
        key = (unit, day_key, meal)
        if key in conflicts:
            continue
        if any(_CLOSED.fullmatch(_normalized(value).strip(" .!")) for value in cells[2:]):
            conflicts.add(key)
            output.get(unit, {}).get(day_key, {}).pop(meal, None)
            continue
        categories = {category: [value] for category, value in zip(_CATEGORIES, cells[2:])
                      if _normalized(value) not in _MISSING}
        if not categories:
            continue
        meals = output.setdefault(unit, {}).setdefault(day_key, {})
        previous = meals.get(meal)
        if previous is not None and previous != categories:
            conflicts.add(key)
            meals.pop(meal)
        else:
            meals[meal] = categories
    return {unit: {day: meals for day, meals in days.items() if meals}
            for unit, days in output.items() if any(days.values())}


def collect(start: date, end: date) -> dict:
    """Download one public snapshot only; leave the date window to the caller."""
    # Use the platform curl trust store (macOS Keychain / Linux system CAs).
    # Do not follow redirects or disable TLS verification.
    try:
        result = subprocess.run(
            ['curl', '--disable', '--proto', '=https', '--fail', '--silent',
             '--show-error', '--connect-timeout', '8', '--max-time', '20',
             '--max-filesize', '5000000', '--user-agent', 'CampusDine menu collector',
             '--write-out', '\n%{response_code}', SOURCE_URL],
            check=True, capture_output=True, timeout=22,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError('GURI: falha ao baixar o cardápio com TLS verificado') from exc
    html, _, status = result.stdout.rpartition(b'\n')
    if status != b'200' or not html or len(html) > 5_000_000:
        raise ValueError('GURI: resposta HTTP inválida ou acima de 5 MB')
    return parse_menu(html, start, end)
