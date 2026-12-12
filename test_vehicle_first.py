import copy
import datetime as dt
import unittest
from unittest.mock import patch

import app
import vehicle_first as vf
import vehicle_research as vr

class VehicleFirstTest(unittest.TestCase):
    def setUp(self):
        self.yard='East Bethel'
        self.v={'yard':self.yard,'year':1995,'make':'Ford','model':'F-150','color':'Blue',
                'row':'209','vin':'1FTEX14N6SKA47747','added':'2026-12-08','source':'fixture'}
        self.clock=dt.datetime(2026,12,11,20,tzinfo=app.TZ)
        self.patch=patch.object(app,'now',lambda:self.clock)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.state={'vehicles':[self.v], 'status':{self.yard:{'state':'Full snapshot retrieved','last_success':self.clock.isoformat()}},
                    'settings':app.DEFAULTS.copy(),'vehicle_yard_prices':{self.yard:{'rows':{'CUP HOLDER':[8,3]},'date':'2026-12-11','url':app.PRICE_URL}},
                    'comps':[self.comp('111111111111',40,'2026-11-26'),self.comp('222222222222',80,'2026-10-18'),
                             self.comp('111111111111',40,'2026-11-26'),
                             self.comp('333333333333',150,'2026-09-26'),
                             self.comp('444444444444',200,'2026-12-09','offer_unknown'),
                             self.comp('555555555555',500,'2026-12-12')],
                    'picks':{},'prices':{},'yard_checks':{}}
    def comp(self,num,price,day,status='displayed'):
        return {'rule_id':'obs-cup','sold_date':day,'price':price,'url':'https://www.ebay.com/itm/'+num,'status':status,'notes':''}
    def pipe(self):
        return vf.Pipeline(self.state,app.region_settings(self.state['settings']),app)
    def donor(self):
        return self.pipe().donor(self.yard,self.v['vin'])
    def test_no_rule_has_filtered_candidates_and_no_manual_filler(self):
        self.state['vehicles'][0]['model']='Corolla'
        parts=self.donor()['parts']
        self.assertGreaterEqual(len(vf.PARTS),100)
        self.assertGreater(len(parts),0)
        self.assertLess(len(parts),len(vf.PARTS))
        self.assertTrue(all(p['gross'] is None for p in parts))
        self.assertFalse(any(p['rule_id']=='generic-manual' for p in parts))
    def test_median_distinct_window_and_core(self):
        self.state['settings']['sold_days']=60
        found=next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')
        self.assertEqual((found['count'],found['median'],found['price'],found['gross'],found['tier']),(2,60,11,49,'priced'))
        self.assertEqual(self.pipe().summary()[0]['cars'][0]['gross'],49)
        self.state['settings']['sold_days']=90
        self.assertEqual(next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')['median'],80)
    def test_default_window_is_90_days(self):
        self.state['settings']=app.DEFAULTS.copy()
        found=next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')
        # Sales from Nov 26, Oct 18 and Sep 26 all count; the offer-unknown and future sales don't.
        self.assertEqual((found['count'],found['median'],found['gross']),(3,80,69))
        self.assertEqual(self.pipe().window,90)
    def test_several_sales_outside_60_days_still_show_by_default(self):
        # Like the RX 400h actuator: several sales 61-90 days old and none newer.
        self.state['comps']=[self.comp('611111111111',420,'2026-09-20'),self.comp('622222222222',480,'2026-10-01')]
        self.state['settings']=app.DEFAULTS.copy()
        found=next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')
        self.assertEqual((found['count'],found['median']),(2,450))
        self.assertIsNotNone(found['gross'])
    def test_older_sale_shown_but_not_counted(self):
        self.state['comps']=[self.comp('711111111111',95,'2026-06-01'),self.comp('722222222222',120,'2026-07-15')]
        found=next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')
        self.assertIsNone(found['median'])
        self.assertIsNone(found['gross'])
        self.assertEqual((found['last_sale']['price'],found['last_sale']['sold_date'],found['last_sale']['count']),(120,'2026-07-15',2))
        self.assertIsNone(self.pipe().summary()[0]['cars'][0]['total'])
    def test_part_links_use_short_searches(self):
        parts=self.donor()['parts']
        from urllib.parse import urlsplit,parse_qs
        searches={p['rule_id']:parse_qs(urlsplit(p['sold_url']).query)['_nkw'][0] for p in parts}
        self.assertEqual(searches['vf-alternator'],'F150 alternator')
        self.assertEqual(searches['obs-cup'],'F150 cup holder')
        for text in searches.values():
            self.assertNotRegex(text,r'(?i)\b(oem|used)\b|\b(19|20)\d\d\b')
            self.assertLessEqual(len([w for w in text.split() if not w.startswith('-')]),6)
    def test_absent_local_price_never_adds_profit(self):
        self.state['vehicle_yard_prices']={}
        self.assertEqual(next(x for x in self.donor()['parts'] if x['rule_id']=='obs-cup')['tier'],'quote')
        self.assertIsNone(self.pipe().summary()[0]['cars'][0]['gross'])
    def test_assembly_total_does_not_double_count(self):
        part={'count':2,'gross':30,'tier':'priced','slot':'test-radio','checked':False,'family_key':'a'}
        total=vf.totals([part,{**part,'gross':40,'family_key':'b'},{**part,'tier':'inspect','gross':100,'family_key':'c'}])
        self.assertEqual((total['gross'],total['conditional']),(40,None))
    def test_checked_status_and_undo(self):
        candidate=next(p for p in self.donor()['parts'] if p['rule_id']=='vf-alternator')
        for result in ('part_found','part_gone','car_gone'):
            app.record_yard_check(self.state,self.state,{'id':candidate['id'],'result':result})
            rows=self.donor()['parts']
            self.assertNotIn(candidate['id'],[p['id'] for p in rows])
            if result=='car_gone':
                self.assertFalse(self.pipe().summary()[0]['cars'])
            checked=next(iter(self.state['yard_checks']))
            app.record_yard_check(self.state,self.state,{'result':'undo','id':checked})
            self.assertIn(candidate['id'],[p['id'] for p in self.donor()['parts']])
    def test_crossyard_conflict_held_once(self):
        other='Rosemount'
        self.state['status'][other]=copy.deepcopy(self.state['status'][self.yard])
        self.state['vehicles'].append({**self.v,'yard':other})
        yards=self.pipe().summary()
        self.assertEqual(sum(len(y['ambiguous']) for y in yards),1)
        self.assertFalse(any(y['cars'] for y in yards))
        self.state['vehicles'][1]['official_listing_verified']=True
        self.assertEqual(len(self.pipe().summary()[1]['cars']),1)
    def test_no_vin_uses_stock_if_published(self):
        a={**self.v,'vin':'','stock_id':'S12'}
        b={**a,'row':'500'}
        self.assertEqual(app.vehicle_key(a),app.vehicle_key(b))
        self.assertNotEqual(app.vehicle_key(a),app.vehicle_key({**b,'yard':'Rosemount'}))
    def test_queue_budget_cooldown_and_grouping(self):
        p=self.pipe()
        self.state['vehicles'].append({**self.v,'vin':'1FTEX14N6SKA47748'})
        p=self.pipe()
        q=vr.queue(p,{},self.clock.date(),100)
        jobs=[j for j in q['sold_lookup_jobs'] if j['family_key']=='rule:obs-cup']
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['donors'],2)
        store={}; today=self.clock.date()
        for i in range(3):
            d=today+dt.timedelta(days=i*30)
            vr.reserve(store,'rule:obs-cup',d)
            vr.record(store,'rule:obs-cup',[],d)
        self.assertFalse(vr.eligible(store['checks']['rule:obs-cup'],today+dt.timedelta(days=90)))
        self.assertTrue(vr.eligible(store['checks']['rule:obs-cup'],today+dt.timedelta(days=120)))
        with self.assertRaises(ValueError):vr.reserve(store,'research:lead',today)
        self.assertEqual(vr.remaining({'attempts':[today.isoformat()]*100},today,500),0)
    def test_vpic_filters_known_impossibilities(self):
        v={**self.v,'year':2023,'make':'Nissan','model':'LEAF'}
        v=vf.profile_row(v,{'year':'2023','make':'Nissan','model':'LEAF','fuel':'Electric','body':'Hatchback','drive':'FWD','partial':False})
        parts={p['id'] for p in vf.PARTS if vf.present(p,v)}
        self.assertNotIn('alternator',parts)
        self.assertNotIn('tailgate-shell',parts)
        self.assertIn('ev-charge-port-door-body-panel-only',parts)
    def test_description_is_not_an_oem_number(self):
        self.assertEqual(vf.market_key({'id':'variant','part_numbers':['beige short map light console']}),'rule:variant')
        self.assertEqual(vf.market_key({'id':'variant','part_numbers':['44510-48060']}),'oem:4451048060')
    def test_mn_price_parser_dedups_conflicts_and_preserves_core(self):
        def row(name,price,core=''):
            return f'<li class="elementor-price-list-item"><span class="elementor-price-list-title">{name}</span><span class="elementor-price-list-price">${price}</span>{core}</li>'
        html=''.join(row(str(i),'7.00') for i in range(6))
        html+=row('ABS PUMP','38.46','Core Price: $3.00')+row('Other','4.00')+row('Other','6.00')
        values=vf.read_mn_prices(html)
        self.assertEqual(values['ABS PUMP'],[38.46,3.0])
        self.assertNotIn('OTHER',values)
