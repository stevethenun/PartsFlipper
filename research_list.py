"""Local, paginated inventory research. Page loads never query marketplace services."""
from datetime import date
from heapq import nsmallest
import re
import search_terms

import premium
from vehicle_first import key, label, oem_number

MAX_PAGE=50
MAX_OFFSET=1_000_000


def _historical(pipeline):
    result={}
    for family, sales in pipeline.market.items():
        valid=[]
        for sale in sales:
            try:
                price=sale['price']
                if (type(price) in (int,float) and 0<price<=100000
                        and date.fromisoformat(sale['sold_date'])<=pipeline.day
                        and sale['status'] in ('confirmed','displayed')
                        and (not pipeline.s.get('confirmed_only') or sale['status']=='confirmed')
                        and isinstance(sale.get('url'),str)
                        and pipeline.app.ebay_item_id(sale['url'])):
                    valid.append(sale)
            except (TypeError, ValueError, KeyError):
                continue
        unique=premium.usable_comps(valid)
        if unique:
            result[family]=unique[-1]['price']
    return result


def _options(source, name, default, min_value, max_value):
    try:
        n=int(source.get(name,[str(default)])[0])
    except (TypeError,ValueError,IndexError):
        raise ValueError('Invalid research page.') from None
    if not min_value<=n<=max_value:
        raise ValueError('Invalid research page.')
    return n


def page(pipeline, options=None):
    options=options or {}
    limit=_options(options,'limit',20,1,MAX_PAGE)
    xoff=_options(options,'exact_offset',0,0,MAX_OFFSET)
    boff=_options(options,'ballpark_offset',0,0,MAX_OFFSET)
    section=options.get('section',['all'])[0]
    if section not in ('all','exact','ballpark'):
        raise ValueError('Choose exact or ballpark research.')
    historical=_historical(pipeline)
    candidates={r['id']:r.get('part_numbers',[]) for r in pipeline.rules}
    candidates.update({r['id']:[r['part_number']] for r in pipeline.discoveries})
    exact={}; ballpark={}
    selected=set(pipeline.s['selected_yards'])
    now=pipeline.app.now()
    fresh={y:pipeline.app.premium.timely(pipeline.state.get('status',{}).get(y,{}),now) for y in selected}

    def put(group, identity, row, v, donor, query, numbers, generation, best, priority, current):
        # Each donor is visited once; duplicate variants on that donor must not multiply counts.
        chooser=(current, bool(row['price'] is not None), bool(v.get('vin')),
                 priority, v.get('added',''), row['id'])
        g=group.get(identity)
        if g is None:
            g=group[identity]=[None,0,priority,None,None]
        if g[0]!=donor:
            g[0]=donor
            g[1]+=1
        g[2]=max(g[2],priority)
        if g[3] is None or chooser>g[3]:
            g[3]=chooser
            g[4]=(row,v,query,numbers,generation,best,current)
    for v in pipeline.vehicles:
        if v['yard'] not in selected or v.get('yard_conflict'):
            continue
        donor=key(v)
        if v['yard']+'|'+donor in pipeline.checks:
            continue
        current=not v.get('research_snapshot') and fresh[v['yard']]
        # describe() caches catalog selection, and compact rows avoid serializing full sale/photos.
        description=pipeline.describe(v)
        model_query=description[4]
        generation=model_query.split(' ',1)[0] if model_query else str(v['year'])
        parts,_=pipeline.compact(v,analyze=section!='exact',description=description,research=True)
        for row in parts:
            family=row['family_key']; scope_key=row['scope_key']
            if section!='ballpark' and family.startswith(('oem:','rule:')) and not row['count']:
                numbers=[n for n in candidates.get(row['rule_id'],[]) if oem_number(n)]
                pinned=pipeline.state.get('phone_market',{}).get(family,{}).get('oem')
                if pinned:
                    numbers=[pinned]
                if family.startswith('oem:'):
                    sku=family.removeprefix('oem:')
                    numbers=[n for n in numbers if oem_number(n)==sku] or [sku]
                # Curated variants without an OEM number still belong in the queue.
                # The form requires the user to supply an exact OEM number before saving.
                query=numbers[0] if len(numbers)==1 else row['query']
                put(exact,family,row,v,donor,query,numbers,generation,historical.get(family),
                    row['priority'],current)
            if section!='ballpark' and row['rule_id'].startswith('vf-') and family.startswith('research'):
                # A known, personally recorded OEM label remains a research candidate when
                # its prior sales age out, even if the generic donor card no longer shows it.
                for alias in pipeline.phone_links.get(scope_key,[]):
                    if alias==family or not alias.startswith('oem:') or alias in pipeline.evidence:
                        continue
                    number=alias.removeprefix('oem:')
                    if oem_number(number)==number:
                        put(exact,alias,row,v,donor,number,[number],generation,
                            historical.get(alias),row['priority'],current)
            if section!='exact' and row['ballpark_count']<2 and re.search(r'^research:.*:\d{4}-\d{4}:',scope_key):
                bucket='ballpark:'+scope_key
                # Keep generation grouping across exact/research variants of the same physical slot,
                # and keep the query generation-specific rather than inheriting a specific SKU.
                put(ballpark,bucket,row,v,donor,model_query,[],generation,historical.get(bucket),
                    row['priority'],current)

    def slice_(group,offset,sort):
        total=len(group)
        if offset>=total:
            return [],total,None
        batch=nsmallest(offset+limit,group.items(),key=sort)[offset:]
        cleaned=[]
        for identity,(_last,count,_priority,_choice,data) in batch:
            row,v,query,numbers,generation,best,current=data
            part=row['part']
            if identity.startswith('ballpark:'):
                part,query=_generic_search(row['scope_key'],row,v)
            cleaned.append({'id':row['id'],'family_key':identity,'scope_key':row['scope_key'],'part':part,
                           'query':query,'numbers':numbers,'generation':generation,'yard':v['yard'],
                           'vehicle':label(v),'vin':v.get('vin',''),'row':v.get('row',''),'current':current,
                           'comp_bucket':identity,'best_price':best,'prior_sale_max':best,'donor_count':count,
                           'sold_url':pipeline.app.sold_link(query)})
        return cleaned,total,(offset+limit if offset+limit<total else None)
    ex, xt, xn=slice_(exact,xoff,lambda item:(-(item[1][4][5] or 0),-item[1][1],-item[1][2],item[0]))
    bp, bt, bn=slice_(ballpark,boff,lambda item:(-item[1][1],-item[1][2],item[0]))
    return {'exact':ex,'exact_total':xt,'exact_next_offset':xn,
            'ballpark':bp,'ballpark_total':bt,'ballpark_next_offset':bn,'window':pipeline.window}


def _generic_search(scope_key,row,v):
    # scope_key is research:MAKE:MODEL:GENERATION:part-id; search the way eBay titles read.
    bits=scope_key.split(':')
    part_id=bits[-1]
    name=part_id.replace('-',' ')
    if not re.search('[a-z]',name,re.I):
        name=row['part']
    make,model=(bits[1],bits[2]) if bits[0]=='research' and len(bits)>=5 else (v.get('make',''),v.get('model',''))
    return name.title(),search_terms.generic_query(make,model,part_id,row['part'])
