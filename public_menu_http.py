"""Fetch official menu pages while tolerating temporary source outages."""
import sys
import time

import requests


def fetch_menu_page(url, *, label):
    for attempt in range(2):
        try:
            response = requests.get(url, timeout=25)
            response.raise_for_status()
            return response.text
        except requests.exceptions.SSLError:
            raise
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            reason = type(exc).__name__
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code
            if status != 429 and not 500 <= status < 600:
                raise
            reason = f'HTTP {status}'

        if attempt == 0:
            time.sleep(1)
    print(f'[{label}] Fonte temporariamente inacessível ({reason}); coleta ignorada.', file=sys.stderr)
    return None
