"""Validated in-yard sold observations; the save operation is network-free."""
from datetime import date

from vehicle_first import oem_number
import sale_references

MAX_KEYS=1500
MAX_SALES=30

def _form(state, payload, app):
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
    return ident, chosen, mode, on_donor, sales, details['window']

def _amount_date(row, app, today, window):
    if not isinstance(row,dict):
        raise ValueError('Invalid sale.')
    try:
        sold=date.fromisoformat(str(row.get('sold_date','')))
        amount=round(app.valid_number(row.get('price'),.01,100000),2)
    except (TypeError,ValueError):
        raise ValueError('Provide a valid sold date and actual USD item price.') from None
    if isinstance(row.get('price'),bool) or not 0<=(today-sold).days<=window:
        raise ValueError(f'Use non-future sales within the current {window}-day window.')
    return amount, sold

def prepare_shares(state, payload, app):
    # Hosted calls this after auth and origin checks, outside the app lock.
    if not isinstance(payload,dict) or not isinstance(payload.get('sales'),list):
        return payload
    if not any(isinstance(row,dict) and sale_references.short_url(row.get('url')) for row in payload['sales']):
        return payload
    _,_,_,_,sales,window=_form(state,payload,app)
    today=app.now().date()
    refs=[]
    for row in sales:
        _amount_date(row,app,today,window)
        value=row.get('url')
        ident=sale_references.item_id(value)
        short=sale_references.short_url(value)
        if not ident and not short:
            raise ValueError(sale_references.DIRECT_HELP)
        refs.append((ident,short))
    if len(set(refs))!=len(refs):
        raise ValueError('Use different sold listings for each row.')
    return {**payload,'sales':[{**row,'url':sale_references.canonical(ident or sale_references.resolve_short(short))}
                              for row,(ident,short) in zip(sales,refs)]}

def save(target, state, payload, app):
    ident,chosen,mode,on_donor,sales,window=_form(state,payload,app)
    clean={}
    today=app.now().date()
    for row in sales:
        amount,sold=_amount_date(row,app,today,window)
        item=sale_references.item_id(row.get('url'))
        if not item:
            if sale_references.short_url(row.get('url')): raise ValueError(sale_references.SHARE_HELP)
            raise ValueError(sale_references.DIRECT_HELP)
        if item in clean:
            raise ValueError('Use different sold listings for each row.')
        clean[item]={'sold_date':sold.isoformat(),'price':amount,'status':'confirmed','url':sale_references.canonical(item),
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
        old={sale_references.item_id(c.get('url')) or c.get('url'):c for c in market.get(k,{}).get('sales',[])}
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
