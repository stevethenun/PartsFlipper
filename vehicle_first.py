"""Vehicle-first catalog, evidence and browse model. No network in request paths."""
from collections import defaultdict, Counter
from datetime import date
from html import unescape
import hashlib
import json
import re
from pathlib import Path
from statistics import median

import premium
import sweep

ROOT = Path(__file__).resolve().parent
WINDOW = 60
PARTS = json.loads((ROOT / 'master_parts.json').read_text())
SLOT = {
    'gm-bose':'audio-amp','lex-audio':'audio-amp','bmw-audio':'audio-amp','volvo-audio':'audio-amp',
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

def present(part, v, context=None):
    """Rule out contradictions; unknown equipment remains a clearly labeled possibility."""
    if not part.get('min_year',0) <= v['year'] <= part.get('max_year',9999):
        return False
    identity, body, fuel, trans, drive, pickup, certain_body, enclosed, electric, hybrid, plug = context or donor_context(v)
    requirement = part.get('requires')
    if requirement in ('hybrid','hybrid-display'):
        return hybrid
    if requirement == 'plug-in':
        return electric or plug
    if requirement in ('combustion','gas','older-gas','diesel','turbo','supercharged','hydraulic-steering') and electric:
        return False
    if requirement == 'gas' and 'DIESEL' in fuel:
        return False
    if requirement == 'older-gas':
        return v['year'] <= 2005 and 'DIESEL' not in fuel
    if requirement == 'diesel':
        return 'DIESEL' in identity or any(x in identity for x in ('POWER STROKE','CUMMINS','DURAMAX',' TDI'))
    if requirement == 'automatic':
        return 'MANUAL' not in trans and not electric
    if requirement == 'manual':
        return 'AUTOMATIC' not in trans and not electric
    if requirement == 'four-wheel-drive':
        return not any(x in drive for x in ('2WD','FWD','RWD','FRONT WHEEL','REAR WHEEL','4X2'))
    if requirement == 'driven-rear':
        return not any(x in drive for x in ('FWD','FRONT WHEEL'))
    if requirement == 'pickup':
        return pickup or not certain_body
    if requirement == 'not-pickup':
        return not pickup and not enclosed
    if requirement in ('enclosed-cargo','rear-hvac'):
        return enclosed or not (pickup or certain_body)
    if requirement == 'rear-doors':
        return str(v.get('_profile',{}).get('doors','')) != '2'
    if requirement == 'convertible':
        return 'CONVERTIBLE' in identity or (not certain_body and any(x in identity for x in ('MUSTANG','MIATA','MX 5','CORVETTE','CAMARO','BEETLE','WRANGLER','S2000','SOLSTICE','SKY','BOXSTER','Z4','SLK','ECLIPSE')))
    return True

def donor_context(v):
    identity = norm(' '.join(str(v.get(k,'')) for k in ('model','body','fuel','drive','engine','_decoded_identity')))
    body, fuel, trans, drive = (norm(v.get(k)) for k in ('body','fuel','transmission','drive'))
    pickup = any(n in identity for n in ('PICKUP','SILVERADO','SIERRA','TUNDRA','TACOMA','F 150','F150','F 250','F250','RANGER','FRONTIER','RAM 1500'))
    certain_body = bool(body)
    enclosed = any(n in body for n in ('UTILITY','WAGON','HATCH','VAN'))
    electric = ('ELECTRIC' in fuel and not any(x in fuel for x in ('HYBRID','GASOLINE','DIESEL'))) or any(x in identity for x in ('MODEL 3','MODEL Y','NISSAN LEAF','IONIQ 5','MUSTANG MACH E'))
    hybrid = any(x in identity for x in ('HYBRID','PRIUS','RX400H','RX 400H','RX450H','RX 450H','PHEV','VOLT'))
    plug = any(x in identity for x in ('PLUG IN','PRIME','PHEV','VOLT'))
    return identity, body, fuel, trans, drive, pickup, certain_body, enclosed, electric, hybrid, plug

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

def market_key(r):
    # Only an explicitly single exact number is reusable across different rule IDs.
    # Preserve color, position and other distinctions where no exact OEM number is documented.
    pn=r.get('part_numbers') or []
    cleaned=re.sub(r'[^A-Z0-9]','',pn[0].upper()) if len(pn)==1 else ''
    if len(cleaned)>=7 and any(c.isdigit() for c in cleaned) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 -]*',pn[0]) and not r.get('local_only'):
        return 'oem:'+cleaned
    return 'rule:'+r['id']

