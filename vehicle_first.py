"""Vehicle-first catalog, evidence and browse model. No network in request paths."""
from collections import defaultdict, Counter
from datetime import date
from html import unescape
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path
from statistics import median

import premium
import sweep
from donor_equipment import present,equipment as donor_context
import model_generations
import search_terms

ROOT = Path(__file__).resolve().parent
WINDOW = 90
PARTS = json.loads((ROOT / 'master_parts.json').read_text())
SLOT = {
    'gm-switch':'driver-master-window-switch','srx-hid':'headlamp-left','gm-bose':'audio-amp','lex-audio':'audio-amp','bmw-audio':'audio-amp','volvo-audio':'audio-amp',
    'lex-gs-ml':'audio-amp','donor-rx-amp-0e010':'audio-amp',
    'exc-console':'overhead','gm-hvac':'rear-hvac','obs-cup':'dash-cup','saab-cup':'dash-cup',
    'quick-element-handbrake':'center-console','quick-element-sc-floor':'center-console',
    'quick-gm-wood-20951473':'center-console','fox-lid':'center-console',
    'donor-rx-lift-48013':'rear-closure','donor-rx-wiper-48030':'rear-closure',
    'q50-adaptive-led':'headlamp-left','seq-tail-left-0c050':'tail-left',
    'mdx-led-r-a51':'headlamp-right','g37-hid-r-1nm1d':'headlamp-right',
    'donor-rx-afs-48640':'headlamp-right','donor-rx-afs-0e031':'headlamp-left',
}
REVIEWED_STANDARD = {'obs-bezel','obs-cup','saab-cup','fox-ash','fox-vent','sub-clock'}
POLICY_EXCLUDE = re.compile(r'\b(airbags?|srs|pretensioners?|catalytic converters?|high[- ]voltage|immobilizers?|keys?|seat belts?)\b', re.I)
CURRENCY = r'\$([\d,]+\.\d{2})'
def norm(value):
    return sweep.norm(str(value or ''))

def stock_key(row):
    source, yard, stock = (str(row.get(k) or '').strip() for k in ('source','yard','stock_id'))
    if not (source and yard and stock):
        return ''
    return 'YARD-' + hashlib.sha256(json.dumps([source.lower(), yard.lower(), stock.upper()]).encode()).hexdigest()[:20].upper()

def key(row):
    return row.get('vin') or stock_key(row) or row.get('inventory_ref','')

def deduplicate(vehicles, statuses):
    """A complete yard listing owns its rows. Unresolvable VIN conflicts are shown once and never ranked."""
    by_id = {}
    for row in vehicles:
        ident = key(row)
        if not ident:
            continue
        by_id.setdefault(ident, []).append(row)
    clean = []
    for hits in by_id.values():
        if len(hits) == 1:
            clean.extend(hits)
            continue
        def rank(v):
            status = statuses.get(v['yard'], {})
            return (not v.get('research_snapshot',False), status.get('state','').startswith('Full snapshot'),
                    bool(v.get('official_listing_verified')))
        hits.sort(key=lambda v: (rank(v),v['yard'],str(v.get('row',''))), reverse=True)
        v = hits[0]
        claimed = sorted({h['yard'] for h in hits if rank(h) == rank(v)})
        # Neutral location when neither listing provides stronger proof of ownership.
        clean.append({**v,'yard_conflict':claimed} if len(claimed)>1 else v)
    return clean

def profile_row(v, profile):
    try:
        trusted = profile and profile.get('year') == str(v['year']) and not profile.get('partial')
    except AttributeError:
        trusted = False
    if not trusted:
        return v.copy()
    make = norm(v.get('make'))
    if make and make != norm(profile.get('make')):
        return v.copy()
    out = {**v,'_profile':profile}
    out['_decoded_identity'] = ' '.join(profile.get(k,'') for k in ('make','model','trim','series'))
    for k in ('trim','body','drive','engine','transmission'):
        if profile.get(k):
            out[k] = profile[k]
    out['fuel'] = ' '.join(profile.get(k,'') for k in ('fuel','electrification'))
    return out

