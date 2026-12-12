"""Persistent local research queue and import utilities; never contacts eBay."""
import argparse
from collections import Counter
from datetime import date,timedelta
import json
from pathlib import Path

import app
import premium
from vehicle_first import Pipeline,key,market_key

SOFT=90
HARD=100

def eligible(check,day):
    if not check.get('checked'):
        return True
    cooldown=60 if check.get('unchanged',0)>=2 else 30
    checked=date.fromisoformat(check['checked'])
    return (day.year,day.month)!=(checked.year,checked.month) and (day-checked).days>=cooldown

def remaining(store,day,cap=SOFT):
    return max(0,min(HARD,cap)-sum(a[:7]==day.isoformat()[:7] for a in store.get('attempts',[])))

def queue(pipeline,store,day,cap=SOFT):
    jobs={}
    for v in pipeline.vehicles:
        if v['yard'] not in pipeline.s['selected_yards']:
            continue
        for row in pipeline.listed(v):
            k=row['family_key']
            if not eligible(store.get('checks',{}).get(k,{}),day):
                continue
            if row['checked']:
                continue
            job=jobs.setdefault(k,{'family_key':k,'rule_id':row['rule_id'],
                'query':row['query'],'part':row['part'],'donors':set(),
                'priority':0,'mode':'identify SKU first' if k.startswith(('research:','research-local:')) else 'sold lookup'})
            job['donors'].add(key(v))
            # Use actual evidence when present; otherwise editorial part value is only a priority,
            # never a made-up dollar estimate. Avoid multiplying by duplicate VINs.
            job['priority']=max(job['priority'],row['priority'])
            historical=pipeline.historical_max.get(k) or pipeline.historical_max.get('ballpark:'+row['scope_key'])
            job['prior_sale_max']=max(job.get('prior_sale_max') or 0,historical or 0) or None
    for j in jobs.values():
        j['donors']=len(j['donors'])
        j['rank']=j['donors']*j['priority']
        j['url']=app.sold_link(j['query'])
    ranked=sorted(jobs.values(),key=lambda j:(-(j.get('prior_sale_max') or 0),-j['rank'],j['family_key']))
    ready=[j for j in ranked if j['mode']=='sold lookup']
    leads=[j for j in ranked if j['mode']!='sold lookup']
    allowance=remaining(store,day,cap)
    return {'remaining':allowance,'ready_count':len(ready),'identify_count':len(leads),
            'sold_lookup_jobs':ready[:allowance],'top_identification_leads':leads[:25]}

def reserve(store,family,day,cap=SOFT):
    checks=store.setdefault('checks',{})
    if not family.startswith(('oem:','rule:')) or not remaining(store,day,cap) or not eligible(checks.get(family,{}),day):
        raise ValueError('Not an exact/grouped variant, not yet due, or budget exhausted.')
    today=day.isoformat()
    store['attempts']=[a for a in store.get('attempts',[]) if a[:7]==today[:7]]+[today]
    check=checks.setdefault(family,{})
    check.update(checked=today,result='attempt reserved')
    return check

def record(store,family,sales,day):
    checks=store.get('checks',{}); check=checks.get(family,{})
    if check.get('checked')!=day.isoformat() or check.get('result')!='attempt reserved':
        raise ValueError('Reserve a lookup before recording the attempt.')
    if not isinstance(sales,list):
        raise ValueError('Expected an array of reviewed sold listings.')
    clean=[]
    for row in sales:
        c={k:row[k] for k in ('sold_date','status','price','url')}
        if not app.ebay_item_id(c['url']) or c['status'] not in ('confirmed','displayed') or not 0<c['price']<=100000 or not 0<=(day-date.fromisoformat(c['sold_date'])).days<=90:
            raise ValueError('Use distinct, recent, reviewed sold listings with actual or displayed prices.')
        c['notes']=str(row.get('notes',''))[:500]
        clean.append(c)
    clean=premium.usable_comps(clean)
    signature=sorted((app.ebay_item_id(c['url']),c['price'],c['sold_date']) for c in clean)
    signature=[list(x) for x in signature]
    check['unchanged']=check.get('unchanged',0)+1 if check.get('signature')==signature else 0
    check.update(signature=signature,result='sold evidence' if clean else 'no usable sale')
    # Empty/failed observations never erase older curated observations.
    if clean:
        entries=store.setdefault('market',{})
        old=entries.get(family,{}).get('sales',[])
        merged=premium.usable_comps(old+clean)
        entries[family]={'checked':day.isoformat(),'sales':[c for c in merged if (day-date.fromisoformat(c['sold_date'])).days<=90]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--store',type=Path,default=app.DATA/'vehicle_research.json')
    p.add_argument('--cap',type=int,default=SOFT)
    modes=p.add_subparsers(dest='mode',required=True)
    scan=modes.add_parser('queue')
    scan.add_argument('--city',choices=[*app.TRIP_CITIES,'all'],default='all')
    scan.add_argument('--snapshot',type=Path)
    modes.add_parser('reserve').add_argument('family')
    r=modes.add_parser('record');r.add_argument('family');r.add_argument('sales',type=Path)
    args=p.parse_args()
    if not 0<=args.cap<=HARD: p.error('Cap must be between 0 and 100')
    # The local, owner-only tool serializes reserve and result writes.
    import fcntl
    day=app.now().date()
    args.store.parent.mkdir(parents=True,exist_ok=True)
    with args.store.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        store=json.loads(args.store.read_text()) if args.store.exists() else {}
        if args.mode=='queue':
            state=app.STATE
            if args.snapshot:
                snap=json.loads(args.snapshot.read_text())
                state={**state,'vehicles':[v for x in snap.values() for v in x.get('rows',[])]}
            s=app.region_settings(state['settings'])
            s['selected_yards']=list(app.TRIP_CITIES[args.city]['yards']) if args.city!='all' else sorted(app.subscribed_yards())
            print(json.dumps(queue(Pipeline(state,s,app),store,day,args.cap),indent=2))
            return
        if args.mode=='reserve':
            row=reserve(store,args.family,day,args.cap)
        else:
            record(store,args.family,json.loads(args.sales.read_text()),day)
            row=store['checks'][args.family]
        tmp=args.store.with_suffix('.tmp')
        tmp.write_text(json.dumps(store,indent=2));tmp.replace(args.store)
        print(json.dumps(row))
if __name__=='__main__':
    main()
