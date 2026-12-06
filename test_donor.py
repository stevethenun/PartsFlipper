import datetime as dt
import json
import unittest
from unittest.mock import patch

import app
import donor

class DonorTest(unittest.TestCase):
 def setUp(self):
  self.state={**app.STATE,'vehicles':list(app.STATE['vehicles']),'picks':{},'settings':{**app.DEFAULTS}}
  self.vin='JTJHW31U382044432'
  self.yard='East Bethel'
  self.clock=dt.datetime(2026,12,6,10,tzinfo=app.TZ)
  clock=patch.object(app,'now',lambda:self.clock)
  clock.start();self.addCleanup(clock.stop)

 def test_real_rx_anchor_and_researched_backups(self):
  snap=donor.snapshot(self.state,self.vin,self.yard)
  with patch.object(donor,'decode',return_value={'make':'LEXUS','model':'RX','year':'2008','trim':'400h','partial':False}):
   r=donor.report(snap,'rx400h-abs-48060')
  self.assertEqual(r['anchor']['rule_id'],'rx400h-abs-48060')
  by_id={o['rule_id']:o for o in r['backups']}
  self.assertNotIn('rx400h-abs-48060',by_id)
  self.assertTrue(all(o['vin']==self.vin and o['yard']==self.yard for o in r['backups']))
  amp=by_id['donor-rx-amp-0e010']
  self.assertEqual(amp['count'],1)
  self.assertEqual(amp['tier'],'check')
  self.assertTrue(amp['known_net'])
  self.assertFalse(amp['eligible'])
  lamp=by_id['donor-rx-afs-48640']
  self.assertEqual(lamp['count'],0)
  self.assertEqual(lamp['additional_sales'][0]['status'],'offer_unknown')
  self.assertFalse(lamp['known_net'])
  motor=by_id['donor-rx-lift-48013']
  self.assertFalse(motor['price_known'])
  self.assertIsNotNone(motor['donor_cap'])

 def test_vin_scope_and_unavailable_decode(self):
  with self.assertRaises(ValueError): donor.snapshot(self.state,'NOT-A-VIN',self.yard)
  with self.assertRaises(LookupError): donor.snapshot(self.state,self.vin,'Rosemount')
  with self.assertRaises(LookupError): donor.snapshot(self.state,self.vin,'Pull-A-Part Memphis')
  snap=donor.snapshot(self.state,self.vin,self.yard)
  with patch.object(donor,'decode',return_value={}):
   r=donor.report(snap,'rx400h-abs-48060')
  self.assertFalse(r['profile'])
  self.assertTrue(r['backups'])
  self.assertFalse(any(o['rule_id'].startswith('donor-') for o in app.opportunities(self.state['settings'],self.state)))

 def test_newer_highlander_does_not_get_the_old_abs_actuator(self):
  v={**next(v for v in self.state['vehicles'] if v['vin']=='JTEEW21A560032227'),'year':2008,'vin':'JTEEW44A282015352','model':'Highlander'}
  with patch.object(donor,'decode',return_value={'make':'TOYOTA','model':'Highlander','year':'2008',
     'electrification':'Strong HEV Hybrid','partial':False}):
   r=donor.report({**self.state,'vehicles':[v]},'rx400h-abs-48060')
  self.assertIsNone(r['anchor'])
  self.assertTrue(any(o['rule_id']=='donor-high08-abs-48320' for o in r['backups']))

 def test_decoder_validates_year_and_caches(self):
  class Response:
   def __enter__(self): return self
   def __exit__(self,*args): pass
   def read(self,_): return json.dumps({'Results':[dict(VIN=self.vin,ModelYear='2008',Make='LEXUS',Model='RX',Trim='400h',ErrorCode='0')]}).encode()
  response=Response(); response.vin=self.vin
  with patch.object(donor,'_CACHE',donor.OrderedDict()),patch.object(donor,'urlopen',return_value=response) as get:
   self.assertEqual(donor.decode(self.vin,2008)['trim'],'400h')
   donor.decode(self.vin,2008);self.assertEqual(get.call_count,1)
   self.assertFalse(donor.decode(self.vin,2007))