def read_mn_prices(html):
    """Read category, posted price and any item-specific core in the same list element."""
    rows, conflicts = {}, set()
    for item in re.findall(r'<li\b[^>]*elementor-price-list-item[^>]*>(.*?)</li>',html,re.I|re.S):
        label=re.search(r'elementor-price-list-title[^>]*>([^<]+)',item,re.I)
        price=re.search(r'elementor-price-list-price[^>]*>\s*'+CURRENCY,item,re.I)
        core=re.search(r'Core\s+Price:\s*'+CURRENCY,item,re.I)
        if not label or not price or (re.search(r'\bcore\b',item,re.I) and not core):
            continue
        k=unescape(label[1]).strip().upper()
        pair=[float(price[1].replace(',','')),float(core[1].replace(',','')) if core else 0.]
        if k in rows and pair != rows[k]:
            conflicts.add(k)
        rows[k]=pair
    for label in conflicts:
        rows.pop(label,None)
    if len(rows)<5:
        raise ValueError('Official MN catalog layout changed')
    return rows

def money_pair(pair):
    return isinstance(pair,(list,tuple)) and len(pair)==2 and all(
        isinstance(n,(float,int)) and not isinstance(n,bool) and 0<=n<=100000 for n in pair)

def component_slot(r, part):
    if r['id'] in SLOT:
        return SLOT[r['id']]
    name = part.lower()
    if 'overhead console' in name:
        return 'overhead'
    if 'headlight' in name or 'headlamp' in name:
        if '(one side)' in name or '(one)' in name: return 'headlamp-left'
        return 'headlamp-right' if 'right' in name else 'headlamp-left'
    if any(x in name for x in ('radio','navigation','head unit','infotainment','touchscreen','sync 3','hmi module')):
        return 'radio'
    if 'tail lamp' in name or 'tail light' in name:
        return 'tail-right' if 'right' in name else 'tail-left'
    if 'cargo' in name and any(x in name for x in ('shade','cover')):
        return 'cargo-cover'
    if 'abs' in name:
        return 'abs'
    if 'mirror' in name and 'interior' not in name:
        return 'mirror-left'
    if 'cluster' in name: return 'cluster'
    if 'climate control' in name: return 'hvac-head'
    return r['id']

def official_label(r):
    label=r.get('pricekey','')
    # Legacy rules include bundle prices or category substitutes. Do not reuse those as exact checkout prices.
    if r.get('quote') or r.get('local_only') or label in ('ABS PUMP + MASTER/BOOSTER',) or re.search(r'\b(pair|set|both)\b',r.get('part',''),re.I):
        return ''
    if r['id']=='q50-adaptive-led': return ''
    return label

# One physical position per car (or per side). Checking any row in one of these positions
# settles the whole position, so the other variant and generic rows for it are hidden too.
SINGLE_POSITION={'overhead','abs','cluster','radio','audio-amp','hvac-head','rear-hvac','cargo-cover',
                 'dash-cup','headlamp-left','headlamp-right','tail-left','tail-right'}
SCOPE_TYPES={'headlamp-left':'left-headlamp','headlamp-right':'right-headlamp','audio-amp':'audio-amplifier',
             'overhead':'overhead-console','cargo-cover':'cargo-shade','abs':'abs-hydraulic-actuator',
             'dash-cup':'dash-mounted-cup-holder','cluster':'instrument-cluster','tail-left':'left-tail-lamp',
             'tail-right':'right-tail-lamp','mirror-left':'left-side-mirror','mirror-right':'right-side-mirror',
             'hvac-head':'hvac-control-head','rear-hvac':'rear-hvac-controls','radio':'radio-head-unit'}
# These label variants occupy the same physical position, but sold evidence stays exact.
def scope_type(scope,slot):
    return scope+':'+SCOPE_TYPES.get(slot,slot)

