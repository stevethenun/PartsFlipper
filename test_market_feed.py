import copy
import datetime as dt
import unittest
from unittest.mock import patch

import app
import market_feed as mf
import vehicle_first as vf

TODAY = dt.date(2026, 12, 11)
HEADER = 'part_number,make,model,year,part_type,sold_date,price,status,url,title,condition\n'
SILVERADO_KEY = 'ballpark:research:CHEVROLET:SILVERADO 1500:2003-2006:overhead-console'


def feed(*rows):
    return HEADER + ''.join(r + '\n' for r in rows)


class MarketFeedParseTest(unittest.TestCase):
    def parse(self, text):
        return mf.parse(text, TODAY, app.ebay_item_id)

    def test_generation_and_exact_keys(self):
        result = self.parse(feed(
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.com/itm/178502659792,GMT800 console gray,Used',
            '44510-48060,Lexus,RX400h,2008,abs-hydraulic-actuator,2026-10-02,449.99,confirmed,https://www.ebay.com/itm/377518654060,RX400h ABS actuator,Used'))
        self.assertEqual((result['accepted'], result['rejected']), (2, 0))
        market = result['market']
        self.assertEqual(market[SILVERADO_KEY]['sales'][0]['price'], 110)
        self.assertIn('oem:4451048060', market)
        self.assertIn('ballpark:research:LEXUS:RX 400H:2006-2008:abs-hydraulic-actuator', market)
        sale = market['oem:4451048060']['sales'][0]
        self.assertEqual((sale['status'], sale['url']), ('confirmed', 'https://www.ebay.com/itm/377518654060'))

    def test_rejects_rows_that_are_not_recent_us_sold_listings(self):
        result = self.parse(feed(
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.de/itm/178502659792,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,offer_unknown,https://www.ebay.com/itm/178502659701,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-12-20,110,displayed,https://www.ebay.com/itm/178502659702,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,2025-11-01,110,displayed,https://www.ebay.com/itm/178502659703,,',
            ',Chevrolet,Silverado 1500,2004,not-a-part,2026-11-20,110,displayed,https://www.ebay.com/itm/178502659704,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,0,displayed,https://www.ebay.com/itm/178502659705,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,Nov 20,110,displayed,https://www.ebay.com/itm/178502659706,,',
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.com/sch/i.html?_nkw=x,,'))
        self.assertEqual((result['accepted'], result['rejected']), (0, 8))
        self.assertEqual(result['market'], {})

    def test_same_listing_counts_once(self):
        row = ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.com/itm/178502659792,,'
        result = self.parse(feed(row, row.replace('2004', '2005')))
        self.assertEqual(len(result['market'][SILVERADO_KEY]['sales']), 1)

    def test_missing_columns_is_an_error(self):
        with self.assertRaises(ValueError):
            self.parse('make,model\nChevrolet,Silverado\n')


class MarketFeedPipelineTest(unittest.TestCase):
    def setUp(self):
        self.clock = dt.datetime(2026, 12, 11, 20, tzinfo=app.TZ)
        patcher = patch.object(app, 'now', lambda: self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.yard = 'East Bethel'
        self.v = {'yard': self.yard, 'year': 2004, 'make': 'CHEVROLET', 'model': 'SILVERADO 1500 PICKUP',
                  'color': 'White', 'row': '211', 'vin': '1GCEK19T44E325035', 'added': '2026-12-08', 'source': 'fixture'}
        market = mf.parse(feed(
            ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.com/itm/178502659792,,',
            ',GMC,Sierra 1500,2005,overhead-console,2026-10-30,90,displayed,https://www.ebay.com/itm/178502659793,,',
            ',Chevrolet,Silverado 1500,2005,overhead-console,2026-11-02,100,displayed,https://www.ebay.com/itm/178502659794,,'),
            TODAY, app.ebay_item_id)['market']
        self.state = {'vehicles': [self.v], 'settings': app.DEFAULTS.copy(), 'comps': [], 'picks': {}, 'prices': {},
                      'yard_checks': {}, 'feed_market': market,
                      'status': {self.yard: {'state': 'Full snapshot retrieved', 'last_success': self.clock.isoformat()}}}

    def test_feed_ballpark_shows_on_matching_car(self):
        pipe = vf.Pipeline(self.state, app.region_settings(self.state['settings']), app)
        parts = pipe.donor(self.yard, self.v['vin'])['parts']
        console = next(p for p in parts if p['rule_id'] == 'vf-overhead-console')
        # Two Silverado sales count for this generation; the Sierra sale is a different model.
        self.assertEqual((console['ballpark_median'], console['ballpark_count']), (105, 2))
        self.assertIsNone(console['gross'])

    def test_refresh_keeps_last_good_feed(self):
        state = copy.deepcopy(app.STATE)
        good = feed(',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,110,displayed,https://www.ebay.com/itm/178502659792,,')
        with patch.object(app, 'STATE', state), patch.object(app, 'save'), patch.object(app, 'fetch', return_value=good):
            self.assertEqual(app.refresh_market_feed(), 1)
            self.assertIn(SILVERADO_KEY, state['feed_market'])
            self.assertEqual(state['comp_refresh']['market_rows'], 1)
        with patch.object(app, 'STATE', state), patch.object(app, 'save'), \
                patch.object(app, 'fetch', side_effect=OSError('404')):
            self.assertIsNone(app.refresh_market_feed())
            self.assertIn(SILVERADO_KEY, state['feed_market'])
            self.assertTrue(state['comp_refresh']['market_failed'])


if __name__ == '__main__':
    unittest.main()
