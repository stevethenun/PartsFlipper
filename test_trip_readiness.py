import datetime as dt
import unittest
from unittest.mock import patch
import app

class TripReadinessTest(unittest.TestCase):
 def setUp(self):
  clock=dt.datetime(2026,12,10,11,tzinfo=app.TZ)
  mocked=patch.object(app,'now',return_value=clock)
  mocked.start()
  self.addCleanup(mocked.stop)
  self.s=app.choose_city(app.DEFAULTS,'memphis')
  self.y='Pull-A-Part Memphis'
  self.v={'yard':self.y,'year':2003,'make':'','model':'TAHOE','color':'Gray','row':'109',
          'vin':'1GNEC13Z43R263242','added':'2026-12-05'}
  self.state={**app.STATE,'settings':self.s,'vehicles':[self.v],
              'status':{self.y:{'state':'Full snapshot retrieved','count':1172,'last_success':clock.isoformat()}},
              'yard_checks':{},'picks':{}}

 def test_memphis_donor_survives_unconfirmed_route(self):
  d=app.view(self.state)
  self.assertIsNone(d['plan']['best'])
  r=d['trip_readiness']
  self.assertEqual(r['reason'],'route_settings')
  self.assertIn(self.y+'|'+self.v['vin']+'|gm-bose',r['leads'])
  self.assertTrue(r['yards'][0]['fresh'])
  self.assertEqual(r['yards'][0]['count'],1172)
  self.assertFalse(app.yard_option(self.s,self.y)['verified'])
  self.assertEqual(app.yard_option(self.s,self.y)['admission'],2)

 def test_verified_route_and_tight_budget_are_distinct(self):
  self.s['yard_options']={self.y:{'verified':True,'miles':24}}
  d=app.view(self.state)
  self.assertEqual(d['trip_readiness']['reason'],'ready')
  self.assertGreater(d['plan']['best']['parts'],0)
  self.s['budget']=1
  d=app.view(self.state)
  self.assertEqual(d['trip_readiness']['reason'],'trip_limits')
  self.assertTrue(d['trip_readiness']['leads'])

 def test_stale_and_checked_targets_are_not_resurfaced(self):
  app.record_yard_check(self.state,self.state,{'id':self.y+'|'+self.v['vin']+'|gm-bose','result':'car_gone'})
  self.assertFalse(app.view(self.state)['trip_readiness']['leads'])
  self.state['yard_checks']={}
  self.state['status'][self.y]['state']='Refresh failed — previous data retained'
  d=app.view(self.state)
  self.assertEqual(d['trip_readiness']['reason'],'inventory')
  self.assertFalse(d['trip_readiness']['leads'])

if __name__=='__main__': unittest.main()
