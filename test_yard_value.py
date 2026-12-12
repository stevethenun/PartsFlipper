import unittest
from datetime import timedelta
from unittest.mock import patch
from copy import deepcopy

import app
import model_generations as generations
import phone_sales
import vehicle_first as vf
import vehicle_research as vr

class YardValueTest(unittest.TestCase):
    def setUp(self):
        self.state=app.initial()
        self.day=app.now().date()
        a={'yard':'East Bethel','row':'10','year':2004,'vin':'1GCEK19T44E325035','make':'CHEVROLET',
                'model':'SILVERADO 1500 PICKUP','color':'White','added':self.day.isoformat()}
        self.el=a
        self.rose={**a,'yard':'Rosemount','vin':'1GCEK19T44E325036','year':2005,'row':'30'}
        self.state['vehicles']=[self.el,self.rose]
        for y in (a['yard'],self.rose['yard']):
            self.state['status'][y]={'state':'Full snapshot retrieved','last_success':app.now().isoformat()}
        self.state['vehicle_yard_prices']={y:{'rows':{'CONSOLE (ANY)':[30,0],'ALTERNATOR':[40,5]},
            'date':self.day.isoformat(),'url':app.PRICE_URL} for y in app.LEGACY_YARDS}
        self.state['comps']=[]
    def pipe(self):
        return vf.Pipeline(self.state,app.region_settings(self.state['settings']),app)
    def sales(self,price=100):
        return [{'price':price+2*i,'sold_date':(self.day-timedelta(days=i+1)).isoformat(),
                 'url':f'https://www.ebay.com/itm/98765432100{i}'} for i in range(2)]
    def candidate(self,v,pid):
        return next(p for p in self.pipe().donor(v['yard'],v['vin'])['parts'] if p['rule_id']==pid)
    def test_generational_ballpark_never_verified_and_crossyard(self):
        row=self.candidate(self.el,'vf-alternator')
        phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'ballpark','sales':self.sales()},app)
        other=self.candidate(self.rose,'vf-alternator')
        self.assertEqual((other['ballpark_median'],other['ballpark_gross'],other['gross']),(101,56,None))
        for yard in self.pipe().summary():
            self.assertEqual(yard['cars'][0]['total_label'],'Ballpark only')
            self.assertIsNone(yard['cars'][0]['gross'])
    def test_exact_from_phone_yields_conditional_amount_in_both_yards(self):
        row=self.candidate(self.el,'vf-alternator')
        phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'exact','part_number':'10464405','sales':self.sales()},app)
        other=self.candidate(self.rose,'vf-alternator')
        self.assertEqual((other['median'],other['gross'],other['tier']),(101,56,'inspect'))
        for yard in self.pipe().summary():
            self.assertEqual((yard['cars'][0]['total'],yard['cars'][0]['total_label']),(56,'If confirmed'))
    def test_inspected_exact_oem_is_verified_only_on_that_donor(self):
        row=self.candidate(self.el,'vf-alternator')
        phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'exact','part_number':'10464405',
           'on_donor':True,'sales':self.sales()},app)
        first,second=self.pipe().summary()
        self.assertEqual(first['cars'][0]['total_label'],'Verified gross')
        self.assertEqual(second['cars'][0]['total_label'],'If confirmed')
    def test_checked_price_entry_validates_distinct_and_matching_sku(self):
        row=self.candidate(self.el,'vf-alternator')
        bad=self.sales(); bad[1]['url']=bad[0]['url']+'?campaign=duplicate'
        with self.assertRaisesRegex(ValueError,'different'):
            phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'ballpark','sales':bad},app)
        with self.assertRaises(ValueError):
            phone_sales.save(self.state,self.state,{'id':'Other Yard|'+self.el['vin']+'|vf-alternator','mode':'ballpark','sales':self.sales()},app)
        with self.assertRaises(ValueError):
            phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'exact','part_number':'part no digits','sales':self.sales()},app)
    def test_exact_sku_reaches_reviewed_rule_without_generation_guess(self):
        v={**self.el,'year':1995,'model':'F-150','make':'FORD','vin':'1FTEX14N6SKA47747'}
        self.state['vehicles']=[v]
        self.state['vehicle_yard_prices'][v['yard']]['rows']['CUP HOLDER']=[5,0]
        row=self.candidate(v,'obs-cup')
        phone_sales.save(self.state,self.state,{'id':row['id'],'mode':'exact','part_number':'F50Z-1504822','sales':self.sales()},app)
        card=self.pipe().summary()[0]['cars'][0]
        self.assertEqual(card['gross'],96)
        self.assertEqual(card['total_label'],'Verified gross')
    def test_full_hybrid_and_fwd_filter(self):
        for make,model in [('TOYOTA','PRIUS'),('LEXUS','RX 400H')]:
            v={**self.el,'year':2008,'make':make,'model':model,'drive':'Front-Wheel Drive','fuel':'Gasoline Strong HEV'}
            keys={p['id'] for p in vf.PARTS if vf.present(p,v)}
            self.assertTrue({'alternator','starter-motor','power-steering-pump','vacuum-pump','a-c-compressor',
                             'distributor','rear-differential-cover','turbocharger','supercharger','intercooler'}.isdisjoint(keys))
        v={**self.el,'drive':'4x2'}
        self.assertFalse(vf.present({'requires':'driven-rear'},v))
        v.update(drive='4WD',engine='V8 Turbocharged')
        self.assertTrue(vf.present({'requires':'driven-rear'},v))
        self.assertTrue(vf.present({'requires':'turbo'},v))
    def test_headlamps_and_switch_are_not_duplicated(self):
        rows=self.pipe().donor(self.el['yard'],self.el['vin'])['parts']
        for slot in ('headlamp-left','headlamp-right','driver-master-window-switch'):
            self.assertEqual(sum(p['slot']==slot for p in rows),1,slot)
    def test_dated_memphis_price_is_explicitly_reference(self):
        state=deepcopy(self.state)
        state['settings']=app.choose_city(state['settings'],'memphis')
        pipe=vf.Pipeline(state,app.region_settings(state['settings']),app)
        cost=pipe.cost('Pick Your Part Memphis',{'Pick Your Part Memphis':'ANTI LOCK BRAKE (ABS UNIT)'})
        self.assertEqual((cost['base'],cost['core'],cost['date'],cost['reference']),(54.5,10,'2026-12-06',True))
    def test_summary_does_not_materialize_catalog_without_evidence(self):
        with patch.object(vf.Pipeline,'generic',side_effect=AssertionError('expanded a generic row')):
            cards=self.pipe().summary()
        self.assertTrue(all(y['cars'][0]['parts']>0 for y in cards))
    def test_older_verified_sold_price_ranks_lookup_first(self):
        self.state['vehicles'].append({**self.el,'vin':'JTJHW31U382044432','year':2008,'make':'LEXUS','model':'RX400H'})
        older=(self.day-timedelta(days=110)).isoformat()
        self.state['comps']=[{'rule_id':'rx400h-abs-48060','sold_date':older,'price':499,
             'url':'https://www.ebay.com/itm/321654000111','status':'displayed','notes':''},
           {'rule_id':'gm-switch','sold_date':older,'price':50,
             'url':'https://www.ebay.com/itm/321654000112','status':'displayed','notes':''}]
        out=vr.queue(self.pipe(),{},self.day)
        best=out['sold_lookup_jobs'][0]
        self.assertEqual((best['family_key'],best['prior_sale_max']),('oem:4451048060',499))
if __name__=='__main__': unittest.main()
