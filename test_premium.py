import datetime as dt
from urllib.parse import urlsplit
import unittest
from unittest.mock import patch

import app
import premium

class PremiumTest(unittest.TestCase):
 def setUp(self):
  self.rule=next(r for r in app.RULES if r['id']=='rx400h-abs-48060')
  self.date=dt.datetime(2026,12,6,12,tzinfo=app.TZ)
  self.settings={**app.DEFAULTS,'trip_date':'2026-12-06'}
  self.donor={'yard':'East Bethel','make':'Lexus','model':'RX 400h','year':2007,
     'vin':'JTJHW31U670000001','row':'102','color':'GRAY','added':'2026-12-04'}
  self.fresh={'state':'Full snapshot retrieved','last_success':self.date.isoformat()}
  state=app.initial()
  self.state={**state,'vehicles':[self.donor],'comps':[c for c in app.STATE['comps'] if c['rule_id']==self.rule['id']]}
  self.state['status']['East Bethel']=self.fresh
  fix=patch.object(app,'now',lambda:self.date)
  fix.start();self.addCleanup(fix.stop)

 def test_hybrid_year_guard(self):
  self.assertTrue(premium.model_match(self.donor,self.rule).startswith('Donor'))
  self.assertEqual(premium.model_match({**self.donor,'model':'RX 350'},self.rule),'')
  self.assertEqual(premium.model_match({**self.donor,'model':'Highlander Hybrid','year':2008},self.rule),'')
  self.assertEqual(premium.model_match({**self.donor,'model':'Highlander'},self.rule),'Verify engine or trim by VIN')
  self.assertTrue(premium.model_match({**self.donor,'model':'Highlander Hybrid'},self.rule).startswith('Donor'))
  self.assertEqual(premium.model_match({**self.donor,'model':'Highlander GAS'},self.rule),'')
  decoded={**self.donor,'model':'Highlander','year':2006,'vin':'JTEEW21A560032227'}
  self.assertTrue(premium.model_match(decoded,self.rule).startswith('Hybrid VIN'))
  powerstroke=next(r for r in app.RULES if r['id']=='ford-60-ficm-12b599')
  self.assertEqual(premium.model_match({**self.donor,'model':'F-250 Super Duty diesel','year':2003},powerstroke),'Verify engine or trim by VIN')

 def test_inventory_duplicate_rows_and_conflict(self):
  def tr(vin,row):
   return '<tr>'+''.join(f'<td>{value}</td>' for value in [2007,'Lexus','RX400h','GRAY',row,vin,'12/4/2026'])+'</tr>'
  a='JTJHW31U670000001';b='JTJHW31U670000002';c='JTJHW31U670000003'
  html='<p>Page 1 of 1 · 5 vehicles total</p><table>'+''.join([tr(a,102),tr(a,102),tr(b,107),tr(b,108),tr(c,120)])+'</table>'
  with patch.object(app,'fetch',return_value=html):
   result,skipped=app.scan_yard('East Bethel')
  self.assertEqual([d['vin'] for d in result],[a,c])
  self.assertEqual(skipped,3)

 def test_dedup_hidden_offer_and_price_floor(self):
  comps=self.state['comps']
  self.assertTrue(comps)
  sample=comps[0]
  dup={**sample,'url':'https://www.ebay.com/itm/description/'+premium.listing_key(sample['url'])+'?abc=1'}
  m=premium.market(comps+[dup],32,self.settings,15)
  self.assertEqual((m['repeats'],m['sale'],m['checkout_cap']),(4,318.75,45.19))
  self.assertEqual(premium.listing_key('https://unknown.invalid/itm/188957519075'),'')
  self.assertEqual(premium.listing_key('https://www.ebay.com/p/188957519075'),'')

 def test_priority_needs_current_yard_and_market(self):
  row=next(o for o in app.opportunities(self.settings,self.state) if o.get('premium'))
  self.assertEqual(row['cost'],41.46)
  self.assertTrue(row['priority'])
  self.assertEqual(row['checkout_cap'],45.19)
  self.assertAlmostEqual(row['profit'],150.62,places=2)
  self.assertIsNotNone(app.plan(app.region_settings(self.settings),[row])['best'])
  self.state['status']['East Bethel']={**self.fresh,'last_success':(self.date-dt.timedelta(days=2)).isoformat()}
  row=next(o for o in app.opportunities(self.settings,self.state) if o.get('premium'))
  self.assertEqual(row['hold_reason'],'Inventory needs a fresh check')
  self.assertFalse(row['eligible'])

 def test_day_market_separates_route_budget_and_research(self):
  car={**self.donor,'model':'LEXUS IS250','year':2007,'vin':'JTHBK262875035635'}
  state={**self.state,'vehicles':[self.donor,car],'settings':{**self.settings,'budget':0},
         'sweep_market':app.sweep.feed((app.ROOT/'sweep_market_seed.json').read_text(),self.date.date())}
  day=app.view(state)['day_market']
  self.assertEqual((day['eligible'],day['route_picks']),(1,0))
  self.assertTrue(day['highlights'][0].endswith(self.rule['id']))
  lead=next(x for x in day['discoveries'] if x['part_number']=='86111-53050')
  self.assertEqual(lead['market']['repeats'],1)
  self.assertIsNone(lead['matches'][0]['net'])
  mem=app.view({**state,'settings':{**state['settings'],'trip_city':'memphis'}})['day_market']
  self.assertFalse(mem['highlights'] or mem['discoveries'])
  self.assertEqual({x['yard'] for x in mem['yards']},set(app.MEMPHIS_YARDS))

 def test_release_refresh_is_once_and_preserves_monitor_setting(self):
  import copy
  state=copy.deepcopy(app.STATE)
  state['settings']['monitor']=False
  with patch.object(app,'STATE',state),patch.object(app,'save'),patch.object(app,'log'), \
       patch.object(app,'scan_yard',return_value=([self.donor],0)) as scan, \
       patch.object(app,'fetch',return_value=''),patch.object(app,'request_comp_refresh'),patch.object(app,'request_vehicle_profiles'):
   app.refresh(['East Bethel'],release_key='test-once')
   app.refresh(['East Bethel'],release_key='test-once')
  scan.assert_called_once_with('East Bethel')
  self.assertFalse(state['settings']['monitor'])
  self.assertEqual(state['status']['East Bethel']['count'],1)

 def test_quick_has_separate_groups_and_age_limits(self):
  rows={r['id']:r for r in app.premium_watchlist(self.settings,app.STATE,self.date.date())}
  self.assertEqual(rows['quick-gmt800-long-gray']['market']['repeats'],2)
  self.assertEqual(rows['quick-gm-short-beige']['market']['repeats'],1)
  self.assertEqual(rows['quick-gmt800-long-gray']['market']['low'],100)
  self.assertEqual(rows['quick-gm-short-beige']['market']['high'],54.95)
  self.assertIsNone(rows['quick-odyssey-sunroof']['market'])
  self.assertTrue(rows['quick-odyssey-sunroof']['latest_samples'])
  self.assertEqual(len([r for r in rows.values() if r.get('quick')]),17)

 def test_no_part_number_data_is_never_a_premium_route(self):
  self.state['comps']=[]
  row=next(o for o in app.opportunities(self.settings,self.state) if o.get('premium'))
  self.assertIsNone(row['checkout_cap'])
  self.assertFalse(row['eligible'])
  self.assertFalse(row['market_verified'])
  self.assertEqual(len([r for r in app.view(self.state)['premium_watchlist'] if not r.get('quick')]),11)
