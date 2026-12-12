import http.client
import io
import json
import threading
import unittest
from datetime import timedelta
from email.message import Message
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from unittest.mock import call, patch

import app
import hosted
import sale_references as refs

class ReferenceTests(unittest.TestCase):
    def test_variants_and_invalid_hosts(self):
        for value in ('123456789012','https://ebay.com/itm/123456789012',
                      'https://m.ebay.com/itm/OEM-radio/123456789012?itmmeta=abc#234',
                      'mobile.ebay.com/itm/123456789012/', 'http://m.ebay.com/itm/123456789012'):
            self.assertEqual(refs.item_id(value),'123456789012')
        for value in ('https://m.ebay.com.other.test/itm/123456789012',
                      'https://ebay.com@example.test/itm/123456789012',
                      'https://www.ebay.com:443/itm/123456789012',
                      'https://www.ebay.com/find?item=123456789012',
                      'https://ebay.us/m/ABC123?item=123456789012'):
            self.assertIsNone(refs.item_id(value))

    def test_short_redirect_only_to_item_or_one_official_share_hop(self):
        with patch.object(refs,'_location',side_effect=['/m/DEF456','https://m.ebay.com/itm/123456789012']) as locate:
            self.assertEqual(refs.resolve_short('http://ebay.us/m/ABC123?tracking=x'),'123456789012')
            self.assertEqual(locate.call_args_list,[call('https://ebay.us/m/ABC123'),call('https://ebay.us/m/DEF456')])
        for destination in ('https://evil.example/itm/123456789012','http://127.0.0.1/private',
                            'http://169.254.169.254/internal','https://ebay.us.evil.example/m/ABC999',
                            'http://www.ebay.com/itm/123456789012','http://ebay.us/m/DEF456',
                            'https://www.ebay.com@evil.example/itm/123456789012','https://ebay.us/m/ABC123',
                            'https://ebay.us/redirect?url=http://127.0.0.1/','https://[broken'):
            with self.subTest(destination=destination), patch.object(refs,'_location',return_value=destination) as locate:
                with self.assertRaisesRegex(ValueError,'resolved safely'):
                    refs.resolve_short('https://ebay.us/m/ABC123')
                locate.assert_called_once_with('https://ebay.us/m/ABC123')
        with patch.object(refs,'_location',side_effect=['/m/DEF456','/m/GHI789']) as locate:
            with self.assertRaisesRegex(ValueError,'resolved safely'):
                refs.resolve_short('https://ebay.us/m/ABC123')
            self.assertEqual(locate.call_count,2)

    def test_head_only_no_redirect_following_or_credentials(self):
        for locations in (['https://www.ebay.com/itm/123456789012'],
                          ['https://www.ebay.com/itm/123456789012','https://evil.example/']):
            headers=Message()
            for dest in locations:headers['Location']=dest
            err=HTTPError('https://ebay.us/m/ABC123',302,'Found',headers,io.BytesIO(b'ignored'))
            with patch.object(refs,'build_opener') as build:
                opener=build.return_value;opener.open.side_effect=err
                self.assertEqual(refs._location('https://ebay.us/m/ABC123'),locations[0] if len(locations)==1 else None)
                handler=build.call_args.args[0]
                self.assertIsNone(handler.redirect_request(None,None,302,'Found',headers,locations[0]))
                req=opener.open.call_args.args[0]
                self.assertEqual(req.get_method(),'HEAD')
                self.assertEqual(req.full_url,'https://ebay.us/m/ABC123')
                self.assertIsNone(req.get_header('Cookie'))
                self.assertIsNone(req.get_header('Authorization'))

class HostedReferenceTests(unittest.TestCase):
    def test_authenticated_short_resolution_scope_revocation_and_dedup(self):
        base=app.initial();now=app.now();vin='1GCEK19T44E325035'
        base['vehicles']=[{'yard':'East Bethel','row':'10','year':2004,'vin':vin,'make':'CHEVROLET',
          'model':'SILVERADO 1500 PICKUP','color':'White','added':now.date().isoformat()}]
        base['status']['East Bethel']={'state':'Full snapshot retrieved','last_success':now.isoformat()}
        base['comps']=[];base['comp_refresh']={}
        with ThreadingHTTPServer(('127.0.0.1',0),hosted.Hosted) as server:
            url=f'http://localhost:{server.server_port}'
            friend={'friend-test':{'name':'friend-test','disabled':False,'profile':hosted.new_profile()}}
            expires=hosted.time.time()+60
            with patch.multiple(hosted,PUBLIC_URL=url,ACCOUNTS=friend,SESSIONS={'friend-token':('friend-test',expires)}), patch.object(app,'STATE',base),patch.object(hosted,'save_accounts'):
                t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
                payload={'id':f'East Bethel|{vin}|vf-alternator','mode':'exact','part_number':'10464405',
                    'sales':[{'price':100,'sold_date':(now.date()-timedelta(days=2)).isoformat(),'url':'https://ebay.us/m/ABC123'},
                             {'price':120,'sold_date':(now.date()-timedelta(days=1)).isoformat(),'url':'123456789099'}]}
                def post(body=payload,ck=hosted.COOKIE+'=friend-token',origin=url):
                    c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
                    c.request('POST','/api/vehicle-sales',json.dumps(body),{'Content-Type':'application/json','Cookie':ck,'Origin':origin})
                    r=c.getresponse();out=(r.status,r.read());c.close()
                    return out
                try:
                    with patch.object(refs,'_location') as locate:
                        self.assertEqual(post(ck='')[0],401)
                        self.assertEqual(post(origin='https://unrelated.example')[0],403)
                        self.assertEqual(post({**payload,'id':f'Pick Your Part Memphis|{vin}|vf-alternator'})[0],400)
                        locate.assert_not_called()
                    with patch.object(refs,'_location',return_value='https://m.ebay.com/itm/123456789099?trk=abc'):
                        self.assertEqual(post()[0],400)
                    self.assertNotIn('phone_market',friend['friend-test']['profile'])
                    def revoked(_):
                        self.assertFalse(app.LOCK._is_owned())
                        hosted.SESSIONS.clear()
                        return 'https://www.ebay.com/itm/123456789012'
                    with patch.object(refs,'_location',side_effect=revoked):
                        self.assertEqual(post()[0],401)
                    self.assertNotIn('phone_market',friend['friend-test']['profile'])
                    hosted.SESSIONS['friend-token']=('friend-test',expires)
                    with patch.object(refs,'_location',return_value='https://m.ebay.com/itm/123456789012?trk=abc'):
                        result=post();self.assertEqual(result[0],200,result[1])
                    stored=friend['friend-test']['profile']['phone_market']['oem:10464405']['sales']
                    self.assertEqual([x['url'] for x in stored],
                        ['https://www.ebay.com/itm/123456789099','https://www.ebay.com/itm/123456789012'])
                    self.assertEqual([x['price'] for x in stored],[120.0,100.0])
                    self.assertEqual([x['sold_date'] for x in stored],[p['sold_date'] for p in payload['sales'][::-1]])
                    self.assertNotIn('phone_market',base)
                finally:
                    server.shutdown();t.join()
