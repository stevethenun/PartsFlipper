import json
import re
import unittest

import search_terms as st

RULE_FILES = ('rules.json', 'premium_rules.json', 'quick_rules.json', 'donor_rules.json')


def required_words(query):
    return [w for w in query.split() if not w.startswith('-')]


class SearchTermsTest(unittest.TestCase):
    def test_part_numbers_win(self):
        self.assertEqual(st.simplify('2003 2006 Tahoe Yukon Bose amplifier 15054674 OEM'), '15054674')
        self.assertEqual(st.simplify('Lexus Toyota 44510-48060 ABS actuator OEM used -pigtail -repair'),
                         '44510-48060 -pigtail -repair')
        self.assertEqual(st.simplify('Ford 4C3Z-12B599-CRM Fuel injection module OEM used'), '4C3Z-12B599-CRM')

    def test_years_models_and_filler_are_trimmed(self):
        self.assertEqual(st.simplify('1999-2002 CHEVROLET SILVERADO 1500 Overhead console OEM used'),
                         'CHEVROLET SILVERADO 1500 Overhead console')
        self.assertEqual(st.simplify('2000 2006 Tahoe Yukon Silverado overhead console OEM beige -long',
                                     ['SILVERADO', 'SIERRA', 'TAHOE', 'SUBURBAN', 'YUKON']),
                         'Tahoe overhead console beige -long')
        self.assertFalse(st.is_part_number('1999-2006'))
        self.assertFalse(st.is_part_number('RX400H'))
        # Running it twice changes nothing.
        once = st.simplify('2008 2011 Saab 9-3 ice block left tail lamp OEM')
        self.assertEqual(once, 'Saab 9-3 ice block tail light')
        self.assertEqual(st.simplify(once), once)

    def test_generic_queries_read_like_titles(self):
        self.assertEqual(st.generic_query('CHEVROLET', 'SILVERADO 1500', 'overhead-console'), 'Silverado overhead console')
        self.assertEqual(st.generic_query('LEXUS', 'RX 400H', 'abs-hydraulic-actuator'), 'RX400H ABS pump')
        self.assertEqual(st.generic_query('TOYOTA', 'PRIUS', 'engine-control-module'), 'Prius ECU')
        self.assertEqual(st.generic_query('FORD', 'F-150', 'instrument-cluster'), 'F150 cluster')
        self.assertEqual(st.generic_query('BMW', '3 SERIES', 'engine-control-module'), 'BMW 3 Series DME')
        self.assertEqual(st.generic_query('MAZDA', '3', 'radio-head-unit'), 'Mazda 3 radio')
        self.assertEqual(st.generic_query('CHEVROLET', 'SILVERADO 1500 PICKUP', 'left-headlamp'), 'Silverado headlight')

    def test_every_catalog_part_has_a_short_term(self):
        with open('master_parts.json') as f:
            parts = json.load(f)
        for p in parts:
            term = st.part_term(p['id'], p['name'], 'FORD')
            self.assertTrue(term, p['id'])
            self.assertLessEqual(len(term.split()), 4, p['id'])
            self.assertNotRegex(term, r'(?i)\b(oem|used|left|right|driver|passenger)\b|[()]')

    def test_every_rule_search_is_short(self):
        for name in RULE_FILES:
            with open(name) as f:
                rules = json.load(f)
            for rule in rules:
                query = st.rule_query(rule, 'CHEVROLET', 'SILVERADO 1500')
                words = required_words(query)
                self.assertTrue(words, rule['id'])
                self.assertLessEqual(len(words), 6, (rule['id'], query))
                self.assertNotRegex(query, r'(?i)\b(oem|used)\b|\b(19|20)\d\d\b|[{}]', (rule['id'], query))


if __name__ == '__main__':
    unittest.main()
