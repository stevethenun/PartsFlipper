"""Variant pricing, listing de-duplication, check persistence and sold-price freshness."""
import copy
import datetime as dt
import unittest
from unittest.mock import patch

import app
import market_feed
import vehicle_first as vf

CLOCK = dt.datetime(2026, 12, 11, 20, tzinfo=app.TZ)
YARD = 'East Bethel'
SILVERADO = {'yard': YARD, 'year': 2004, 'make': 'CHEVROLET', 'model': 'SILVERADO 1500 PICKUP', 'color': 'White',
             'row': '211', 'vin': '1GCEK19T44E325035', 'added': '2026-12-08', 'source': 'fixture'}


def comp(rule, item, price, day, url=None):
    return {'rule_id': rule, 'sold_date': day, 'price': price, 'status': 'displayed',
            'url': url or 'https://www.ebay.com/itm/' + item, 'notes': 'fixture'}


class TripReviewTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(app, 'now', lambda: CLOCK)
        patcher.start()
        self.addCleanup(patcher.stop)
        feed = ('part_number,make,model,year,part_type,sold_date,price,status,url\n'
                ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,100,displayed,https://www.ebay.com/itm/300000000001\n'
                ',Chevrolet,Silverado 1500,2005,overhead-console,2026-11-02,110,displayed,https://www.ebay.com/itm/300000000002\n')
        self.state = {
            'vehicles': [dict(SILVERADO)], 'settings': app.DEFAULTS.copy(), 'picks': {}, 'prices': {}, 'yard_checks': {},
            'status': {YARD: {'state': 'Full snapshot retrieved', 'last_success': CLOCK.isoformat()}},
            'vehicle_yard_prices': {YARD: {'rows': {'CONSOLE (ANY)': [29.14, 0]}, 'date': '2026-12-11', 'url': app.PRICE_URL}},
            'comps': [comp('quick-gmt800-long-gray', '178502659792', 120, '2026-11-12'),
                      comp('quick-gmt800-long-gray', '147629485146', 100, '2026-10-20'),
                      comp('quick-gm-short-beige', '389933996779', 54.95, '2026-11-28')],
            'feed_market': market_feed.parse(feed, CLOCK.date(), app.ebay_item_id)['market']}

    def pipe(self):
        return vf.Pipeline(self.state, app.region_settings(self.state['settings']), app)

    def parts(self):
        return {p['rule_id']: p for p in self.pipe().donor(YARD, SILVERADO['vin'])['parts']}

    def test_ballpark_never_shows_on_exact_variants(self):
        parts = self.parts()
        gray, beige, generic = parts['quick-gmt800-long-gray'], parts['quick-gm-short-beige'], parts['vf-overhead-console']
        # Exact variants keep only their own sales.
        self.assertEqual((gray['median'], gray['count'], gray['gross']), (110, 2, 80.86))
        self.assertEqual((beige['median'], beige['count'], beige['gross']), (54.95, 1, 25.81))
        for row in (gray, beige):
            self.assertIsNone(row['ballpark_median'])
            self.assertIsNone(row['ballpark_gross'])
            self.assertEqual(row['ballpark_count'], 0)
        # The model-wide ballpark appears once, on the generic row.
        self.assertEqual((generic['ballpark_median'], generic['ballpark_count']), (105, 2))
        self.assertIsNone(generic['median'])

    def test_card_total_uses_exact_evidence_once(self):
        card = self.pipe().summary()[0]['cars'][0]
        # Long gray (2 sales) is the only exact total. The beige single sale and the generic
        # ballpark share the same position, so neither adds to it.
        self.assertEqual((card['total'], card['total_label'], card['ballpark']), (80.86, 'If confirmed', None))
        self.assertEqual(card['sold_parts'], 3)

    def test_same_listing_counted_once_across_sources(self):
        rule = {'id': 'fixture-abs', 'part_numbers': ['44510-48060']}
        state = {'comps': [comp('fixture-abs', '', 399.92, '2026-09-21',
                                url='https://www.ebay.com/itm/Lexus-RX400h-ABS/188957519075?hash=item2bf'),
                           comp('fixture-abs', '257198467684', 475, '2026-10-08')],
                 'feed_market': {'oem:4451048060': {'sales': [
                     {'sold_date': '2026-09-21', 'price': 399.92, 'status': 'displayed',
                      'url': 'https://www.ebay.com/itm/188957519075'}]}}}
        evidence = vf.evidence_index(vf.market_rows(state, [rule]), CLOCK.date(), 90, False)
        self.assertEqual(evidence['oem:4451048060']['count'], 2)
        self.assertEqual(evidence['oem:4451048060']['median'], 437.46)

    def test_checked_part_stays_checked_after_inventory_refresh(self):
        part = self.parts()['quick-gmt800-long-gray']
        app.record_yard_check(self.state, self.state, {'id': part['id'], 'result': 'part_found'})
        # A later scan re-lists the same car (new row, new arrival date).
        self.state['vehicles'] = [{**SILVERADO, 'row': '215', 'added': '2026-12-11'}]
        parts = self.parts()
        self.assertNotIn('quick-gmt800-long-gray', parts)
        # The console position is settled, so the other console rows for it go too.
        self.assertNotIn('quick-gm-short-beige', parts)
        self.assertNotIn('vf-overhead-console', parts)
        self.assertIn('vf-alternator', parts)
        card = self.pipe().summary()[0]['cars'][0]
        self.assertIsNone(card['total'])
        app.record_yard_check(self.state, self.state, {'id': part['id'], 'result': 'undo'})
        self.assertIn('quick-gmt800-long-gray', self.parts())

    def test_car_gone_undo_uses_car_key(self):
        part = self.parts()['quick-gmt800-long-gray']
        app.record_yard_check(self.state, self.state, {'id': part['id'], 'result': 'car_gone'})
        car_key = YARD + '|' + SILVERADO['vin']
        self.assertIn(car_key, self.state['yard_checks'])
        self.assertEqual(self.pipe().summary()[0]['cars'], [])
        app.record_yard_check(self.state, self.state, {'id': car_key, 'result': 'undo'})
        self.assertEqual(len(self.pipe().summary()[0]['cars']), 1)

    def test_duplicate_listing_in_one_yard_is_one_card(self):
        self.state['vehicles'] = [dict(SILVERADO), dict(SILVERADO, row='211', added='2026-12-09')]
        self.assertEqual(len(self.pipe().summary()[0]['cars']), 1)

    def test_freshness_reports_newest_sale_and_failures(self):
        state = {'comps': self.state['comps'] + [{**comp('x', '1', 50, '2026-12-20')}],  # future: ignored
                 'feed_market': self.state['feed_market'],
                 'comp_refresh': {'success': '2026-12-11T19:00:00-06:00', 'market_success': '2026-12-11T19:30:00-06:00',
                                  'market_failed': '2026-12-11T19:45:00-06:00'}}
        fresh = app.sold_freshness(state)
        self.assertEqual(fresh['newest_sale'], '2026-11-28')
        self.assertEqual(fresh['checked'], '2026-12-11T19:30:00-06:00')
        self.assertEqual([f['source'] for f in fresh['failures']], ['market'])

    def fresh(self, **refresh):
        return app.sold_freshness({'comps': [], 'comp_refresh': refresh})

    def test_each_source_is_judged_against_its_own_success(self):
        # Daily broke at 16:00; market recovered later at 16:00:01. Daily must still warn.
        f = self.fresh(daily_success='2026-12-11T15:00:00-06:00', daily_failed='2026-12-11T16:00:00-06:00',
                       market_success='2026-12-11T16:00:01-06:00')
        self.assertEqual([x['source'] for x in f['failures']], ['daily'])
        self.assertEqual(f['failures'][0]['last_good'], '2026-12-11T15:00:00-06:00')
        # Reverse direction: market broke later than daily's success; daily is healthy.
        f = self.fresh(daily_success='2026-12-11T16:00:01-06:00', market_success='2026-12-11T15:00:00-06:00',
                       market_failed='2026-12-11T16:00:00-06:00')
        self.assertEqual([x['source'] for x in f['failures']], ['market'])
        # Both broken, then each recovers on its own.
        f = self.fresh(daily_success='2026-12-11T10:00:00-06:00', daily_failed='2026-12-11T11:00:00-06:00',
                       market_success='2026-12-11T10:00:00-06:00', market_failed='2026-12-11T11:30:00-06:00')
        self.assertEqual({x['source'] for x in f['failures']}, {'daily', 'market'})
        f = self.fresh(daily_success='2026-12-11T12:00:00-06:00', daily_failed='2026-12-11T11:00:00-06:00',
                       market_success='2026-12-11T10:00:00-06:00', market_failed='2026-12-11T11:30:00-06:00')
        self.assertEqual([x['source'] for x in f['failures']], ['market'])
        f = self.fresh(daily_success='2026-12-11T12:00:00-06:00', daily_failed='2026-12-11T11:00:00-06:00',
                       market_success='2026-12-11T12:00:01-06:00', market_failed='2026-12-11T11:30:00-06:00')
        self.assertEqual(f['failures'], [])
        # Never succeeded at all still warns.
        self.assertEqual([x['source'] for x in self.fresh(market_failed='2026-12-11T11:00:00-06:00')['failures']], ['market'])

    def test_all_rejected_file_is_a_failure_but_header_only_is_not(self):
        header = 'part_number,make,model,year,part_type,sold_date,price,status,url\n'
        good = self.state['feed_market']
        state = copy.deepcopy(app.STATE)
        state.update(comp_refresh={}, feed_market=dict(good))
        bad_rows = header + ',Chevrolet,Silverado 1500,2004,overhead-console,2026-11-20,-5,displayed,https://www.ebay.com/itm/300000000009\n'
        with patch.object(app, 'STATE', state), patch.object(app, 'save'):
            with patch.object(app, 'fetch', return_value=bad_rows):
                self.assertIsNone(app.refresh_market_feed())
            self.assertEqual(state['feed_market'], good)
            self.assertTrue(state['comp_refresh']['market_failed'])
            self.assertNotIn('market_success', state['comp_refresh'])
            self.assertEqual([x['source'] for x in app.sold_freshness(state)['failures']], ['market'])
            with patch.object(app, 'fetch', return_value=header):
                self.assertEqual(app.refresh_market_feed(), 0)
            self.assertEqual(state['feed_market'], good)
            self.assertEqual(app.sold_freshness(state)['failures'], [])

    def test_failed_daily_file_keeps_earlier_prices(self):
        state = copy.deepcopy(app.STATE)
        state.update(comp_refresh={}, comps=list(self.state['comps']), feed_market=dict(self.state['feed_market']))
        state['settings'].update(comps_feed='')
        header = 'part_number,make,model,year,part_type,sold_date,price,status,url\n'

        def fetch(url, **kw):
            if url == app.MARKET_FEED:
                return header
            raise OSError('feed unavailable')
        with patch.object(app, 'STATE', state), patch.object(app, 'save'), patch.object(app, 'fetch', side_effect=fetch), \
                patch.object(app, 'DATA', app.Path('/nonexistent-flipper-data')):
            app.refresh_comps()
        refresh = state['comp_refresh']
        self.assertNotIn('success', refresh)
        self.assertTrue(refresh['daily_failed'])
        self.assertNotIn('daily_success', refresh)
        self.assertTrue(refresh['market_success'])
        self.assertEqual([x['source'] for x in app.sold_freshness(state)['failures']], ['daily'])
        self.assertEqual(refresh['state'], 'Some sold-price files could not be read — earlier prices kept')
        self.assertEqual(len(state['comps']), 3)
        self.assertTrue(state['feed_market'])  # header-only file keeps the last good research


if __name__ == '__main__':
    unittest.main()
