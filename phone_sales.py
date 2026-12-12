"""Validated in-yard sold observations. No external network calls."""
from datetime import date

from vehicle_first import oem_number

MAX_KEYS=1500
MAX_SALES=30

def save(target, state, payload, app):
    if not isinstance(payload,dict) or not isinstance(payload.get('id'),str):
        raise ValueError('Choose a part first.')
    ident=payload['id']
    if len(ident)>250 or ident.count('|')!=2:
        raise ValueError('Choose a valid yard part.')
    yard, donor, _part=ident.split('|')
    try:
        details=app.vehicle_detail(state,yard,donor)
    except LookupError as e:
        raise ValueError(str(e)) from e
    chosen=next((p for p in details['parts'] if p['id']==ident),None)
    if not chosen: raise ValueError('This part is no longer on the unchecked list.')
    mode=payload.get('mode')
    on_donor=payload.get('on_donor',False)
    if not isinstance(on_donor,bool) or (on_donor and mode!='exact'):
        raise ValueError('Only an exact OEM number can be verified on this donor.')
    if mode not in ('exact','ballpark'):
        raise ValueError('Choose exact part number or generation ballpark.')
    sales=payload.get('sales')
    if not isinstance(sales,list) or len(sales) not in (2,3):
        raise ValueError('Enter two or three distinct sold listings.')
    clean={}
    today=app.now().date()
    window=details['window']
    for row in sales:
        if not isinstance(row,dict):raise ValueError('Invalid sale.')
        item=app.ebay_item_id(row.get('url'))
        if not item or item in clean:
            raise ValueError('Use a different direct US eBay sold-listing link for each sale.')
        try:
            sold=date.fromisoformat(str(row.get('sold_date','')))
            amount=round(app.valid_number(row.get('price'),.01,100000),2)
        except (TypeError,ValueError):
            raise ValueError('Provide a valid sold date and actual USD item price.') from None
        if isinstance(row.get('price'),bool) or not 0<=(today-sold).days<=window:
            raise ValueError(f'Use non-future sales within the current {window}-day window.')
        clean[item]={'sold_date':sold.isoformat(),'price':amount,'status':'confirmed','url':'https://www.ebay.com/itm/'+item,
                     'notes':'Owner-entered actual sold item price; verify condition/variant','entry_source':'manual','entered_at':app.now().isoformat()}
    scope=chosen['scope_key']; existing=chosen['family_key']
    links={k:list(v) for k,v in target.get('phone_market_links',{}).items()}
    if mode=='ballpark':
        bucket=['ballpark:'+scope]
    else:
        sku=oem_number(payload.get('part_number',''))
        if not sku:
            raise ValueError('Enter the exact OEM part number printed on the part or in the catalog.')
        expected={oem_number(n) for n in chosen.get('numbers',[]) if oem_number(n)}
        declared=expected if not existing.startswith('research:') else set()
        if existing.startswith('oem:') and not chosen['rule_id'].startswith('vf-'): declared.add(existing.removeprefix('oem:'))
        if declared and sku not in declared:
            raise ValueError('This OEM number does not match the listed variant. Choose the correct variant.')
        bucket=['oem:'+sku]
        if existing.startswith('rule:'):
            # A legacy fitment variant without a single published number can accept a
            # reviewed exact observation; pin future entries to the first submitted SKU.
            pinned=target.get('phone_market',{}).get(existing,{}).get('oem')
            if pinned and pinned!=sku:
                raise ValueError('This variant already has another OEM number recorded.')
            bucket.append(existing)
        if chosen['rule_id'].startswith('vf-'):
            current=set(links.get(scope,[]))
            if len(current)>=8 and bucket[0] not in current:raise ValueError('Too many OEM variants saved for this lead.')
            links[scope]=sorted(current|{bucket[0]})
    market=dict(target.get('phone_market',{}))
    if len(set(market)|set(bucket))>MAX_KEYS or len(links)>MAX_KEYS:
        raise ValueError('Saved part-price limit reached.')
    for k in bucket:
        old={app.ebay_item_id(c['url']):c for c in market.get(k,{}).get('sales',[])}
        old.update(clean)
        market[k]={'sales':sorted(old.values(),key=lambda c:c['sold_date'],reverse=True)[:MAX_SALES],
                   'checked':today.isoformat()}
        if mode=='exact':market[k]['oem']=sku
    fit=dict(target.get('phone_fit',{}))
    if on_donor:
        if len(fit)>=MAX_KEYS and ident not in fit:raise ValueError('Donor verification limit reached.')
        fit[ident]='oem:'+sku
    target['phone_fit']=fit
    target['phone_market']=market
    target['phone_market_links']=links
    return len(clean)
