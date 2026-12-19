import datetime as dt
import unittest
from unittest.mock import patch

import UFC
import UFV
import UPCOIMBRA


DAY = dt.date(2026, 12, 21)
NEXT = dt.date(2026, 12, 22)
PAUSE = ((DAY, DAY),)


class PythonCollectionPausesTests(unittest.TestCase):
    def test_ufc_skips_requests_and_upload_when_all_paused(self):
        with patch('sys.argv', ['UFC.py', '--start', str(DAY), '--end', str(DAY), '--upload']), \
             patch.object(UFC, 'load_collection_pauses', return_value=PAUSE), \
             patch.object(UFC.requests, 'Session') as http, patch.object(UFC, 'upload') as upload:
            UFC.main()
            http.assert_not_called()
            upload.assert_not_called()

    def test_ufc_requests_and_uploads_only_open_dates(self):
        with patch('sys.argv', ['UFC.py', '--start', str(DAY), '--end', str(NEXT), '--upload']), \
             patch.object(UFC, 'load_collection_pauses', return_value=PAUSE), \
             patch.object(UFC.requests, 'Session') as http, \
             patch.object(UFC, 'parse_day', return_value={'menu': [['Arroz']]}), \
             patch.object(UFC, 'Firebase') as firebase, patch.object(UFC, 'upload') as upload:
            expected_url = f"{UFC.CAMPUSES['fortaleza'].source}/{NEXT}"
            request = http.return_value.__enter__.return_value.get
            request.return_value.url = expected_url
            UFC.main()
            request.assert_called_once_with(expected_url, timeout=20)
            self.assertEqual(list(upload.call_args.args[1]), [str(NEXT)])

    def test_ufv_skips_source_when_all_paused(self):
        with patch.object(UFV, 'discover_endpoint') as endpoint:
            self.assertEqual(UFV.collect(DAY, 1, dict.fromkeys(UFV.RESTAURANTS, PAUSE)), {})
            endpoint.assert_not_called()

    def test_ufv_does_not_write_paused_unit_or_synthetic_meals_for_it(self):
        with patch.object(UFV, 'discover_endpoint', return_value='fake'), \
             patch.object(UFV, 'request', return_value=b'{}'), \
             patch.object(UFV, 'parse_day', return_value={'ru-i': [[], ['Arroz'], []], 'ru-ii': [[], ['Feijão'], []]}):
            values = UFV.collect(DAY, 2, {'ru-i': PAUSE})
            self.assertEqual(list(values['ru-i']), [str(NEXT)])
            self.assertEqual(list(values['ru-ii']), [str(DAY), str(NEXT)])

    def test_coimbra_skips_source_when_all_paused(self):
        with patch.object(UPCOIMBRA, 'request') as request:
            self.assertEqual(UPCOIMBRA.collect(DAY, DAY, dict.fromkeys(UPCOIMBRA.RESTAURANTS, PAUSE)), {})
            request.assert_not_called()

    def test_coimbra_shared_pdf_retains_only_open_venues_and_days(self):
        units = {'esac', 'isec'}
        with patch.object(UPCOIMBRA, 'request'), patch.object(UPCOIMBRA, 'discover_documents', return_value=[
            ('https://www.ipc.pt/demo.pdf', 'almoco', units, (DAY, NEXT)),
        ]), patch.object(UPCOIMBRA, 'parse_pdf', return_value=(units, {DAY: ['Arroz'], NEXT: ['Sopa']})):
            result = UPCOIMBRA.collect(DAY, NEXT, {'esac': PAUSE})
            self.assertEqual(list(result['esac']), [str(NEXT)])
            self.assertEqual(list(result['isec']), [str(DAY), str(NEXT)])
