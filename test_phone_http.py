import http.client
import json
import threading
import unittest
from datetime import timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode
from unittest.mock import patch

import app
import hosted

class HostedPhoneSaleTest(unittest.TestCase):
    def test_live_route_authenticated_save_seen_in_other_yard(self):
        base=app.initial()
        now=app.now()
        base['vehicles']=[
            {'yard':'East Bethel','row':'10','year':2004,'vin':'1GCEK19T44E325035','make':'CHEVROLET',
             'model':'SILVERADO 1500 PICKUP','color':'White','added':now.date().isoformat()},
            {'yard':'Rosemount','row':'12','year':2005,'vin':'1GCEK19T44E325036','make':'CHEVROLET',
             'model':'SILVERADO 1500 PICKUP','color':'White','added':now.date().isoformat()}]
        for v in base['vehicles']:
            base['status'][v['yard']]={'state':'Full snapshot retrieved','last_success':now.isoformat()}
        base['vehicle_yard_prices']={y:{'rows':{'ALTERNATOR':[35,5]},'date':now.date().isoformat(),'url':app.PRICE_URL}
            for y in ('East Bethel','Rosemount')}
        base['comps']=[];base['comp_refresh']={}
        with ThreadingHTTPServer(('127.0.0.1',0),hosted.Hosted) as server:
            url=f'http://localhost:{server.server_port}'
            with patch.multiple(hosted,PUBLIC_URL=url,PASSWORD='local-test-password-not-production',SESSIONS={}),                 patch.object(app,'STATE',base),patch.object(app,'save'),                 patch.object(app,'request_comp_refresh',side_effect=AssertionError('page fetched outside data')):
                t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
                def request(method,path,body=None,fmt='application/json',cookie=''):
                    c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
                    c.request(method,path,body,{'Content-Type':fmt,'Cookie':cookie,'Origin':url})
                    r=c.getresponse();out=(r.status,r.read(),r.getheader('Set-Cookie'));c.close()
                    return out
                try:
                    status,_,_=request('POST','/api/vehicle-sales','{}')
                    self.assertEqual(status,401)
                    status,_,cookie=request('POST','/login',urlencode({'username':hosted.USERNAME,'password':hosted.PASSWORD}),
                                                  'application/x-www-form-urlencoded')
                    self.assertEqual(status,303)
                    cookie=cookie.split(';',1)[0]
                    p={'id':'East Bethel|1GCEK19T44E325035|vf-alternator','mode':'exact','part_number':'10464405',
                         'sales':[{'price':100+i*20,'sold_date':(now.date()-timedelta(days=i+1)).isoformat(),
                           'url':f'https://www.ebay.com/itm/98765432100{i}'} for i in (0,1)]}
                    status,b,_=request('POST','/api/vehicle-sales',json.dumps(p),cookie=cookie)
                    self.assertEqual(status,200,b)
                    status,b,_=request('GET','/api/state',cookie=cookie)
                    self.assertEqual(status,200,b[:200])
                    y=json.loads(b)['vehicle_first'][1]['cars'][0]
                    self.assertEqual((y['total'],y['total_label']),(70,'If confirmed'))
                finally:
                    server.shutdown()
                    t.join()
