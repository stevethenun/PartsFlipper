import unittest
from datetime import timedelta
import app
import vehicle_first as vf
from donor_equipment import equipment

class ResearchFollowupTests(unittest.TestCase):
    def setUp(self):
        self.state=app.initial()
        self.v={'yard':'East Bethel','row':'206','year':2008,'vin':'JTJHW31U382044432',
                'make':'LEXUS','model':'RX400H','added':app.now().date().isoformat()}
        self.state['vehicles']=[self.v]
        self.state['status']['East Bethel']={'state':'Full snapshot retrieved','last_success':app.now().isoformat()}
        self.state['vehicle_yard_prices']={'East Bethel':{'rows':{'ANTI-LOCK BRAKE PUMP':[37,4]},
                   'date':app.now().date().isoformat(),'url':app.PRICE_URL}}
        self.settings=app.region_settings(self.state['settings'])

    def sale(self, days, price, item):
        return dict(rule_id='rx400h-abs-48060',sold_date=(app.now().date()-timedelta(days=days)).isoformat(),
                    price=price,status='displayed',url=f'https://www.ebay.com/itm/287370561{item}',notes='')

    def pipeline(self, sales):
        self.state['comps']=sales
        return vf.Pipeline(self.state,self.settings,app)

    def part_row(self, sales):
        pipe=self.pipeline(sales)
        return pipe.make(self.v,'rx400h-abs-48060','ABS actuator','Brakes','abs',
            'oem:4451048060',{'base':37,'core':4},'Check on car',False,'44510-48060',
            'research:LEXUS:RX 400H:2006-2008:abs',45,False)

    def test_single_90_independent_of_two_sale_totals_and_default_cutoff(self):
        part=self.part_row([self.sale(90,524.99,137)])
        self.assertEqual(part['single_sale']['gross'],483.99)
        self.assertFalse(part['low_value'])
        self.assertEqual(vf.totals([part]),dict(gross=None,conditional=None,ballpark=None))
        for sales in ([self.sale(91,524.99,137)],[self.sale(10,140.99,137)],
                [self.sale(88,524.99,137),self.sale(85,399.92,138)]):
            self.assertIsNone(self.part_row(sales)['single_sale'])

    def test_exact_cutoff_and_sale_dedupe(self):
        sale=self.sale(30,141,137)
        self.assertEqual(self.part_row([sale,{**sale,'url':sale['url']+'?a=1'}])['single_sale']['gross'],100)

    def test_drive_gate(self):
        variants=[
            ('CHEVROLET','SILVERADO 1500','4WD','Pickup','Gasoline','LT',True),
            ('CHEVROLET','SILVERADO 1500','4x2','Pickup','Gasoline','LT',False),
            ('FORD','F-150','','Pickup','Gasoline','',False),
            ('GMC','SIERRA 1500','4WD','Pickup','Gasoline','DENALI',False),
            ('LEXUS','RX400H','4WD','SUV','Strong HEV','',False),
            ('FORD','BRONCO SPORT','4WD','Sport Utility','Gasoline','',False),
            ('SUBARU','FORESTER','AWD','Sport Utility','Gasoline','',False),
            ('TOYOTA','TACOMA','4WD','Pickup','Gasoline','TRD',True),
        ]
        for make,model,drive,body,fuel,trim,expected in variants:
            with self.subTest(model=model,drive=drive):
                flags=equipment(dict(make=make,model=model,drive=drive,body=body,fuel=fuel,trim=trim,year=2008))
                self.assertEqual(flags['part-time-four-wheel-drive'],expected)
        ranks={r['id']:r['value_rank'] for r in vf.PARTS}
        self.assertLess(ranks['instrument-cluster-hood'],55)
        self.assertGreaterEqual(ranks['instrument-cluster'],55)
