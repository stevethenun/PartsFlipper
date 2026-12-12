"""Personal estimates stay outside every sold-price statistic."""
import copy
import unittest

import app
import phone_estimates
from test_trip_review import TripReviewTest as Base, SILVERADO, YARD


class EstimateTest(Base):
    def est(self, rule, price):
        part = self.parts()[rule]
        target = {k: copy.deepcopy(v) for k, v in self.state.items()}
        phone_estimates.save(target, self.state, {'id': part['id'], 'price': price}, app)
        self.state.update(phone_estimates=target['phone_estimates'])

    def test_estimate_is_shown_but_never_counted(self):
        before = self.pipe().summary()[0]['cars'][0]
        before_parts = self.parts()
        self.est('vf-overhead-console', 150)
        after_parts = self.parts()
        g, b = after_parts['vf-overhead-console'], before_parts['vf-overhead-console']
        self.assertEqual(g['estimate']['price'], 150)
        for k in ('median', 'count', 'gross', 'tier', 'ballpark_median', 'ballpark_count', 'ballpark_gross', 'single_sale', 'last_sale'):
            self.assertEqual(g[k], b[k], k)
        after = self.pipe().summary()[0]['cars'][0]
        for k in ('gross', 'conditional', 'ballpark', 'total', 'total_label', 'sold_parts'):
            self.assertEqual(after[k], before[k], k)

    def test_estimate_does_not_leak_to_other_variants_or_cars(self):
        self.est('quick-gmt800-long-gray', 99)
        parts = self.parts()
        self.assertEqual(parts['quick-gmt800-long-gray']['estimate']['price'], 99)
        self.assertIsNone(parts['quick-gm-short-beige']['estimate'])
        self.assertIsNone(parts['vf-overhead-console']['estimate'])

    def test_clear_and_validation(self):
        self.est('vf-overhead-console', 150)
        self.est('vf-overhead-console', None)
        self.assertIsNone(self.parts()['vf-overhead-console']['estimate'])
        pid = self.parts()['vf-overhead-console']['id']
        for bad in (0, -5, 'abc', True, 1e9):
            with self.assertRaises(ValueError):
                phone_estimates.save({}, self.state, {'id': pid, 'price': bad}, app)
        with self.assertRaises(ValueError):
            phone_estimates.save({}, self.state, {'id': 'x|y|z', 'price': 5}, app)

    def test_estimates_never_enter_sold_files(self):
        self.est('vf-overhead-console', 151.37)
        for key in ('phone_market', 'feed_market', 'vehicle_market', 'phone_market_links'):
            self.assertNotIn('151.37', repr(self.state.get(key, {})))

    def test_checking_left_item_keeps_right_and_other_removable_items(self):
        parts = self.parts()
        app.record_yard_check(self.state, self.state, {'id': parts['vf-left-headlamp']['id'], 'result': 'part_gone'})
        app.record_yard_check(self.state, self.state, {'id': parts['vf-left-side-mirror']['id'], 'result': 'part_gone'})
        after = self.parts()
        self.assertNotIn('vf-left-headlamp', after)
        self.assertNotIn('vf-left-side-mirror', after)
        for kept in ('vf-right-headlamp', 'vf-right-side-mirror', 'vf-left-tail-lamp', 'vf-right-tail-lamp',
                     'vf-headlamp-control-module', 'vf-mirror-adjustment-switch', 'vf-headlight-switch'):
            self.assertIn(kept, after)


if __name__ == '__main__':
    unittest.main()
