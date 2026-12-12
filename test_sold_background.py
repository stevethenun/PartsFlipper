import unittest
from unittest.mock import patch

import app

class BackgroundCompTest(unittest.TestCase):
    def test_scheduler_imports_file_without_page_visit(self):
        state=app.initial()
        state.update(comp_refresh={},scan_attempts={})
        state['settings'].update(monitor=False,comps_feed='')
        observed=[]
        comp={'rule_id':'gm-bose','sold_date':app.now().date().isoformat(),'price':101,
            'status':'confirmed','url':'https://www.ebay.com/itm/987654098765','notes':'test only'}
        raw='rule_id,sold_date,price,status,url,notes\n'+','.join(str(comp[k]) for k in
              ('rule_id','sold_date','price','status','url','notes'))+'\n'
        def local_fetch(url,**kw):
            observed.append(url)
            if url==app.DAILY_COMP_FEED:return raw
            if url==app.MARKET_FEED:return 'part_number,make,model,year,part_type,sold_date,price,status,url\n'
            if url==app.SWEEP_FEED:
                return '{"version":1,"checked":"'+app.now().date().isoformat()+'","discoveries":[]}'
            raise AssertionError(url)
        with patch.object(app,'STATE',state),patch.object(app,'save'),patch.object(app,'fetch',side_effect=local_fetch),             patch.object(app,'request_comp_refresh',side_effect=app.refresh_comps),patch.object(app.time,'sleep',side_effect=StopIteration):
            with self.assertRaises(StopIteration):app.scheduler()
        self.assertEqual(observed,[app.DAILY_COMP_FEED,app.MARKET_FEED,app.SWEEP_FEED])
        self.assertEqual(state['comp_refresh']['rows'],1)
        self.assertEqual(state['comp_refresh']['daily_rows'],1)
        self.assertTrue(state['comp_refresh']['daily_success'])
        self.assertEqual(state['comp_refresh']['state'],'Daily comps file checked')
        self.assertTrue(any(c['url']==comp['url'] for c in state['comps']))
