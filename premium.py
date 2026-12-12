"""Evidence-first sourcing for exact-part watchlist rules."""
import datetime as dt
import math
import re
from functools import lru_cache
from urllib.parse import urlsplit

TARGET_NET = 150
FRESH_HOURS = 36
MIN_REPEATS = 3

def tokens(text):
 return re.findall(r'[A-Z0-9]+',str(text).upper())

def alias_in(sequence, alias):
 key=''.join(tokens(alias))
 if not key: return False
 return any(''.join(sequence[i:j])==key for i in range(len(sequence)) for j in range(i+1,min(i+4,len(sequence)+1)))

@lru_cache(maxsize=2048)
def _model_aliases(text):
 words=tokens(text)
 return frozenset(''.join(words[i:j]) for i in range(len(words)) for j in range(i+1,min(i+4,len(words)+1)))

@lru_cache(maxsize=512)
def _alias_name(alias):
 return ''.join(tokens(alias))

def model_match(vehicle, rule):
 words=_model_aliases(' '.join(str(vehicle.get(k,'')) for k in ('make','model','trim','engine','fuel','_decoded_identity')))
 fits=lambda x:_alias_name(x) in words
 conditional=False
 for donor in rule['donors']:
  if not donor['start']<=vehicle['year']<=donor['end'] or not fits(donor['model']): continue
  if donor['model']=='PRIUS' and any(fits(x) for x in ('PRIUS C','PRIUS V','PLUG IN','PRIME')): continue
  if donor.get('reject') and any(fits(x) for x in donor['reject'].split('|')): continue
  if donor.get('vin_prefixes') and vehicle['year']==donor['vin_prefix_year'] and str(vehicle.get('vin','')).upper().startswith(tuple(donor['vin_prefixes'])):
   return 'Hybrid VIN pattern matched · confirm part label'
  if donor.get('must') and not any(fits(x) for x in donor['must'].split('|')):
   conditional=True
  else: return 'Donor model matched · confirm part label'
 return 'Verify engine or trim by VIN' if conditional else ''

def listing_key(url):
 u=urlsplit(url or '')
 if (u.hostname or '').removeprefix('www.') not in ('ebay.com','ebay.co.uk','ebay.ca'): return ''
 m=re.search(r'/itm/(?:[^/]+/)?(\d{9,16})(?:/|$)',u.path)
 return m.group(1) if m else ''

def usable_comps(comps):
 by_id={}
 for c in comps:
  key=listing_key(c.get('url'))
  if not key or c['status'] not in ('confirmed','displayed'): continue
  if key not in by_id or c['status']=='confirmed': by_id[key]=c
 return sorted(by_id.values(), key=lambda c:c['price'])

def market(comps,shipping,settings,reserve_floor,minimum_net=TARGET_NET):
 usable=usable_comps(comps)
 if not usable: return None
 confirmed=[c for c in usable if c['status']=='confirmed']
 pool=confirmed if len(confirmed)>=MIN_REPEATS else usable
 raw=pool[math.floor((len(pool)-1)*.25)]['price']
 sale=round(raw*(.95 if len(confirmed)>=MIN_REPEATS else .85),2)
 reserve=max(settings['return_reserve'],reserve_floor)
 fees=round(sale*settings['fee']/100+settings['order_fee'],2)
 reserve_cash=round(sale*reserve/100,2)
 available=round(sale-fees-reserve_cash-shipping,2)
 return {'sale':sale,'comps':usable,'confirmed':len(confirmed),'repeats':len(usable),
         'fees':fees,'reserve':reserve_cash,'available':available,
         'low':usable[0]['price'],'high':usable[-1]['price'],
         'checkout_cap':max(0,math.floor(100*(available-max(minimum_net,settings['minimum_profit'])))/100),
         'evidence':'Confirmed' if len(confirmed)>=MIN_REPEATS else 'Displayed sale' if any(c['status']=='displayed' for c in pool) else 'Confirmed'}

def timely(status, now):
 if 'Full snapshot' not in status.get('state',''): return False
 try:
  ago=now-dt.datetime.fromisoformat(status['last_success'])
  return dt.timedelta(0)<=ago<=dt.timedelta(hours=FRESH_HOURS)
 except (KeyError,TypeError,ValueError): return False
