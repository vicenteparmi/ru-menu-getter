import unittest

from UFC import CAMPUSES


class UFCCampusNames(unittest.TestCase):
    def test_interior_names_distinguish_the_four_campuses(self):
        expected = {'crateus': 'RU Crateús', 'quixada': 'RU Quixadá',
                    'russas': 'RU Russas', 'sobral': 'RU Sobral'}
        for key, name in expected.items():
            campus = CAMPUSES[key]
            self.assertEqual(campus.metadata()[f'{campus.restaurant}/name'], name)
        self.assertEqual(CAMPUSES['fortaleza'].restaurant_name, 'Restaurante Universitário')
