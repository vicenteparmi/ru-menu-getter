"""Read the official Blumenau weekly image, checking the dates and table layout."""
import datetime as dt
import io
import re
import subprocess
from unicodedata import normalize
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from PIL import Image, ImageOps

from .base_scraper import fetch_source
from .pdf_menu import WEEKDAYS, payload


def read_image(url):
    response = fetch_source(url)
    with Image.open(io.BytesIO(response.content)) as image:
        return image.convert('RGB')


def ocr(image, box, mode=6):
    width, height = image.size
    region = image.crop(tuple(round(value * size) for value, size in zip(box, (width, height) * 2)))
    gray = ImageOps.autocontrast(ImageOps.grayscale(region))
    enlarged = gray.resize((gray.width * 3, gray.height * 3), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    enlarged.save(buffer, format='PNG')
    result = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', 'por', '--psm', str(mode)],
                            input=buffer.getvalue(), capture_output=True, check=True, timeout=25)
    return [line.strip(' |') for line in result.stdout.decode().splitlines() if line.strip(' |')]


def plain(text):
    return normalize('NFKD', text).encode('ascii', 'ignore').decode().casefold()


def menu_week(image):
    # Both layouts place the printed date range in the banner at the top.
    header = ' '.join(ocr(image, (.18, .078, .998, .111)))
    match = re.search(r'(\d{2}/\d{2})\s+a\s+(\d{2}/\d{2}/\d{4})', header)
    if not match:
        return None
    end = dt.datetime.strptime(match[2], '%d/%m/%Y').date()
    start = end - dt.timedelta(days=4)
    if start.strftime('%d/%m') == match[1] and start.weekday() == 0:
        return start, end
    return None


def parse_week(image, date, breakfast, *, lunch_only=False):
    week = menu_week(image)
    if not week or not week[0] <= date <= week[1]:
        raise ValueError('Blumenau: intervalo ilegível ou fora da semana solicitada')

    columns = (.178, .346, .514, .677, .843, 1)
    heading_band = (.115, .151)
    bands = ((.151, .197), (.197, .275), (.275, .307),
             (.307, .402), (.402, .429), (.429, .457))
    # The December 14 layout leaves a right margin and has taller rows.
    if image.width / image.height > 1.6:
        columns = (.165, .317, .470, .617, .769, .924)
        heading_band = (.119, .161)
        bands = ((.162, .219), (.219, .301), (.302, .345),
                 (.346, .459), (.460, .489), (.490, .523))

    result = {}
    for column, (left, right) in enumerate(zip(columns, columns[1:])):
        day = week[0] + dt.timedelta(days=column)
        heading = ' '.join(ocr(image, (left, heading_band[0], right, heading_band[1]), 7))
        if plain(heading) != plain(WEEKDAYS[column].split('-')[0]):
            raise ValueError(f'Blumenau: coluna inesperada para {day}')
        sections = [ocr(image, (left + .005, top, right - .005, bottom))
                    for top, bottom in bands]
        main, sides, garnish, salads, vegetarian, dessert = sections
        if not all(sections):
            raise ValueError(f'Blumenau: seção ilegível na coluna de {day}')
        if salads[-1].casefold() == 'agridoce' and len(salads) > 1:
            salads[-2:] = [' '.join(salads[-2:])]
        main_dish = re.sub(r'\bCame moída\b', 'Carne moída', ' '.join(main))
        main_dish = re.sub(r'\blarania\b', 'laranja', main_dish)
        items = [main_dish, ' '.join(vegetarian) + ' (opção vegetariana)',
                 *sides, ' '.join(garnish), *salads, ' '.join(dessert)]
        if len(items) < 8 or not any('arroz integral' in item.casefold() for item in items):
            raise ValueError(f'Blumenau: itens insuficientes na coluna de {day}')
        result[day.isoformat()] = payload(day, [breakfast, items, [] if lunch_only else items.copy()])
    return result


def collect(scraper, date):
    # On weekends, use the same week's publication. The source lists weekdays only.
    reference = date - dt.timedelta(days=max(0, date.weekday() - 4))
    soup = BeautifulSoup(scraper.fetch_html(scraper.BASE_URL), 'html.parser')
    images = soup.select('article img[src]')
    week_images = []
    breakfast_source = None
    for image in images:
        source = urljoin(scraper.BASE_URL, image['src']).replace('http://', 'https://', 1)
        name = plain(unquote(urlsplit(source).path.rsplit('/', 1)[-1]))
        if name.startswith(('cardapio', 'alteracao-cardapio')):
            week_images.append(source)
        elif name.startswith('cafedamanha'):
            breakfast_source = source

    for source in dict.fromkeys(week_images):
        image = read_image(source)
        week = menu_week(image)
        if week and week[0] <= reference <= week[1]:
            break
    else:
        raise ValueError(f'Blumenau: imagem do cardápio não encontrada para {reference}')

    # Horários publicados no aviso oficial da UFSC Blumenau de 08/12/2026.
    lunch_only = (dt.date(2026, 12, 14) <= reference <= dt.date(2026, 12, 18)
                  or dt.date(2027, 1, 18) <= reference <= dt.date(2027, 2, 26))
    breakfast = []
    if not lunch_only:
        if not breakfast_source:
            raise ValueError('Blumenau: cardápio de café ausente')
        breakfast = ocr(read_image(breakfast_source), (.015, .19, .58, .992))
        if len(breakfast) != 9 or not {'café', 'chá', 'fruta'} <= {item.casefold() for item in breakfast}:
            raise ValueError('Blumenau: estrutura do café da manhã inesperada')
        if breakfast[2].lower().endswith(' ou'):
            breakfast[2:4] = [' '.join(breakfast[2:4])]
    return parse_week(image, reference, breakfast, lunch_only=lunch_only)