def market_key(r):
    # Only an explicitly single exact number is reusable across different rule IDs.
    # Preserve color, position and other distinctions where no exact OEM number is documented.
    pn=r.get('part_numbers') or []
    cleaned=re.sub(r'[^A-Z0-9]','',pn[0].upper()) if len(pn)==1 else ''
    if len(cleaned)>=7 and any(c.isdigit() for c in cleaned) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 -]*',pn[0]) and not r.get('local_only'):
        return 'oem:'+cleaned
    return 'rule:'+r['id']

def market_rows(state, rules):
    result=defaultdict(list)
    lookup={r['id']:market_key(r) for r in rules}
    for c in state.get('comps',[]):
        k=lookup.get(c.get('rule_id'))
        if k: result[k].append(c)
    for r in state.get('sweep_market',{}).get('discoveries',[]):
        if r.get('fitment_url') and r.get('part_number'):
            result[market_key({**r,'part_numbers':[r['part_number']]})].extend(r.get('sales',[]))
    for source in (state.get('vehicle_market',{}),state.get('phone_market',{}),state.get('feed_market',{})):
        for k,r in source.items():
            result[k].extend(r.get('sales',[]))
    return result

def evidence_index(result, day, window, confirmed_only):
    out={}
    for k, rows in result.items():
        usable=[]
        for c in rows:
            try:
                if (0 <= (day-date.fromisoformat(c['sold_date'])).days <= window
                    and isinstance(c.get('price'),(float,int)) and not isinstance(c.get('price'),bool) and 0<c['price']<=100000
                    and (not confirmed_only or c['status']=='confirmed')):
                    usable.append(c)
            except (KeyError,ValueError,TypeError):
                continue
        rows=premium.usable_comps(usable)
        if rows:
            out[k]={'median':round(median(c['price'] for c in rows),2),'count':len(rows),
                    'from':min(c['sold_date'] for c in rows),'to':max(c['sold_date'] for c in rows),
                    'sales':sorted(rows,key=lambda c:c['sold_date'],reverse=True)}
    return out

@lru_cache(maxsize=2048)
def eligible_catalog(year,enabled,blocked):
    checks=dict.fromkeys(enabled,True)
    return tuple(p for p in PARTS if not p.get('retired') and p['id'] not in blocked
                 and not POLICY_EXCLUDE.search(p['name']) and present(p,{'year':year},checks))

def oem_number(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ./-]{4,44}',value.strip()):
        return ''
    normalized=re.sub(r'[^A-Z0-9]','',value.upper())
    return normalized if len(normalized)>=5 and any(x.isdigit() for x in normalized) and any(x.isalnum() for x in normalized) else ''

