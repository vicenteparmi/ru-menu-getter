"""Read the two public UFPE weekly menus. No Firebase writes or import side effects."""
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
import re
from urllib.request import Request, urlopen

UNIVERSITY = "UFPE"
UNITS = {
    "ufpe_recife": ("recife", "Recife, Pernambuco", "Av. Reitor Joaquim Amazonas, s/n, Cidade Universitária, Recife - PE", "Recife"),
    "ufpe_caa": ("caruaru", "Caruaru, Pernambuco", "BR-104, km 59, s/n, Nova Caruaru, Caruaru - PE", "Centro Acadêmico do Agreste"),
}
_SLUGS = {"ufpe_recife": "recife", "ufpe_caa": "caa"}
MENU_URLS = {unit: f"https://ru.ufpe.br/{slug}/cardapio/" for unit, slug in _SLUGS.items()}
_DAYS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
_MEALS = {"Desjejum": "breakfast", "Café da manhã": "breakfast", "Almoço": "lunch", "Jantar": "dinner"}
_RANGE = re.compile(r"(?<!\d)(\d{2}/\d{2}/\d{4})\s+a\s+(\d{2}/\d{2}/\d{4})(?!\d)")
_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_LIMIT = 2_000_000


class _Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def text(self):
        return " ".join(" ".join(c if isinstance(c, str) else c.text() for c in self.children).split())

    def find(self, **attrs):
        for c in self.children:
            if isinstance(c, str):
                continue
            if all(c.attrs.get(k) == v for k, v in attrs.items()):
                yield c
            yield from c.find(**attrs)

    def cls(self, name):
        return (c for c in self.find() if name in (c.attrs.get("class") or "").split())


class _Document(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = _Node("")
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_menu(html: str, expected_slug: str, start: date, end: date) -> dict:
    """Parse only dated dishes for one unit and reject unknown/contradictory layouts."""
    if start > end:
        raise ValueError("initial date must be on or before end date")
    doc = _Document(html).root
    menus = list(doc.find(**{"data-menu-unit": expected_slug}))
    if len(menus) != 1:
        raise ValueError(f"UFPE {expected_slug}: expected exactly one weekly menu")
    main = next(node for node in doc.find() if node.tag == "main")
    header = next(node for node in main.find() if node.tag == "header")
    ranges = _RANGE.findall(header.text())
    if len(ranges) != 1:
        raise ValueError(f"UFPE {expected_slug}: missing or ambiguous published date range")
    first, last = (datetime.strptime(value, "%d/%m/%Y").date() for value in ranges[0])
    if not 0 <= (last - first).days < 7:
        raise ValueError(f"UFPE {expected_slug}: invalid published date range")

    result = {}
    seen = set()
    for panel in menus[0].find(role="tabpanel"):
        prefix = "weekly-menu-panel-"
        panel_id = panel.attrs.get("id", "")
        day = panel_id.removeprefix(prefix)
        if not panel_id.startswith(prefix) or day not in _DAYS or day in seen:
            raise ValueError(f"UFPE {expected_slug}: unexpected or duplicate day panel {panel_id!r}")
        seen.add(day)
        day_date = first + timedelta(days=(_DAYS.index(day) - first.weekday()) % 7)
        if not first <= day_date <= last:
            raise ValueError(f"UFPE {expected_slug}: day panel outside the published week: {day}")
        if not start <= day_date <= end:
            continue

        meals = {}
        meal_seen = set()
        rows = list(panel.cls("weekly-menu-table-row"))
        if not rows and not list(panel.cls("weekly-menu-service-notice")):
            raise ValueError(f"UFPE {expected_slug}: missing meal rows on {day_date}")
        for row in rows:
            name = next(row.find(role="rowheader")).text()
            key = _MEALS.get(name)
            if key is None or key in meal_seen:
                raise ValueError(f"UFPE {expected_slug}: unexpected or duplicate meal {name!r}")
            meal_seen.add(key)
            if list(row.cls("weekly-menu-service-notice")):
                if list(row.cls("weekly-menu-content-item")):
                    raise ValueError(f"UFPE {expected_slug}: closed meal has dishes on {day_date}")
                continue
            categories = {}
            for cell in row.find(role="cell"):
                labels = list(cell.cls("weekly-menu-cell-label"))
                if len(labels) != 1:
                    raise ValueError(f"UFPE {expected_slug}: missing dish category on {day_date}")
                category = labels[0].text()
                dishes = []
                for item in cell.cls("weekly-menu-content-item"):
                    # The name is a direct span; any dietary badge is nested separately.
                    label = next((child for child in item.children
                                  if isinstance(child, _Node) and child.tag == "span"), None)
                    if label is None or not label.text():
                        raise ValueError(f"UFPE {expected_slug}: missing dish label on {day_date}")
                    dish = label.text()
                    badges = {badge.text().casefold() for badge in item.find()
                              if badge.tag == "span" and badge is not label}
                    if badges & {"vegano", "vegana"}:
                        dish += " (opção vegana)"
                    elif badges & {"vegetariano", "vegetariana"}:
                        dish += " (opção vegetariana)"
                    if dish not in dishes:
                        dishes.append(dish)
                if dishes:
                    categories.setdefault(category, []).extend(dishes)
            if categories:
                meals[key] = categories
        if meals:
            result[day_date.isoformat()] = meals
    if not seen:
        raise ValueError(f"UFPE {expected_slug}: no published day panels")
    return result


def collect(start: date, end: date) -> dict:
    """Download the currently published week for both RUs (unauthenticated HTML)."""
    if start > end:
        raise ValueError("initial date must be on or before end date")
    result = {}
    for unit_id, slug in _SLUGS.items():
        request = Request(f"https://ru.ufpe.br/{slug}/cardapio/",
                          headers={"User-Agent": "CampusDine/1.0 (public university menus)"})
        with urlopen(request, timeout=20) as response:
            if response.headers.get_content_type() != "text/html":
                raise ValueError(f"UFPE {slug}: expected an HTML menu")
            content = response.read(_LIMIT + 1)
            if len(content) > _LIMIT:
                raise ValueError(f"UFPE {slug}: response exceeds size limit")
            html = content.decode(response.headers.get_content_charset() or "utf-8")
        result[unit_id] = parse_menu(html, slug, start, end)
    return result
