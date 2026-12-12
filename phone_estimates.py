"""Owner's personal price guesses. Kept apart from sold evidence: never a median, a count,
a total, a ranking input or part of the shared CSV."""
MAX_KEYS=1500

def estimate_key(part):
    return part['scope_key']+'|'+part['rule_id']

def save(target, state, payload, app):
    if not isinstance(payload,dict) or not isinstance(payload.get('id'),str):
        raise ValueError('Choose a part first.')
    ident=payload['id']
    if len(ident)>250 or ident.count('|')!=2:
        raise ValueError('Choose a valid yard part.')
    yard,donor,_=ident.split('|')
    try: details=app.vehicle_detail(state,yard,donor)
    except LookupError as e: raise ValueError(str(e)) from e
    chosen=next((p for p in details['parts'] if p['id']==ident),None)
    if not chosen: raise ValueError('This part is no longer on the unchecked list.')
    k=estimate_key(chosen)
    est=dict(target.get('phone_estimates',{}))
    if payload.get('price') in (None,''):
        est.pop(k,None)
    else:
        if isinstance(payload['price'],bool): raise ValueError('Enter a price in dollars.')
        try: price=round(app.valid_number(payload['price'],.01,100000),2)
        except (TypeError,ValueError): raise ValueError('Enter a price in dollars.') from None
        if k not in est and len(est)>=MAX_KEYS: raise ValueError('Saved estimate limit reached.')
        est[k]={'price':price,'entered':app.now().date().isoformat()}
    target['phone_estimates']=est
    return 0 if k not in est else 1