class Pipeline:
    def __init__(self,state,s,app):
        self.state,self.s,self.app=state,s,app
        self.day=app.now().date()
        # Sold window in days: default 90, adjustable 30-90 in Settings.
        try: self.window=min(90,max(30,int(s.get('sold_days',WINDOW))))
        except (TypeError,ValueError): self.window=WINDOW
        self._older={}
        self.rules=[r for r in app.RULES if r['id']!='generic-manual' and not r.get('local_only') and not POLICY_EXCLUDE.search(r['part'])]
        self.discoveries=[r for r in state.get('sweep_market',{}).get('discoveries',[]) if r.get('fitment_url') and not POLICY_EXCLUDE.search(r['part'])]
        self.market=market_rows(state,self.rules)
        self.evidence=evidence_index(self.market,self.day,self.window,s.get('confirmed_only',False))
        self.evidence90=self.evidence if self.window==90 else evidence_index(self.market,self.day,90,s.get('confirmed_only',False))
        self.historical_max={}
        for k,rows in self.market.items():
            usable=[c['price'] for c in premium.usable_comps(rows) if isinstance(c.get('price'),(int,float)) and 0<c['price']<=100000 and c.get('sold_date','')<=self.day.isoformat()]
            if usable: self.historical_max[k]=max(usable)
        self.phone_links=state.get('phone_market_links',{})
        self.phone_fit=state.get('phone_fit',{})
        self.estimates=state.get('phone_estimates',{})
        self.active_generic=set(self.phone_links)|{k.removeprefix('ballpark:') for k in self.evidence if k.startswith('ballpark:')}
        self.active_generic_by_model=defaultdict(set)
        for k in self.active_generic:
            family,part=k.rsplit(':',1)
            self.active_generic_by_model[family].add(part)
        self.by_prefix=defaultdict(set)
        for ident in set(state.get('yard_checks',{}))|{k for k,v in state.get('picks',{}).items() if v in ('purchased','skip')}:
            if isinstance(ident,str) and ident.count('|')==2:
                first,part=ident.rsplit('|',1)
                self.by_prefix[first].add(part)
        self.costs={}
        self.checks=state.get('yard_checks',{})
        self.picks=state.get('picks',{})
        self.vehicles=deduplicate(state.get('vehicles',[]),state.get('status',{}))
        self.by_id={key(v):v for v in self.vehicles}
        self.rules_by_year=defaultdict(list)
        for r in self.rules:
            for y in range(r['years'][0],r['years'][-1]+1):
                self.rules_by_year[y].append(r)
        self.restrictions=state.get('vehicle_part_exclusions',{})

    def cost(self,y,labels):
        label=labels.get(y) or (labels.get('MN') if y in self.app.LEGACY_YARDS else None)
        label=label.strip().upper() if label else None
        if not label: return None
        cache_key=(y,label)
        if cache_key in self.costs: return self.costs[cache_key]
        c=self.state.get('vehicle_yard_prices',{}).get(y,{})
        pair=c.get('rows',{}).get(label)
        ans={'base':pair[0],'core':pair[1],'date':c['date'],'url':c['url'],'label':label} if money_pair(pair) else None
        if ans is None and y=='Pick Your Part Memphis':
            spec=self.app.LOCAL_CATALOGS[y]
            if label in {x.upper() for x in spec['rows']}:
                old=self.state.get('memphis_price_catalogs',{}).get(y,{})
                pair=old.get('rows',{}).get(label,spec['rows'].get(label))
                if money_pair(pair): ans={'base':pair[0],'core':pair[1],'date':old.get('date',spec['date']),
                    'url':spec['url'],'label':label,'reference':True}
        self.costs[cache_key]=ans
        return ans

    def describe(self,v):
        decoded=profile_row(v,self.state.get('vehicle_profiles',{}).get(v.get('vin')))
        mk,md=model_generations.identity(decoded,decoded.get('_profile'))
        generation, years=model_generations.generation(v['year'],mk,md)
        if mk and md not in ('','UNKNOWN','LINCOL','PARTS CAR','OTHER',mk):
            scope='research:'+':'.join((mk,md,generation))
        else:
            # No shared pricing when we don't know which model the listing represents.
            scope='research-local:'+v['yard']+':'+key(v)
        query=' '.join(x for x in (years,mk,md) if x)
        blocked=tuple(sorted(self.restrictions.get(v['yard'],[])))
        context=donor_context(decoded)
        enabled=tuple(k for k,val in context.items() if val)
        catalog=eligible_catalog(v['year'],enabled,blocked)
        return decoded,mk,md,scope,query,blocked,context,catalog

    def specific(self,v,d,detail=False):
        y=v['yard']
        _,mk,md,scope,lead,blocked,context,_=d
        for r in self.rules_by_year[v['year']]:
            fit=premium.model_match(v,r) if r.get('premium') else self.app.match(v,r)
            if not fit or r['id'] in blocked: continue
            name=r['part']; slot=component_slot(r,name)
            if 'SUPERCHARGER' in name.upper() and not context['supercharged']: continue
            labels={}; label=official_label(r)
            if label:
                labels['MN']=label
                spec=self.app.LOCAL_CATALOGS.get(y,{})
                if r['id'] in spec.get('map',{}): labels[y]=spec['map'][r['id']]
            known=r['id'] in REVIEWED_STANDARD and bool(v.get('vin'))
            query=search_terms.rule_query(r,mk,md)
            yield self.make(v,r['id'],name,'Specific matches',slot,market_key(r),self.cost(y,labels),
                'Possible fit: reviewed donor/variant match' if known else 'Check on car: confirm exact OEM label and option',
                known,query,scope_type(scope,slot),priority=90,detail=detail,check=r.get('check'),tools=r.get('tools',[]),
                numbers=r.get('part_numbers',[]),technical=r.get('technical_source'),location=r.get('location'))
        for r in self.discoveries:
            fam=sweep.vehicle_family(v)
            if r['id'] in blocked or not (sweep.matches_family((mk,md),v['year'],r) or sweep.matches_family(fam,v['year'],r)): continue
            slot=component_slot(r,r['part'])
            if 'SUPERCHARGER' in r['part'].upper() and not context['supercharged']: continue
            yield self.make(v,r['id'],r['part'],'OEM discovery',slot,market_key({**r,'part_numbers':[r['part_number']]}),
                self.cost(y,{'MN':r['yard_label']}),'Check on car: catalog match; confirm installed OEM label',False,
                r['part_number'],scope_type(scope,slot),priority=90,detail=detail,numbers=[r['part_number']],
                check=r['verify'],technical=r['fitment_url'])

    def generic(self,v,p,d,detail):
        decoded,mk,md,scope,lead,_,context,_=d
        y=v['yard']; k=scope+':'+p['id']
        # Manually priced OEM identifiers become explicit inspect variants on this
        # generation. A generation match alone can't promote them to verified.
        aliases=[o for o in self.phone_links.get(k,[]) if o in self.evidence90]
        best=max(aliases,key=lambda x:(x in self.evidence,self.evidence90[x]['median']),default=k)
        pn=[best.split(':',1)[1]] if best.startswith('oem:') else []
        name=p['name']
        cost=self.cost(y,p.get('prices',{}))
        if context['hybrid'] and y in p.get('price_exclude_hybrid',[]): cost=None
        return self.make(v,'vf-'+p['id'],name,p['system'],p.get('exclusive',p['id']),best,cost,
               'Check on car: verify equipment, OEM label, side and condition',False,
               pn[0] if pn else self.search(decoded,mk,md,p),k,priority=p.get('value_rank',40),detail=detail,numbers=pn,
               aliases=['vf-'+s for s in p.get('aliases',[])])

    def search(self,decoded,mk,md,p):
        # Short eBay search: model plus the words sellers use (no year range or "OEM used").
        model=md if md and md not in ('UNKNOWN','OTHER','PARTS CAR',mk) else str(decoded.get('model',''))
        return search_terms.generic_query(mk or str(decoded.get('make','')),model,p['id'],p['name'])

    def older_sale(self,k):
        # Most recent recorded sale for this exact variant, shown when nothing is inside the window.
        if k in self._older: return self._older[k]
        today=self.day.isoformat()
        rows=[c for c in premium.usable_comps(self.market.get(k,[]))
              if isinstance(c.get('price'),(int,float)) and not isinstance(c.get('price'),bool)
              and 0<c['price']<=100000 and isinstance(c.get('sold_date'),str) and c['sold_date']<=today]
        best=max(rows,key=lambda c:c['sold_date'],default=None)
        self._older[k]=({'price':best['price'],'sold_date':best['sold_date'],'url':best.get('url',''),
                         'count':len(rows)} if best else None)
        return self._older[k]

    def make(self,v,pid,name,system,slot,k,cost,fit,known,query,scope,priority,detail,**extra):
        ident=v['yard']+'|'+key(v)+'|'+pid
        inspected=self.phone_fit.get(ident)
        if inspected and inspected in self.evidence90:
            k=inspected
            known=True
            fit='OEM label verified on this donor by signed-in user'
            extra['numbers']=[inspected.removeprefix('oem:')]
        market=self.evidence.get(k) if not k.startswith(('research:','research-local:')) else None
        # A model-generation ballpark describes a generic part type, not a specific label,
        # color, side or option, so it only appears on generic catalog rows ("vf-").
        # Curated and OEM-discovery rows show their own exact evidence only.
        ballpark=self.evidence.get('ballpark:'+scope) if pid.startswith('vf-') else None
        yard_cost=round(cost['base']+cost['core'],2) if cost else None
        gross=round(market['median']-yard_cost,2) if market and cost else None
        ballpark_gross=round(ballpark['median']-yard_cost,2) if ballpark and cost else None
        history=self.evidence90.get(k)
        single_sale=None
        if history and history['count']==1 and cost and not cost.get('reference'):
            sale=history['sales'][0]
            difference=round(sale['price']-yard_cost,2)
            if difference>=100:
                single_sale={'part':name,'gross':difference,'price':sale['price'],
                             'sold_date':sale['sold_date'],'url':sale['url']}
        last_sale=(self.older_sale(k) if market is None and single_sale is None
                   and not k.startswith(('research:','research-local:','ballpark:')) else None)
        mine=self.estimates.get(scope+'|'+pid)
        estimate=({'price':mine['price'],'entered':mine.get('entered',''),
                   'gross':round(mine['price']-yard_cost,2) if yard_cost is not None else None} if mine else None)
        enough=bool(market and market['count']>=2)
        tier=('priced' if known and enough and cost and not cost.get('reference') else
              'quote' if market and (not cost or cost.get('reference')) else 'inspect' if market else 'research')
        alias_checks=self.by_prefix.get(ident.rsplit('|',1)[0],set())
        out={'id':ident,'rule_id':pid,'part':name,'system':system,'family_key':k,'scope_key':scope,'slot':slot,
             'ballpark_scope':('same listing only' if scope.startswith('research-local:') else
                               'same generation' if re.search(r':\d{4}-\d{4}:',scope) else 'same model year'),
             'price':yard_cost,'median':market['median'] if market else None,'count':market['count'] if market else 0,
             'gross':gross,'tier':tier,'fit':fit,'priority':priority,'query':query,
             'low_value':priority<55 and market is None and ballpark is None and single_sale is None and last_sale is None,
             'single_sale':single_sale,'last_sale':last_sale,'ballpark_median':ballpark['median'] if ballpark else None,
             'ballpark_gross':ballpark_gross,'ballpark_count':ballpark['count'] if ballpark else 0,
             'estimate':estimate,
             'checked':pid in alias_checks or any(o in alias_checks for o in extra.get('aliases',[]))}
        if detail:
            out.update(extra, cost=cost, sold_url=self.app.sold_link(query),ballpark_market=ballpark,
                       market=market,latest=market['to'] if market else '',
                       recent_sale=self.app.with_sale_photo(market['sales'][0]) if market else None)
        return out

    def compact(self,v,detail=False,analyze=False,description=None,research=False):
        d=description or self.describe(v); decoded,_,_,scope,_,_,_,catalog=d
        specs=list(self.specific(decoded,d,detail))
        checks=self.by_prefix.get(v['yard']+'|'+key(v),set())
        # One check-type row per headlamp side and one master switch row.
        # Prefer a documented variant, but don't display unknown lamp tech as six separate pulls.
        exclusive={'headlamp-left','headlamp-right','driver-master-window-switch'}
        winners={}
        passthrough=[]
        for p in specs:
            if p['slot'] not in exclusive: passthrough.append(p); continue
            old=winners.get(p['slot'])
            if old is None or value_rank(p)<value_rank(old): winners[p['slot']]=p
        for p in winners.values():
            if p['slot'].startswith('headlamp-'):
                p['part']=p['slot'].split('-')[-1].title()+' headlamp (check type) · '+p['part']
            if p['slot']=='driver-master-window-switch' and 'vf-driver-master-window-switch' in checks:
                p['checked']=True
            if p['slot'].startswith('headlamp-'):
                side=p['slot'].split('-')[-1]
                if checks.intersection({f'vf-{side}-headlamp',f'vf-{side}-hid-headlamp',f'vf-{side}-led-headlamp',f'vf-{side}-halogen-headlamp'}):
                    p['checked']=True
            passthrough.append(p)
        def generic_checked(p):
            return 'vf-'+p['id'] in checks or any('vf-'+a in checks for a in p.get('aliases',[]))
        settled=({p['slot'] for p in passthrough if p['checked'] and p['slot'] in SINGLE_POSITION}|
                 {p.get('exclusive') for p in catalog if p.get('exclusive') in SINGLE_POSITION and generic_checked(p)}) if checks else set()
        if settled:
            passthrough=[p for p in passthrough if p['slot'] not in settled]
        skipped_generic=sum(1 for p in catalog if p.get('exclusive') in winners or p.get('exclusive') in settled or
                 generic_checked(p)) if (winners or checks) else 0
        base_count=len(catalog)-skipped_generic
        active=self.active_generic_by_model.get(scope,{})
        generic_rows=[]
        if active or analyze or detail:
            for p in catalog:
                if p.get('exclusive') in winners or p.get('exclusive') in settled or generic_checked(p): continue
                if not (detail or analyze or p['id'] in active): continue
                if research and p['id'] not in active:
                    # Missing-sales queue needs only identity/catalog hints, not full profit rows.
                    scope_key=scope+':'+p['id']
                    generic_rows.append({'id':v['yard']+'|'+key(v)+'|vf-'+p['id'],'rule_id':'vf-'+p['id'],
                       'scope_key':scope_key,'family_key':scope_key,'part':p['name'],
                       'price':None,'priority':p.get('value_rank',40),'ballpark_count':0})
                else:
                    generic_rows.append(self.generic(decoded,p,d,detail))
        parts=[p for p in passthrough if not p['checked']]+generic_rows
        return parts,base_count-len(generic_rows)

    def catalog_rows(self,v,detail=False):
        # Resolve directly by part id through the same deduplication policy.
        parts,_=self.compact(v,detail,analyze=True)
        return iter(parts)

    def listed(self,v,detail=False):
        if v.get('yard_conflict') or v['yard']+'|'+key(v) in self.checks: return []
        parts,_=self.compact(v,detail,analyze=True)
        return sorted(parts,key=value_rank) if detail else parts

    def summary(self,analyze=False):
        yards={y:{'yard':y,'cars':[],'ambiguous':[],'parts':0,'priced_parts':0,'priced_families':0,
                    'unique_families':0,'unpriced_families':0,'research_families':0,
                    'priced_cars':0,'sold_window':self.window,'cards_with_money':0,'cards_verified':0} for y in self.s['selected_yards']}
        families={y:set() for y in yards};sales={y:set() for y in yards}
        current_yards={y:self.app.premium.timely(self.state.get('status',{}).get(y,{}),self.app.now()) for y in yards}
        for v in self.vehicles:
            y=v['yard']
            if v.get('yard_conflict'):
                owner=next((x for x in v['yard_conflict'] if x in yards),None)
                if owner: yards[owner]['ambiguous'].append({'vehicle':label(v),'yards':v['yard_conflict'],'vin':v.get('vin','')})
                continue
            if y not in yards or y+'|'+key(v) in self.checks: continue
            group=yards[y]
            parts,implicit=self.compact(v,analyze=analyze)
            card=totals(parts)
            if analyze:
                for p in parts:
                    families[y].add(p['scope_key'] if p['family_key'].startswith(('research:','research-local:')) else p['family_key'])
                    if p['count']: sales[y].add(p['family_key'])
            by_tier=Counter(p['tier'] for p in parts)
            by_tier['research']+=implicit
            count=len(parts)+implicit
            group['parts']+=count;group['priced_parts']+=by_tier['priced'];group['priced_cars']+=bool(by_tier['priced'])
            current=current_yards[y] and not v.get('research_snapshot')
            verified=card['gross'] if current else None
            conditional=card['conditional'] if current else None
            ballpark=card['ballpark'] if current else None
            single_sale=max((p['single_sale'] for p in parts if p.get('single_sale')),
                            key=lambda sale:sale['gross'],default=None) if current else None
            headline=next(((x,l) for x,l in ((verified,'Verified gross'),(conditional,'If confirmed'),(ballpark,'Ballpark only'),(single_sale['gross'] if single_sale else None,'1 sale · check fit')) if x is not None),(None,None))
            group['cards_with_money']+=headline[0] is not None
            group['cards_verified']+=verified is not None
            sold_parts=sum(1 for p in parts if p.get('median') is not None or p.get('single_sale')
                           or p.get('ballpark_median') is not None or p.get('last_sale'))
            group['cars'].append({'id':key(v),'vin':v.get('vin',''),'stock_id':v.get('stock_id',''),
                 'vehicle':label(v),'row':v.get('row',''),'parts':count,'tiers':dict(by_tier),'sold_parts':sold_parts,
                 'gross':verified,'conditional':conditional,'ballpark':ballpark,'single_sale':single_sale,'total':headline[0],'total_label':headline[1],
                 'current':current,'has_profile':bool(self.state.get('vehicle_profiles',{}).get(v.get('vin')))})
        for y,g in yards.items():
            if analyze:
                g['unique_families']=len(families[y]);g['priced_families']=len(sales[y])
                g['unpriced_families']=len(families[y]-sales[y]);g['research_families']=sum(k.startswith(('research:','research-local:')) for k in families[y])
            g['cars'].sort(key=lambda v:(v['total'] is None,-(v['total'] or 0),v['total_label']=='Ballpark only',v['vehicle'],v['row'],v['id']))
        return list(yards.values())

    def donor(self,y,k):
        v=self.by_id.get(k)
        if not v or y not in self.s['selected_yards'] or y!=v['yard'] or v.get('yard_conflict'):
            raise LookupError('Vehicle is not in this yard’s current list, or the location is disputed.')
        return {'vehicle':label(v),'row':v.get('row',''),'vin':v.get('vin',''),'stock_id':v.get('stock_id',''),
                'yard':y,'id':k,'profile':self.state.get('vehicle_profiles',{}).get(v.get('vin'),{}),
                'inventory_url':v.get('source_url') or self.app.YARDS[y]['url'],
                'policy_note':'No photos or video in this yard.' if y=='Pick Your Part Memphis' else '',
                'tax_included':bool(self.app.LOCAL_CATALOGS.get(y,{}).get('tax_included')),
                'window':self.window,'parts':self.listed(v,True)}

