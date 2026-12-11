import datetime as dt
import json
import unittest
from unittest.mock import patch

import app
import sweep
import video_leads


class InventoryFirstTest(unittest.TestCase):
 def setUp(self):
  self.day=dt.date(2026,12,11)
  clock=dt.datetime(2026,12,11,9,tzinfo=app.TZ)
  now=patch.object(app,'now',return_value=clock)
  now.start()
  self.addCleanup(now.stop)
  self.yard='East Bethel'
  self.vehicles=[dict(yard=self.yard,vin=f'1FAFP45X11F{i:06d}',year=2001,
    make='FORD',model='MUSTANG',row=str(i//4),added='2026-09-01',color='Black') for i in range(40)]
  self.settings=app.choose_city(app.DEFAULTS,'twin_cities')
  self.settings.update(budget=1,max_age=7,max_per_rule=1,minimum_profit=200)
  self.state={**app.STATE,'settings':self.settings,'vehicles':self.vehicles,'yard_checks':{},'picks':{},'comps':[],
    'status':{self.yard:{'state':'Full snapshot retrieved','count':40,'last_success':clock.isoformat()}}}
  self.base=dict(make='FORD',model='MUSTANG',year_start=2001,year_end=2001,category='wiper-linkage',
    part='Factory wiper motor',yard_label='WIPER MOTOR',shipping=10,minutes=15,verify='Check exact OEM label.',
    fitment_url='https://example.org/fixture-only',sales=[dict(sold_date='2026-11-28',price=120,
      status='confirmed',url=f'https://www.ebay.com/itm/{i}') for i in (123456789001,123456789002)])

 def setup_data(self,rows,price=[20,5]):
  input={'version':1,'checked':self.day.isoformat(),'discoveries':rows,
    'yard_prices':{self.yard:{self.base['yard_label']:price}}}
  self.state['sweep_market']=sweep.feed(json.dumps(input),self.day)

 def picks(self):
  return app.view(self.state)['yard_picklist'][0]

 def test_many_discovered_targets_in_same_daily_list_and_yard_checks(self):
  # Synthetic regression: different categories across 40 donor rows, not catalog data.
  rows=[{**self.base,'id':f'market-test-{i}','part_number':f'F1Z0-17{i:02d}-A',
    'category':cat,'part':part} for i,(cat,part) in enumerate((
      ('wiper-linkage','Front wiper motor'),('lamps-rear','Tail lamp'),('storage','Cargo cubby')))]
  self.setup_data(rows)
  self.assertEqual(len(self.picks()['ids']),120)
  self.assertEqual(self.picks()['types'],3)
  self.assertIsNone(app.view(self.state)['plan']['best'])
  key=self.picks()['ids'][0]
  app.record_yard_check(self.state,self.state,{'id':key,'result':'part_gone'})
  self.assertEqual(len(self.picks()['ids']),119)
  app.record_yard_check(self.state,self.state,{'id':key,'result':'car_gone'})
  self.assertEqual(len(self.picks()['ids']),117)

 def test_bad_evidence_fitment_and_prices_cannot_create_pulls(self):
  row=dict(self.base,id='market-test-one',part_number='F1Z0-1700-A')
  no_fit={**row,'fitment_url':''}
  self.setup_data([no_fit])
  self.assertEqual(len(self.picks()['ids']),0)
  self.setup_data([{**row,'sales':[row['sales'][0]]*2}])
  self.assertEqual(len(self.picks()['ids']),0)
  self.setup_data([{**row,'make':'CHEVROLET'}])
  self.assertEqual(len(self.picks()['ids']),0)
  self.setup_data([{**row,'part':'Wiper motor pair'}])
  self.assertEqual(len(self.picks()['ids']),0)
  self.assertEqual(len(self.picks()['quote_ids']),40)
  self.setup_data([row],[20,None])
  self.assertEqual(len(self.picks()['quote_ids']),40)

 def test_inventory_budget_and_category_rotation(self):
  jobs=[{'kind':'category','label':f'{cat} · FORD','yards':[y]}
        for y in ('East Bethel','Rosemount') for cat in ('lamps','storage','overhead') for _ in range(10)]
  videos=[{'kind':'video','sources':[{'creator':'A'}]}]*100
  exact=[{'kind':'exact'}]*100
  results=video_leads.budget_jobs(exact,jobs+videos,20,inventory_first=True)
  self.assertEqual(sum(r['kind']=='category' for r in results),12)
  self.assertEqual(sum(r['kind']=='video' for r in results),2)
  generic=[(j['yards'][0],j['label']) for j in results if j['kind']=='category']
  self.assertEqual(len(set(generic[:6])),6)
