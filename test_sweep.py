import copy, datetime as dt, json, unittest
from unittest.mock import patch
import app
import sweep

DATE=dt.date(2026,12,6)
V={'vin':'JTEEW21A560032227','year':2006,'make':'','model':'Highlander','yard':'East Bethel','row':'206','added':'2026-12-01'}

class SweepTest(unittest.TestCase):
 def test_groups_vins_and_preserves_hybrid(self):
  other={**V,'vin':'JTEHW21A560032228','yard':'Rosemount'}
  unrelated={**V,'vin':'JTEDP21A660032229'}
  stale={**V,'vin':'JTEEW21A560032222','added':'2025-01-01'}
  rules=[r for r in app.RULES if r['id']=='rx400h-abs-48060']
  def match(v,r): return not app.premium.model_match(v,r).startswith('Verify')
  counts,exact,broad=sweep.rollup([V,other,unrelated,stale],rules,[],{}, {},DATE,30,match)
  self.assertEqual(counts['donors'],3)
  self.assertEqual(counts['families'],2)
  self.assertEqual(counts['category_searches'],2*len(sweep.CATEGORIES))
  self.assertTrue(any(j['count']==2 and 'HYBRID' in j['query'] for j in broad))
  self.assertFalse(any('JTEEW' in j['query'] for j in broad))
  self.assertEqual(exact[0]['count'],2)

 def test_rotation_defers_recently_checked_bucket(self):
  _,_,before=sweep.rollup([V],[],[],{}, {},DATE,45,lambda a,b:False)
  before_one=before[0]['id']
  previous={'checked_jobs':{before_one:{'date':DATE.isoformat(),'result':'sold_evidence'}}}
  _,_,after=sweep.rollup([V],[],[],{},previous,DATE,45,lambda a,b:False)
  self.assertNotEqual(after[0]['id'],before_one)
  self.assertEqual(after[-1]['result'],'sold_evidence')

 def test_feed_validation_and_dedupe(self):
  x=json.loads((app.ROOT/'sweep_market_seed.json').read_text())
  variants=x['discoveries'][0]
  sale=variants['sales'][0]
  variants['sales'].append({**sale,'url':sale['url']+'?tracking=1'})
  d=sweep.feed(json.dumps(x),DATE)
  self.assertEqual(len(d['discoveries'][0]['sales']),2)
  self.assertTrue(all(s['url'].startswith('https://www.ebay.com/itm/') for s in d['discoveries'][0]['sales']))
  wrong=copy.deepcopy(x)
  wrong['discoveries'][0]['sales'][0]['url']='https://example.net/itm/358361932965'
  with self.assertRaises(ValueError): sweep.feed(json.dumps(wrong),DATE)
  wrong=copy.deepcopy(x)
  wrong['discoveries'][0]['part_number']='enter model info'
  with self.assertRaises(ValueError): sweep.feed(json.dumps(wrong),DATE)

 def test_no_buy_ceiling_based_on_old_examples(self):
  car={**V,'model':'LEXUS IS250','year':2007,'vin':'JTHBK262875035635'}
  st={**app.STATE,'settings':{**app.DEFAULTS},'vehicles':[car]}
  with patch.object(app,'now',lambda:dt.datetime(2026,12,6,9,tzinfo=app.TZ)):
   data=app.sweep_view(st)
  f=next(r for r in data['findings'] if r['id']=='market-lex-is-nav-53050')
  self.assertEqual(f['matching_donors'],1)
  self.assertEqual(f['market']['repeats'],1)
  self.assertEqual(f['market']['low'],279.99)
  self.assertIsNone(f['matches'][0]['net'])
  self.assertTrue(data['coverage']['category_searches']>=24)

 def test_pyp_five_columns_use_base_and_core_only(self):
  labels=app.MEMPHIS_CATALOGS['Pick Your Part Memphis']['map'].values()
  rows=[f'<tr><td>{k}</td><td>$80.85</td><td>$54.50</td><td>$10.00</td><td>$16.35</td></tr>' for k in set(labels)]
  data=app.parse_memphis_prices('<table>'+''.join(rows)+'</table>','Pick Your Part Memphis')
  self.assertEqual(data['ANTI LOCK BRAKE (ABS UNIT)'],[54.5,10])
