"""Compare legacy and vehicle-first on one snapshot. Live yard capture is explicit."""
import argparse
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import app
import vehicle_first as vf

def compare(snapshot,state,as_of=None):
    state=copy.deepcopy(state)
    state['vehicles']=[v for y,x in snapshot.items() for v in x.get('rows',[])]
    state['status']={y:{'state':'Full snapshot retrieved','count':len(x['rows']),'last_success':x['at']}
                     for y,x in snapshot.items() if 'rows' in x}
    out={}
    for city, c in app.TRIP_CITIES.items():
        s=app.choose_city(state['settings'],city)
        for window in (60,90):
            replay={**s,'fresh_comps_days':window,'vehicle_sold_days':window}
            old=app.yard_list_opportunities(replay,state)
            old=[o for o in old if o['rule_id']!='generic-manual' and not o['local_only']]
            old_ui={y['yard']:y for y in app.yard_picklist(replay,old,state['status'])}
            pipeline=vf.Pipeline(state,replay,app)
            new={y['yard']:y for y in pipeline.summary(analyze=True)}
            for y in c['yards']:
                original=[o for o in old if o['yard']==y]
                ui=old_ui[y]; after=new[y]
                b={'cars':len(snapshot[y].get('rows',[])),'parts':len(original),
                   'unique':len({p['rule_id'] for p in original}),'priced':len(ui['ids']),
                   'sold_backed':sum(bool(o['recent_sale']) for o in original),
                   'shown_cars':ui['walk_vehicles'],'shown_parts':sum(len(ui[k]) for k in ('ids','quote_ids','lead_ids'))}
                after_count={k:v for k,v in after.items() if k not in ('cars','ambiguous','yard')}
                a={**after_count,'shown_cars':len(after['cars']),'shown_parts':after['parts'],'conflicts':len(after['ambiguous']),
                   'raw':snapshot[y].get('raw'),'usable':len(snapshot[y].get('rows',[])),
                   'sold_backed':sum(p['tiers'].get('priced',0)+p['tiers'].get('inspect',0)+p['tiers'].get('quote',0) for p in after['cars']),
                   'has_yard_price':sum(p['price'] is not None for v in pipeline.vehicles if v['yard']==y for p in pipeline.listed(v)),
                   'has_price_and_sale':sum(p['price'] is not None and bool(p['count']) for v in pipeline.vehicles if v['yard']==y for p in pipeline.listed(v))}
                out.setdefault(y,{})[window]={'before':b,'after':a}
    all_settings=app.region_settings(state['settings'])
    all_settings['selected_yards']=sorted(app.subscribed_yards())
    pipeline=vf.Pipeline(state,all_settings,app)
    families={}; selected={}
    for v in pipeline.vehicles:
        if v['yard'] not in all_settings['selected_yards']: continue
        for p in pipeline.listed(v):
            families[p['family_key']]=bool(p['count'])
        if v.get('vin') in ('JTJHW31U382044432','1GCEK19T44E325035','JTDKB20U997878287'):
            selected[v['vin']]=pipeline.donor(v['yard'],v['vin'])
    return {'as_of':as_of,'yards':out,'examples':list(selected.values()),'total':{
       'families':len(families),'unpriced':sum(not x for x in families.values()),
       'identify_first':sum(k.startswith('research:') for k in families),
       'comp_ready_unpriced':sum(not val and not k.startswith('research:') for k,val in families.items()),
       'distinct_vin':sum(bool(v.get('vin')) for v in pipeline.vehicles),
       'no_vin':sum(not v.get('vin') for v in pipeline.vehicles),
       'profiles':len(state.get('vehicle_profiles',{})),
       'full_profiles':sum(not p.get('partial',True) for p in state.get('vehicle_profiles',{}).values())}}

def capture():
    def yard(y):
        try:
            rows, omitted=app.scan_yard(y)
            return y, {'rows':rows,'raw':len(rows)+omitted,'at':app.now().isoformat()}
        except (OSError, ValueError, RuntimeError) as e:
            return y, {'error':str(e)}
    with ThreadPoolExecutor(max_workers=2) as workers:
        return dict(workers.map(yard,(y for c in app.TRIP_CITIES.values() for y in c['yards'])))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inventory',type=Path);p.add_argument('--state',type=Path)
    p.add_argument('--as-of',help='ISO date and time with zone; anchor sale dates to capture time')
    p.add_argument('--capture',action='store_true',help='Write a new read-only inventory snapshot, then exit')
    args=p.parse_args()
    if args.capture:
        with args.inventory.open('x',encoding='utf-8') as stream:
            json.dump(capture(),stream,indent=2)
        return
    if args.as_of:
        import datetime as dt
        t=dt.datetime.fromisoformat(args.as_of)
        app.now=lambda:t
    state=json.loads(args.state.read_text()) if args.state else app.STATE
    out=compare(json.loads(args.inventory.read_text()),state,args.as_of)
    print(json.dumps(out,indent=2))
if __name__=='__main__': main()
