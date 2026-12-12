"""No-network evidence snapshot replay for testing vehicle-first yard values."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime
import json
from pathlib import Path

import app
import vehicle_first as vf

EXAMPLES=('1GCEK19T44E325035','JTJHW31U382044432','JTDKB20U997878287')

def run(state,before=False):
    s=app.region_settings(state['settings'])
    s['selected_yards']=[y for c in app.TRIP_CITIES.values() for y in c['yards']]
    pipe=vf.Pipeline(state,s,app)
    yards=pipe.summary()
    stats={}
    for y in yards:
        profiles=y['cars']
        stats[y['yard']]={'cars':len(profiles),'parts':y['parts'],'average':round(y['parts']/len(profiles),2) if profiles else 0,
                          'any_dollars':sum(v.get('total') is not None if 'total' in v else v.get('gross') is not None for v in profiles),
                          'verified':sum(v.get('gross') is not None for v in profiles)}
    if before:
        return {'yards':stats}
    ex={}
    for vin in EXAMPLES:
        v=pipe.by_id.get(vin)
        if not v:continue
        detail=pipe.donor(v['yard'],vin)
        detail['card']=next((car for y in yards if y['yard']==v['yard'] for car in y['cars'] if car['id']==vin),None)
        detail['generation']=pipe.describe(v)[3].split(':')[-1]
        ex[vin]=detail
    scoped_keys=set()
    exact_keys=set()
    by_model=Counter(); generations=Counter(); per_generation=defaultdict(set); ungrouped=0; covered=Counter()
    all_part_ranks=sorted((p for p in vf.PARTS if not p.get('retired')),key=lambda p:(-p['value_rank'],p['id']))
    top30={p['id'] for p in all_part_ranks[:30]}
    for v in pipe.vehicles:
        if v.get('yard_conflict'):continue
        d=pipe.describe(v); _,make,model,scope,_,_,_,catalog=d
        generic_ids={p['id'] for p in catalog}
        scoped_keys.update(scope+':'+p for p in generic_ids)
        if scope.startswith('research:'):
            by_model[(make,model)]+=1
            if '-' in scope.split(':')[-1]:
                generations[scope]+=1
                covered[(make,model)]+=1
                per_generation[scope].update(generic_ids&top30)
            else:ungrouped+=1
        for part in pipe.specific(d[0],d):
            exact_keys.add(part['family_key'])
    top100=by_model.most_common(100)
    top100_generations=generations.most_common(100)
    budget=sum(len(per_generation[k]) for k,_ in top100_generations)
    return {'yards':stats,'examples':ex,'scope_keys':len(scoped_keys),'exact_keys':len(exact_keys),
            'exact_keys_without_recent_evidence':sum(x not in pipe.evidence for x in exact_keys),
            'model_year_fallback_cars':ungrouped,'top_models_covered':sum(bool(covered[k]) for k,_ in top100),
            'top_models_coverage_missing':[{'make':k[0],'model':k[1],'count':n} for k,n in top100 if not covered[k]],
            'top_generations':len(top100_generations),
            'top_generations_distinct_jobs':budget,'top_30_parts':sorted(top30),
            'vin_profiles':len(state.get('vehicle_profiles',{})),'full_vin_profiles':sum(not v.get('partial',True) for v in state.get('vehicle_profiles',{}).values())}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('state',type=Path)
    p.add_argument('--as-of',required=True)
    p.add_argument('--before',action='store_true')
    args=p.parse_args()
    time=datetime.fromisoformat(args.as_of)
    app.now=lambda:time
    state=json.loads(args.state.read_text())
    print(json.dumps(run(state,args.before),indent=2))

if __name__=='__main__':main()
