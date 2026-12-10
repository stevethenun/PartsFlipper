import datetime as dt
import unittest
from unittest.mock import patch

import app
import donor
import hosted

class TexarkanaTest(unittest.TestCase):
 def setUp(self):
  self.clock=dt.datetime(2026,12,10,12,tzinfo=app.TZ)
  clock=patch.object(app,'now',return_value=self.clock)
  clock.start(); self.addCleanup(clock.stop)
  self.y='Pickers Texarkana'
  self.u='UAPI Texarkana'
  self.s=app.choose_city(app.DEFAULTS,'texarkana')
  self.flags={x:{'state':'Full snapshot retrieved','count':3,'last_success':self.clock.isoformat()} for x in (self.y,self.u)}

 def html(self,rows,page=1,pages=1,total=None):
  table=''.join('<tr>'+''.join('<td>'+x+'</td>' for x in r)+'</tr>' for r in rows)
  return '<table>'+table+'</table><p>Page '+str(page)+' of '+str(pages)+' · '+str(len(rows) if total is None else total)+' vehicles total</p>'

 def test_city_from_magnolia_and_profiles_stay_separate(self):
  current=app.region_settings(app.DEFAULTS); current['origin']='Home test'
  dest=app.choose_city(current,'texarkana')
  self.assertEqual(dest['origin'],'Magnolia, Arkansas, USA')
  self.assertEqual(dest['selected_yards'],[self.y,self.u])
  self.assertEqual(dest['home_state'],'AR')
  self.assertEqual(app.choose_city(dest,'twin_cities')['origin'],'Home test')
  friend=app.choose_city(hosted.new_profile()['settings'],'texarkana')
  self.assertEqual(friend['selected_yards'],[self.y,self.u])
  self.assertTrue(set(dest['selected_yards'])<=hosted.subscriptions())

 def test_no_published_vin_paginates_and_can_be_marked_without_a_fake_vin(self):
  a=['2005','Chevrolet','Tahoe','Red','12','—','12/1/2026']
  b=['2005','Chevrolet','Tahoe','Blue','13','—','12/1/2026']
  with patch.object(app,'fetch',side_effect=[self.html([a],1,2,2),self.html([b],2,2,2)]),patch.object(app.time,'sleep'):
   rows,omit=app.scan_yard(self.y)
  self.assertEqual((len(rows),omit),(2,0))
  self.assertTrue(all(v['vin']=='' for v in rows))
  self.assertNotEqual(app.vehicle_key(rows[0]),app.vehicle_key(rows[1]))
  self.assertEqual(app.parse_inventory(self.html([a]),'East Bethel')[0],[])
  st={**app.STATE,'settings':self.s,'vehicles':rows,'status':self.flags,'picks':{},'yard_checks':{}}
  snap=app.view(st)
  y=snap['yard_picklist'][0]
  self.assertTrue(y['ids'])
  target=y['ids'][0]
  ref=target.split('|')[1]
  with patch.object(donor,'decode') as dec:
   report=donor.report(donor.snapshot(st,ref,self.y),'gm-bose')
   dec.assert_not_called()
  self.assertEqual(app.vehicle_key(report['vehicle']),ref)
  self.assertEqual(report['vehicle']['vin'],'')
  app.record_yard_check(st,st,{'id':target,'result':'car_gone'})
  self.assertFalse(any(x.startswith(self.y+'|'+ref+'|') for x in app.view(st)['yard_picklist'][0]['ids']))

 def test_catalog_uses_unsubscribed_uapi_price_and_no_optional_warranty(self):
  for y in (self.y,self.u):
   spec=app.LOCAL_CATALOGS[y]
   if y==self.y:
    rows=[[label,f'${base:.2f}','$19.20','$99.00','Each',f'${core:.2f}'] for label,(base,core) in spec['rows'].items()]
   else:
    rows=[[label,'$2.00',f'${base:.2f}',f'${core:.2f}'] for label,(base,core) in spec['rows'].items()]
   self.assertEqual(app.parse_memphis_prices(self.html(rows),y),spec['rows'])
  row=['2006','Toyota','SEQUOI','—','3','—','12/1/2026']
  vs=app.parse_inventory(self.html([row]),self.u)[0]
  st={**app.STATE,'settings':self.s,'vehicles':vs,'status':self.flags}
  opp=next(o for o in app.opportunities(self.s,st) if o['rule_id']=='seq-tail-left-0c050')
  self.assertTrue(opp['catalog_price']['tax_included'])
  self.assertEqual(opp['landed'],25)

 def test_uapi_closed_sunday_even_if_route_settings_were_verified(self):
  self.s['trip_date']='2026-12-13'
  self.s['yard_options']={self.u:{'verified':True,'miles':55}}
  self.assertFalse(app.plan(self.s,[])['best'])
  # Even a profitable eligible UAPI target cannot be routed on Sunday.
  row=['2006','Toyota','SEQUOI','—','3','—','12/1/2026']
  vs=app.parse_inventory(self.html([row]),self.u)[0]
  st={**app.STATE,'settings':self.s,'vehicles':vs,'status':self.flags}
  ops=app.opportunities(self.s,st)
  self.assertTrue(any(o['eligible'] for o in ops))
  self.assertFalse(app.plan(self.s,ops)['best'])

if __name__=='__main__':unittest.main()
