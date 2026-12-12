from datetime import timedelta
import unittest

import app
import phone_sales
import research_list
from vehicle_first import Pipeline


class ResearchListTest(unittest.TestCase):
    def setUp(self):
        self.state=app.initial()
        self.state.update(vehicles=[
            {'yard':y,'vin':vin,'year':2004,'make':'CHEVROLET','model':'SILVERADO 1500 PICKUP',
             'row':'10','added':app.now().date().isoformat()}
            for y,vin in [('East Bethel','1GCEK19T44E325035'),('Rosemount','1GCEK19T44E325036'),
                          ('Rosemount','1GCEK19T44E325036')]],
            comps=[],phone_market={},phone_market_links={})
        self.state['settings']=app.choose_city(self.state['settings'],'twin_cities')
        self.state['status']={y:{'state':'Full snapshot retrieved','last_success':app.now().isoformat()}
                              for y in ('Rosemount','East Bethel')}

    def page(self,**options):
        return research_list.page(Pipeline(self.state,app.region_settings(self.state['settings']),app),
                                  {k:[str(v)] for k,v in options.items()})

    def sale(self,price,days,n,status='confirmed'):
        return {'price':price,'status':status,'sold_date':(app.now().date()-timedelta(days=days)).isoformat(),
                'url':'https://www.ebay.com/itm/12345678900'+str(n)}

    def test_ballpark_pagination_dedupe_and_submit(self):
        a=self.page(limit=1)
        b=self.page(limit=1,ballpark_offset=a['ballpark_next_offset'])
        r=a['ballpark'][0]
        self.assertEqual(r['donor_count'],2)
        self.assertIn('LH_Sold=1',r['sold_url'])
        self.assertNotEqual(r['family_key'],b['ballpark'][0]['family_key'])
        self.assertEqual(phone_sales.save(self.state,self.state,{'id':r['id'],'mode':'ballpark',
            'sales':[self.sale(100,1,1),self.sale(110,3,2)]},app),2)
        self.assertNotIn(r['family_key'],[x['family_key'] for x in self.page(limit=50)['ballpark']])

    def test_prior_rank_and_checks(self):
        r=next(p for p in app.vehicle_detail(self.state,'East Bethel','1GCEK19T44E325035')['parts']
                 if p['rule_id']=='vf-alternator')
        self.state.update(phone_market_links={r['scope_key']:['oem:10464405','oem:10464406']},
                          phone_market={'oem:10464405':{'sales':[self.sale(100,100,1),self.sale(900,-1,2),
                              self.sale(800,100,3,'offer_unknown')]},'oem:10464406':{'sales':[self.sale(140,100,4)]}})
        self.state['yard_checks']={'East Bethel|1GCEK19T44E325035':{}}
        rows=[x for x in self.page(limit=50,section='exact')['exact'] if x['family_key'] in ('oem:10464405','oem:10464406')]
        self.assertEqual([(x['best_price'],x['donor_count'],x['yard']) for x in rows],
                         [(140,1,'Rosemount'),(100,1,'Rosemount')])
        for options in ({'limit':51},{'exact_offset':-1},{'section':'nonsense'}):
            with self.assertRaises(ValueError):
                self.page(**options)

    def test_hosted_endpoint_requires_session_and_uses_merged_state(self):
        import http.client
        import json
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from unittest.mock import patch
        import hosted
        with ThreadingHTTPServer(('127.0.0.1',0),hosted.Hosted) as server:
            t=Thread(target=server.serve_forever,daemon=True)
            t.start()
            def fetch():
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                try:
                    conn.request('GET','/api/vehicle-research?limit=1')
                    r=conn.getresponse()
                    return r.status,json.loads(r.read())
                finally:
                    conn.close()
            try:
                with patch.object(hosted.Hosted,'authenticated',return_value=False):
                    self.assertEqual(fetch()[0],401)
                with patch.object(hosted.Hosted,'authenticated',return_value=True), \
                     patch.object(hosted.Hosted,'user',return_value={'username':'test'}), \
                     patch.object(hosted,'merged_state',return_value=self.state), \
                     patch.object(app,'urlopen',side_effect=AssertionError('External network is not allowed')):
                    status,body=fetch()
                    self.assertEqual(status,200)
                    self.assertEqual(len(body['ballpark']),1)
                    self.assertEqual(body['ballpark'][0]['donor_count'],2)
            finally:
                server.shutdown()
                t.join()
