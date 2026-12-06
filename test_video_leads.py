import datetime as dt
import json
import unittest
from unittest.mock import patch

import app
import sweep
import video_leads as vl

class VideoTest(unittest.TestCase):
    def setUp(self):
        self.date=dt.date(2026,12,6)
        self.g35={'vin':'JNKCV54E26M700001','year':2006,'model':'INFINITI G35 COUPE',
                  'make':'','yard':'East Bethel','row':'206','added':'2026-12-01','color':'Gray'}
        self.seed=next(x for x in app.VIDEO_SEEDS if x['model']=='G35')

    def test_video_url_is_canonical_and_not_a_paywall_bypass(self):
        self.assertEqual(vl.canonical('https://youtu.be/d8PMh7fLS3E?t=3'),'https://www.youtube.com/watch?v=d8PMh7fLS3E')
        for url in ['http://youtube.com/watch?v=d8PMh7fLS3E','https://www.facebook.com/share/r/foo/',
                    'https://youtube.com.evil.test/watch?v=d8PMh7fLS3E','https://www.youtube.com/@Creator',
                    'https://www.facebook.com:33/reel/1523909006431142']:
            with self.assertRaises(ValueError): vl.canonical(url)

    def test_sources_merge_and_number_search_is_exact(self):
        second={**self.seed,'creator':'Second source','url':'https://www.youtube.com/watch?v=d8PMh7fLS3E'}
        wrong={**self.g35,'vin':'JNKCV54E26M700002','model':'INFINITI G350'}
        too_old={**self.g35,'vin':'JNKCV54E26M700003','year':2004}
        pool=[self.g35,wrong,too_old]
        market={'video_leads':[self.seed,second]}
        counts,exact,jobs=sweep.rollup(pool,[],[],{},market,self.date,45,lambda *_: False)
        video=[j for j in jobs if j['kind']=='video']
        self.assertEqual(counts['video_searches'],1)
        self.assertEqual((len(video[0]['sources']),video[0]['count']),(2,1))
        self.assertIn('284B1CF90A',video[0]['query'])
        self.assertNotIn('price',video[0])
        result=sweep.rollup(pool,[],[],{},market,self.date,45,lambda *_: False)[2][0]
        self.assertEqual(video[0]['id'],result['id'])

    def test_watch_never_enters_trip(self):
        raw={'version':1,'checked':'2026-12-06','video_leads':[{**self.seed,'price':99999}]}
        market=sweep.feed(json.dumps(raw),self.date)
        self.assertNotIn('price',market['video_leads'][0])
        st={**app.STATE,'vehicles':[self.g35],'sweep_market':market,'settings':{**app.DEFAULTS}}
        with patch.object(app,'now',lambda:dt.datetime(2026,12,6,9,tzinfo=app.TZ)):
            view=app.sweep_view(st)
            self.assertTrue(any(j['kind']=='video' for j in view['jobs']))
            self.assertFalse(any(o['eligible'] for o in app.opportunities(st['settings'],st)))

    def test_budget_preserves_other_lanes(self):
        a=[{'kind':'exact'}]*100
        b=[{'kind':'category'}]*100
        c=[{'kind':'video','sources':[{'creator':str(i%3)}]} for i in range(100)]
        rows=vl.budget_jobs(a,b+c,96)
        self.assertEqual(len(rows),96)
        self.assertEqual(sum(x['kind']=='video' for x in rows),24)
        self.assertEqual(sum(x['kind']=='exact' for x in rows),38)
        self.assertEqual(sum(x['kind']=='category' for x in rows),34)
