
import datetime as dt
import unittest
from unittest.mock import patch
import app


class WalkListTest(unittest.TestCase):
 def test_option_and_unpriced_matches_are_visible_but_not_priced(self):
  yard='East Bethel'
  stamp=dt.datetime(2026,12,11,10,tzinfo=app.TZ)
  settings={**app.choose_city(app.DEFAULTS,'twin_cities'),'allow_estimates':False,'confirmed_only':True,'max_age':7}
  vehicles=[dict(yard=yard,year=2004,make='CHEVROLET',model='TAHOE',
    row=str(200+i),color='Gray',added='2026-10-01',vin=f'1GNEC13Z54R{i:06d}') for i in range(110)]
  st={**app.STATE,'vehicles':vehicles,'settings':settings,'picks':{},'yard_checks':{},'comps':[],
       'sweep_market':{},'status':{yard:{'state':'Full snapshot retrieved','last_success':stamp.isoformat(),'count':110}}}
  with patch.object(app,'now',return_value=stamp):
   view=app.view(st)
   y=view['yard_picklist'][0]
   self.assertEqual(y['ids'],[])
   self.assertEqual(y['walk_vehicles'],110)
   self.assertGreaterEqual(len(y['lead_ids']),110)
   self.assertFalse(any(i.endswith('generic-manual') for i in y['lead_ids']))
   self.assertIsNone(view['plan']['best'])
   key=y['lead_ids'][0]
   app.record_yard_check(st,st,{'id':key,'result':'part_gone'})
   self.assertNotIn(key,app.view(st)['yard_picklist'][0]['lead_ids'])
   app.record_yard_check(st,st,{'id':key,'result':'car_gone'})
   self.assertEqual(app.view(st)['yard_picklist'][0]['walk_vehicles'],109)
   st['status'][yard]['last_success']=(stamp-dt.timedelta(days=3)).isoformat()
   self.assertEqual(app.view(st)['yard_picklist'][0]['walk_vehicles'],0)