def value_rank(part):
    gross,ballpark=part.get('gross'),part.get('ballpark_gross')
    if gross is None and part.get('single_sale'):
        gross=part['single_sale']['gross']
    return (gross is None,-(gross if gross is not None else ballpark or 0),
            part.get('median') is None,-(part.get('median') or part.get('ballpark_median') or 0),
            -part.get('priority',0),part['part'])

def totals(parts):
    exact,conditional,ballpark={},{},{}
    for p in parts:
        slot=p['slot']
        if p['count']>=2 and (p['gross'] or 0)>0:
            into=exact if p['tier']=='priced' else conditional
            into[slot]=max(into.get(slot,0),p['gross'])
        if p.get('ballpark_count',0)>=2 and (p.get('ballpark_gross') or 0)>0:
            ballpark[slot]=max(ballpark.get(slot,0),p['ballpark_gross'])
    return {'gross':round(sum(exact.values()),2) or None,
            'conditional':round(sum(v for k,v in conditional.items() if k not in exact),2) or None,
            'ballpark':round(sum(v for k,v in ballpark.items() if k not in exact and k not in conditional),2) or None}

def label(v):
    make=str(v.get('make','')).strip(); model=str(v.get('model','')).strip()
    return ' '.join(x for x in (str(v['year']), make if make and not norm(model).startswith(norm(make)+' ') else '', model) if x)
