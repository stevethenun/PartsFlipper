import unittest, datetime as dt
from unittest.mock import patch
import app

class FlipperTest(unittest.TestCase):
 def test_inventory(self):
  html='<p>100 of 188 vehicles</p><table><tr><td>2004</td><td>—</td><td>YUKON XL 1500</td><td>WHITE</td><td>208</td><td>3GKFK16Z74G224629</td><td>12/3/2026</td></tr></table><p>Page 1 of 2 · 188 vehicles total</p>'
  rows,pages,total=app.parse_inventory(html,'East Bethel'); self.assertEqual((pages,total),(2,188)); self.assertEqual(rows[0]['added'],'2026-12-03'); self.assertEqual(rows[0]['row'],'208')
  with patch.object(app,'fetch',return_value=html), patch.object(app.time,'sleep'):
   with self.assertRaisesRegex(ValueError,'unexpected page'): app.scan_yard('East Bethel')
 def test_prices(self):
  html='<ul>'+''.join(f'<li>{k} <span>${v:.2f}</span></li>' for k,v in [('AMPLIFIER/EQUALIZER',18),('CUP HOLDER',7.39),('HEADLAMP HID',54.56),('TAILLIGHT',28.85),('OWNER MANUAL',2.78),('CLOCK',8.86)])+'</ul>'
  d=app.parse_prices(html); self.assertEqual(d['AMPLIFIER/EQUALIZER'],18); self.assertEqual(d['HEADLAMP HID'],54.56)
 def test_profit_and_route(self):
  s={**app.DEFAULTS,'trip_date':'2026-12-06'}
  snapshot={'state':'Full snapshot retrieved','last_success':app.now().isoformat()}
  st={**app.STATE,'status':{y:snapshot for y in app.LEGACY_YARDS}}
  ops=app.opportunities(s,st)
  self.assertTrue(ops)
  amp=next(o for o in ops if o['rule_id']=='gm-bose'); self.assertEqual(amp['evidence'],'Displayed sale'); self.assertEqual(amp['count'],2)
  self.assertAlmostEqual(amp['profit'],amp['sale']-amp['landed']-amp['shipping']-amp['fees']-amp['reserve'],places=2)
  hid=next(o for o in ops if o['rule_id']=='srx-hid'); self.assertEqual(hid['evidence'],'Estimate only'); self.assertEqual(hid['count'],0)
  routes=app.plan(s,ops)['alternatives']; self.assertTrue(routes)
  for p in routes:
   self.assertLessEqual(p['cost'],s['budget']); self.assertLessEqual(p['return'],s['end']); self.assertTrue(all(t['arrive']<=s['last_entry'] and t['depart']<=s['close'] for t in p['stops']))
   self.assertEqual(p['parts'],sum(len(t['parts']) for t in p['stops']))
  self.assertEqual(app.opportunities({**s,'confirmed_only':True}),[])
  self.assertIsNone(app.plan({**s,'budget':0},ops)['best'])
  stale=app.opportunities(s,{**st,'status':{}})
  self.assertFalse(any(o['eligible'] for o in stale))
 def test_comp_validation(self):
  r={'rule_id':'gm-bose','sold_date':'2026-09-01','price':'89.00','url':'https://www.ebay.com/itm/1','status':'confirmed'}
  self.assertEqual(app.normalize_comp(r)['price'],89)
  with self.assertRaises(ValueError): app.normalize_comp({**r,'price':'nan'})
  with self.assertRaises(ValueError): app.normalize_comp({**r,'status':'asking'})
if __name__=='__main__': unittest.main()