def evidence_index(state, rules, day, window, confirmed_only):
    result=defaultdict(list)
    lookup={r['id']:market_key(r) for r in rules}
    for c in state.get('comps',[]):
        k=lookup.get(c.get('rule_id'))
        if k:
            result[k].append(c)
    for r in state.get('sweep_market',{}).get('discoveries',[]):
        if r.get('fitment_url') and r.get('part_number'):
            result[market_key({**r,'part_numbers':[r['part_number']]})].extend(r.get('sales',[]))
    for k,r in state.get('vehicle_market',{}).items():
        result[k].extend(r.get('sales',[]))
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

class Pipeline:
    def __init__(self,state,s,app):
        self.state,self.s,self.app=state,s,app
        self.day=app.now().date()
        # Explicit settings can choose up to 90; branch defaults to 60.
        self.window=min(90,max(60,s.get('vehicle_sold_days',60)))
        self.rules=[r for r in app.RULES if r['id']!='generic-manual' and not r.get('local_only') and not POLICY_EXCLUDE.search(r['part'])]
        self.discoveries=[r for r in state.get('sweep_market',{}).get('discoveries',[]) if r.get('fitment_url') and not POLICY_EXCLUDE.search(r['part'])]
        self.evidence=evidence_index(state,self.rules,self.day,self.window,s.get('confirmed_only',False))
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
        self.costs[cache_key]=ans
        return ans

    def catalog_rows(self,v,detail=False):
        y=v['yard']
        v=profile_row(v,self.state.get('vehicle_profiles',{}).get(v.get('vin')))
        fam=sweep.vehicle_family(v) or ('',str(v.get('model','')))
        mk,md=(norm(v['_profile'].get(k)) for k in ('make','model')) if v.get('_profile') else fam
        # No generation assignment is guessed. A broad YMM match is a search lead only,
        # not permission to copy a result across part variants.
        lead_model=' '.join(x for x in (str(v['year']),mk,md) if x)
        blocked=self.restrictions.get(y,[])
        context=donor_context(v)
        for p in PARTS:
            pid='vf-'+p['id']
            if p['id'] in blocked or POLICY_EXCLUDE.search(p['name']) or not present(p,v,context):
                continue
            k='research:'+lead_model+':'+p['id']
            condition='Check on car: verify equipment, OEM label, side and condition'
            yield self.make(v,pid,p['name'],p['system'],p.get('exclusive',p['id']),k,
                None if context[9] and y in p.get('price_exclude_hybrid',[]) else self.cost(y,p.get('prices',{})),condition,False,lead_model+' '+p['name']+' OEM used',
                priority=p.get('priority',10),detail=detail)
        for r in self.rules_by_year[v['year']]:
            fit=premium.model_match(v,r) if r.get('premium') else self.app.match(v,r)
            if not fit or r['id'] in blocked:
                continue
            name=r['part']; slot=component_slot(r,name)
            labels={}; label=official_label(r)
            if label:
                labels['MN']=label
                spec=self.app.LOCAL_CATALOGS.get(y,{})
                if r['id'] in spec.get('map',{}):
                    labels[y]=spec['map'][r['id']]
            # Only standard variants with a deliberately reviewed donor rule get headline credit.
            known=r['id'] in REVIEWED_STANDARD and bool(v.get('vin'))
            query=r['query'].replace('{year}',str(v['year'])).replace('{make}',mk).replace('{model}',md)
            yield self.make(v,r['id'],name,'Specific matches',slot,market_key(r),self.cost(y,labels),
                'Possible fit: donor model and year match' if known else 'Check on car: confirm exact OEM label and option',
                known,query,priority=100,detail=detail,check=r.get('check'),tools=r.get('tools',[]),
                numbers=r.get('part_numbers',[]),technical=r.get('technical_source'),location=r.get('location'))
        for r in self.discoveries:
            if r['id'] in blocked or not sweep.matches_family((mk,md),v['year'],r):
                continue
            yield self.make(v,r['id'],r['part'],'OEM discovery',component_slot(r,r['part']),
                market_key({**r,'part_numbers':[r['part_number']]}),self.cost(y,{'MN':r['yard_label']}),
                'Check on car: catalog match; confirm installed OEM label',False,
                r['part_number']+' OEM used',priority=100,detail=detail,numbers=[r['part_number']],
                check=r['verify'],technical=r['fitment_url'])

    def make(self,v,pid,name,system,slot,k,cost,fit,known,query,priority,detail,**extra):
        ident=v['yard']+'|'+key(v)+'|'+pid
        # Year/model research searches do not grant a price. A vetted OEM/interchange
        # must be recorded separately and be bound to the donor before using those sales.
        market=self.evidence.get(k) if not k.startswith('research:') else None
        yard_cost=round(cost['base']+cost['core'],2) if cost else None
        gross=round(market['median']-yard_cost,2) if market and cost else None
        # One sale may be useful to inspect, but does not count in totals.
        enough=bool(market and market['count']>=2)
        tier=('priced' if known and enough and cost else 'quote' if not cost and market else
              'inspect' if market else 'research')
        out={'id':ident,'rule_id':pid,'part':name,'system':system,'family_key':k,'slot':slot,
             'price':yard_cost,'median':market['median'] if market else None,'count':market['count'] if market else 0,
             'gross':gross,'tier':tier,'fit':fit,'priority':priority,'query':query,
             'checked':ident in self.checks or self.picks.get(ident) in ('purchased','skip')}
        if detail:
            out.update(extra, cost=cost, sold_url=self.app.sold_link(query),
                       market=market,latest=market['to'] if market else '',
                       recent_sale=self.app.with_sale_photo(market['sales'][0]) if market else None)
        return out

    def listed(self,v,detail=False):
        if v.get('yard_conflict') or v['yard']+'|'+key(v) in self.checks:
            return []
        parts=[p for p in self.catalog_rows(v,detail) if not p['checked']]
        return sorted(parts,key=lambda p:(p['gross'] is None,-(p['gross'] or 0),-p['count'],p['part'])) if detail else parts

    def summary(self):
        yards={y:{'yard':y,'cars':[],'ambiguous':[],'parts':0,'priced_parts':0,'priced_families':0,
                    'unique_families':0,'unpriced_families':0,'research_families':0,
                    'priced_cars':0,'sold_window':self.window} for y in self.s['selected_yards']}
        families={y:set() for y in yards}
        sales={y:set() for y in yards}
        for v in self.vehicles:
            y=v['yard']
            if v.get('yard_conflict'):
                owner=next((x for x in v['yard_conflict'] if x in yards),None)
                if owner: yards[owner]['ambiguous'].append({'vehicle':label(v),'yards':v['yard_conflict'],'vin':v.get('vin','')})
                continue
            if y not in yards or y+'|'+key(v) in self.checks: continue
            group=yards[y]; parts=self.listed(v)
            per_slot, conditional={},{}
            for p in parts:
                families[y].add(p['family_key'])
                if p['count']:
                    sales[y].add(p['family_key'])
                if (p['gross'] or 0)>0 and p['count']>=2:
                    d=per_slot if p['tier']=='priced' else conditional
                    d[p['slot']]=max(d.get(p['slot'],0),p['gross'])
            by_tier=Counter(p['tier'] for p in parts)
            group['parts']+=len(parts); group['priced_parts']+=by_tier['priced']
            group['priced_cars']+=bool(by_tier['priced'])
            current=self.app.premium.timely(self.state.get('status',{}).get(y,{}),self.app.now()) and not v.get('research_snapshot')
            group['cars'].append({'id':key(v),'vin':v.get('vin',''),'stock_id':v.get('stock_id',''),
                 'vehicle':label(v),'row':v.get('row',''),'parts':len(parts),'tiers':dict(by_tier),
                 'gross':round(sum(per_slot.values()),2) if per_slot and current else None,
                 'conditional':round(sum(n for x,n in conditional.items() if x not in per_slot),2) if current else None,
                 'current':current,'has_profile':bool(self.state.get('vehicle_profiles',{}).get(v.get('vin')))})
        for y,g in yards.items():
            g['unique_families']=len(families[y]); g['priced_families']=len(sales[y])
            g['unpriced_families']=len(families[y]-sales[y]); g['research_families']=sum(k.startswith('research:') for k in families[y])
            g['cars'].sort(key=lambda v:(-(v['gross'] or 0),-(v['conditional'] or 0),v['vehicle'],v['row'],v['id']))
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

def label(v):
    make=str(v.get('make','')).strip(); model=str(v.get('model','')).strip()
    return ' '.join(x for x in (str(v['year']), make if make and not norm(model).startswith(norm(make)+' ') else '', model) if x)
