import datetime as dt
import unittest
from unittest.mock import patch

import app


class YardPicklistTest(unittest.TestCase):
 def setUp(self):
  clock=dt.datetime(2026,12,10,11,tzinfo=app.TZ)
  mock=patch.object(app,'now',return_value=clock)
  mock.start(); self.addCleanup(mock.stop)
  self.yard='Pick Your Part Memphis'
  self.settings=app.choose_city(app.DEFAULTS,'memphis')
  self.settings.update(budget=1,max_age=7,max_per_rule=1,minimum_profit=200)
  self.vehicles=[{'yard':self.yard,'vin':f'1GNEC13Z54R{i:06d}','year':2004,'make':'CHEVROLET','model':'TAHOE',
                  'row':str(i//4),'added':'2026-09-01','color':'Black'} for i in range(128)]
  self.state={**app.STATE,'settings':self.settings,'vehicles':self.vehicles,'yard_checks':{},'picks':{},
              'status':{self.yard:{'state':'Full snapshot retrieved','count':128,'last_success':clock.isoformat()}}}

 def view(self):
  d=app.view(self.state)
  return d,next(y for y in d['yard_picklist'] if y['yard']==self.yard)

 def test_whole_yard_ignores_optional_trip_caps(self):
  d,y=self.view()
  self.assertIsNone(d['plan']['best'])
  self.assertEqual(len(y['ids']),128)
  self.assertEqual(y['types'],1)
  self.assertTrue(all(i.endswith('|gm-bose') for i in y['ids']))

 def test_mark_and_undo_donor_older_than_route_limit(self):
  _,y=self.view(); key=y['ids'][0]
  app.record_yard_check(self.state,self.state,{'id':key,'result':'part_gone'})
  self.assertNotIn(key,self.view()[1]['ids'])
  app.record_yard_check(self.state,self.state,{'id':key,'result':'undo'})
  self.assertIn(key,self.view()[1]['ids'])

 def test_small_margin_requires_two_distinct_recent_sales_and_sort_is_gross(self):
  seed={'yard':self.yard,'research_snapshot':False,'local_only':False,'yard_checked':False,
        'picked':'','fit':'','price_known':True,'cost':25,'score':1}
  def row(id,margin,values):
   comps=[{'status':'displayed','sold_date':'2026-11-15','price':value,
            'url':f'https://www.ebay.com/itm/{number}'} for number,value in values]
   return {**seed,'id':id,'rule_id':id,'profit':margin,'comps':comps}
  low_one=row('x',10,[(123456789012,50),(123456789012,50)])
  low_two=row('y',10,[(123456789013,70),(123456789014,70)])
  higher_net=row('z',40,[(123456789015,60)])
  negative=row('loss',-2,[(123456789016,55)])
  offer=row('offer',100,[(123456789017,200)])
  offer['comps'][0]['status']='offer_unknown'
  result=app.yard_picklist(self.settings,[low_one,low_two,higher_net,negative,offer],self.state['status'])
  y=next(y for y in result if y['yard']==self.yard)
  self.assertEqual(y['ids'],['y','z'])
  self.assertEqual(y['thin_sales'],1)

if __name__=='__main__':unittest.main()
