import copy
import datetime as dt
import json
import unittest
from unittest.mock import patch

import app
import donor
import hosted


class YardCheckTest(unittest.TestCase):
 def setUp(self):
  clock=dt.datetime(2026,12,6,10,tzinfo=app.TZ)
  mock=patch.object(app,'now',return_value=clock)
  mock.start()
  self.addCleanup(mock.stop)
  self.state=copy.deepcopy(app.STATE)
  self.state['settings']={**app.DEFAULTS}
  self.state['status']={y:{'state':'Full snapshot retrieved','last_success':clock.isoformat()} for y in app.LEGACY_YARDS}
  self.ops=lambda:app.opportunities(self.state['settings'],self.state)
  self.plan_ids=lambda:{o['id'] for route in app.plan(self.state['settings'],self.ops())['alternatives'] for stop in route['stops'] for o in stop['parts']}
  self.target=next(o for o in self.ops() if o['rule_id']=='gm-bose' and o['id'] in self.plan_ids())
  self.key=self.target['id']

 def check(self,result,key=None):
  app.record_yard_check(self.state,self.state,{'id':key or self.key,'result':result})

 def test_found_and_missing_suppress_only_the_exact_part(self):
  for result in ('part_found','part_gone'):
   self.check(result)
   self.assertNotIn(self.key,self.plan_ids())
   self.assertTrue(all(not o['yard_checked'] for o in self.ops() if o['id']!=self.key))
   self.state=json.loads(json.dumps(self.state))
   self.state['settings']['trip_date']='2026-12-07'
   self.assertNotIn(self.key,self.plan_ids())
   self.assertEqual(self.state['yard_checks'][self.key]['result'],result)
   self.check('undo')
   self.assertIn(self.key,self.plan_ids())

 def test_car_gone_excludes_every_rule_at_one_yard_and_undo_keeps_parts(self):
  self.check('part_gone')
  self.check('car_gone')
  car_key=self.target['yard']+'|'+self.target['vin']
  self.assertTrue(all(o['yard_checked'] for o in self.ops() if o['id'].startswith(car_key+'|')))
  self.assertTrue(all(not o['yard_checked'] for o in self.ops() if not o['id'].startswith(car_key+'|')))
  self.assertTrue(all(not key.startswith(car_key+'|') for key in self.plan_ids()))
  with patch.object(donor,'decode',return_value={}):
   report=donor.report(donor.snapshot(self.state,self.target['vin'],self.target['yard']),self.target['rule_id'])
  self.assertEqual(report['backups'],[])
  self.check('undo',car_key)
  self.assertEqual(set(self.state['yard_checks']),{self.key})

 def test_missing_comp_is_not_a_price_and_newest_sale_is_not_forecast(self):
  target=next(o for o in self.ops() if o['id']==self.key)
  self.assertEqual(target['recent_sale']['url'],next(c['url'] for c in target['comps'] if c['status'] in ('confirmed','displayed')))
  self.assertNotEqual(target['recent_sale']['price'],target['sale'])
  self.assertTrue(all(o['recent_sale'] is None for o in self.ops() if not o['count']))

 def test_checks_are_account_specific(self):
  self.check('part_found')
  profile=hosted.new_profile()
  with patch.object(app,'STATE',self.state),patch.object(hosted,'ACCOUNTS',{'friend':{'profile':profile}}):
   self.assertIn(self.key,hosted.merged_state(hosted.OWNER)['yard_checks'])
   self.assertEqual(hosted.merged_state('friend')['yard_checks'],{})

 def test_invalid_targets_do_not_write(self):
  with self.assertRaises(ValueError): self.check('car_gone',self.key+'-unknown')
  with self.assertRaises(ValueError): self.check('unsupported')
  self.assertFalse(self.state.get('yard_checks'))
