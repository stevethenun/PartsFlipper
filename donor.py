"""A one-VIN lookup built on the user's existing yard and comparable data."""
import math
import re
import threading
import time
from collections import OrderedDict
from urllib.parse import urlencode
from urllib.request import Request,urlopen
import json

import app

VIN_PATTERN=r'[A-HJ-NPR-Z0-9]{17}'
VIN_URL='https://vpic.nhtsa.dot.gov/decoder/Decoder?'
DECODE_API='https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/'
_FIELDS={'Make':'make','Model':'model','ModelYear':'year','Trim':'trim','Series':'series',
         'DriveType':'drive','BodyClass':'body','EngineModel':'engine','DisplacementL':'liters',
         'FuelTypePrimary':'fuel','ElectrificationLevel':'electrification'}
_CACHE=OrderedDict()
_LOCK=threading.Lock()
_LOOKUPS=threading.BoundedSemaphore(3)
_TTL=7*86400

def decode(vin,year):
 key=(vin,year)
 if not re.fullmatch(VIN_PATTERN,vin): return {}
 stamp=time.monotonic()
 with _LOCK:
  old=_CACHE.get(key)
  if old and stamp-old[0] < (_TTL if old[1] else 60):
   _CACHE.move_to_end(key)
   return old[1].copy()
 if not _LOOKUPS.acquire(blocking=False): return {}
 profile={}
 try:
  url=DECODE_API+vin+'?'+urlencode({'format':'json','modelyear':int(year)})
  with urlopen(Request(url,headers={'User-Agent':app.USER_AGENT,'Accept':'application/json'}),timeout=5) as response:
   data=json.loads(response.read(100001))
  row=data['Results'][0]
  official_year=str(row.get('ModelYear','')).strip()
  # Display a partial match only when make/model exist and the returned year agrees.
  # Never use a different decoded year to select parts.
  if row.get('VIN','').upper()==vin and official_year==str(year) and row.get('Make') and row.get('Model'):
   vals={v:str(row.get(k) or '').strip()[:120] for k,v in _FIELDS.items()}
   profile={k:v for k,v in vals.items() if v and v.casefold() not in ('not applicable','not available','n/a')}
   profile['partial']=str(row.get('ErrorCode','')).strip()!='0'
 except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError):
  pass
 finally:
  _LOOKUPS.release()
 with _LOCK:
  _CACHE[key]=(stamp,profile.copy())
  _CACHE.move_to_end(key)
  while len(_CACHE)>512: _CACHE.popitem(last=False)
 return profile

def snapshot(state,vin,yard):
 """Call with the app lock held; no external requests here."""
 if not app.valid_vehicle_key(vin):
  raise ValueError('Choose a listed donor or enter a complete VIN.')
 s=app.region_settings(state['settings'])
 if not yard or yard not in s['selected_yards']:
  raise LookupError('This donor’s yard is not selected. Switch to its trip city first.')
 v=next((v for v in state['vehicles'] if app.vehicle_key(v)==vin and v['yard']==yard),None)
 if v is None:
  raise LookupError('This donor is no longer in the selected yard snapshot. Check the yard’s current inventory.')
 return {**state,'settings':s,'vehicles':[dict(v)],'comps':list(state['comps']),
    'picks':dict(state['picks']),'prices':dict(state['prices']),'status':{yard:dict(state['status'].get(yard,{}))}}

def report(state,anchor):
 v=state['vehicles'][0]
 profile=decode(v['vin'],v['year']) if v['vin'] else {}
 # VIN data assists the existing model match; it never asserts option content.
 # Keep the original yard model string (e.g. RX400h) for display and aliases.
 matchrow=dict(v)
 if profile and not profile['partial']:
  matchrow['_decoded_identity']=' '.join(profile.get(k,'') for k in ('make','model','trim','series'))
  matchrow['trim']=profile.get('trim','')
  matchrow['fuel']=' '.join(profile.get(k,'') for k in ('fuel','electrification'))
  matchrow['engine']=' '.join(profile.get(k,'') for k in ('engine','liters'))
 settings=state['settings']
 s={**settings,'max_age':100000,'trip_date':''}
 items=app.yard_list_opportunities(s,{**state,'vehicles':[matchrow]})
 chosen=next((o for o in items if o['rule_id']==anchor),None)
 candidates=[]
 for row in items:
  if row.get('yard_checked') or row is chosen or row['rule_id']=='generic-manual' or row['local_only'] or row['picked'] in ('skip','purchased'):
   continue
  has_sale=bool(row['recent_sale'])
  # Never declare a profit if no usable sale or price supports it.
  known=bool(has_sale and row['price_known'] and not row.get('walk_only') and not row.get('fit','').startswith('Verify'))
  if known and row['recent_sale']['price']<=row['cost']: continue
  available=row['sale']-row['shipping']-row['fees']-row['reserve']
  tentative_cap=max(0,math.floor((available-settings['minimum_profit'])*100)/100) if has_sale else None
  if tentative_cap==0: tentative_cap=None
  tier='priced' if known and row['count']>=2 and row['profit']>=settings['minimum_profit'] else 'check'
  extra=[c for c in state['comps'] if c['rule_id']==row['rule_id'] and
         0<=app.age(c['sold_date'],app.now().date())<=180 and
         not any(c['url']==x['url'] for x in row['comps'])]
  historical=sorted(extra,key=lambda c:c['sold_date'],reverse=True)[:2]
  candidates.append({**row,'tier':tier,'known_net':known,'donor_cap':tentative_cap,'additional_sales':historical})
 candidates.sort(key=lambda o:(o['tier']!='priced',not o['known_net'],not o['count'],-o['profit'] if o['known_net'] else 0,
      -o['count'],o['minutes'],o['part']))
 # Automatically found exact-number ideas can appear as watch leads even
 # before they are curated into the dedicated route/yard pricing rules.
 discoveries=[f for f in app.sweep_view({**state,'vehicles':[matchrow]},findings_only=True)['findings'] if f['matching_donors']]
 return {'vehicle':v,'profile':profile,'anchor':chosen,'backups':candidates,'discoveries':discoveries[:8],
        'source':VIN_URL+urlencode({'VIN':v['vin']}) if v['vin'] else v.get('source_url',app.YARDS[v['yard']]['url']),
        'yard_status':state['status'].get(v['yard'],{}),'has_more':False}
