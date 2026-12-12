"""Used Parts Flipper — multi-user nationwide sourcing engine. Python 3.10+, no dependencies."""
import itertools, copy, argparse, csv, gzip, hashlib, datetime as dt, io, json, math, os, re, statistics, threading, time
from pathlib import Path
from functools import lru_cache
import premium
import sweep
import vehicle_first
import search_terms
import market_feed
import phone_sales
import phone_estimates
import research_list
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlparse
from urllib.robotparser import RobotFileParser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('FLIPPER_DATA_DIR', str(ROOT/'data'))); DATA.mkdir(parents=True, exist_ok=True)
try: TZ=ZoneInfo('America/Chicago')
except ZoneInfoNotFoundError: TZ=dt.datetime.now().astimezone().tzinfo
now=lambda: dt.datetime.now(TZ)
YARDS={
 'East Bethel':{'address':'20418 Highway 65 NE, East Bethel, MN 55011, USA','phone':'763-434-5229','slug':'u-pull-r-parts-east-bethel'},
 'Rosemount':{'address':'2985 160th Street W, Rosemount, MN 55068, USA','phone':'651-322-1800','slug':'u-pull-r-parts-rosemount'}}
BASE='https://junkyardinventory.com/u-pull-r-parts/'
DIRECTORY='https://junkyardinventory.com'
LEGACY_YARDS=('East Bethel','Rosemount')
for _y,_v in YARDS.items(): _v.update(url=BASE+_v['slug'],state='MN',name=_y)
STATE_NAMES=dict(zip('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split(), 'Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia'.split('|')))
MAX_YARDS=24
MAX_SELECTED=6
DIR_CACHE={}
DIR_LOCK=threading.Lock()
PRICE_URL='https://upullrparts.com/part-pricing/'
DEFAULTS={'origin':os.environ.get('FLIPPER_ORIGIN','Twin Cities, Minnesota, USA'),'budget':300,'tax':7.5,'fee':13.6,'order_fee':.4,'return_reserve':8,'minimum_profit':15,'minimum_roi':40,'max_age':30,'max_per_rule':2,'fresh_comps_days':90,'sold_days':90,'allow_estimates':True,'confirmed_only':False,'start':'06:30','end':'19:00','out_east':150,'out_rose':150,'between':65,'back_east':150,'back_rose':150,'fuel':45,'admission':3.18,'lunch':30,'interval_hours':6,'monitor':False,'last_entry':'16:30','open':'09:00','close':'17:00','comps_feed':'','trip_date':''}
LOCK=threading.RLock(); SCAN=threading.Lock(); RUNNING=False

def load(p): return json.loads(p.read_text(encoding='utf-8'))
RULES=load(ROOT/'rules.json')+load(ROOT/'premium_rules.json')+load(ROOT/'quick_rules.json')+load(ROOT/'donor_rules.json')
for _rule in RULES: _rule['search']=search_terms.rule_query(_rule)
STATEFILE=DATA/'state.json'
def initial():
 return {'settings':DEFAULTS.copy(),'vehicles':load(ROOT/'seed_inventory.json'),'comps':load(ROOT/'seed_comps.json'),'prices':{},'status':{y:{'state':'Research snapshot (partial)','count':0,'last_success':''} for y in YARDS},'pricing_status':'Published baseline prices; not yet refreshed','log':[],'scan_at':'','picks':{},'ledger':[]}
STATE=load(STATEFILE) if STATEFILE.exists() else initial()
STATE['settings']={**DEFAULTS,**STATE.get('settings',{})}
STATE.setdefault('ledger',[])
STATE.setdefault('catalog',{})
YARDS.update(STATE['catalog'])
# Published catalog references, read 2026-12-05; base price and refundable core.
# Rule-level mapping avoids using a window switch price for an unrelated switch.
MEMPHIS_CATALOGS={
 'Pull-A-Part Memphis':{
  'url':'https://yardscout.io/prices/pull-a-part','date':'2026-12-05',
  'rows':{'AMPLIFIER':[28.95,0],'CARGO COVER, SHADE TYPE':[16.95,0],
   'CLOCK OR SMALL GAUGES (EACH)':[6.50,0],'CONSOLE (OVER 16in LENGTH)':[26.25,0],
   'CONSOLE LID':[8.75,0],'HEADLIGHT LED OR HID LAMP ASSEMBLY W/BALLAST':[87.95,0],
   'TAILLIGHT ASSEMBLY - SINGLE SIDE':[27.95,0],'SWITCH, MISC.':[9.95,0],
   'SWITCH, POWER WINDOW (MULTIPLE) ONLY':[11.75,0]},
  'map':{'gm-bose':'AMPLIFIER','lex-audio':'AMPLIFIER','bmw-audio':'AMPLIFIER','volvo-audio':'AMPLIFIER',
   'sub-cover':'CARGO COVER, SHADE TYPE','honda-cover':'CARGO COVER, SHADE TYPE',
   'sub-clock':'CLOCK OR SMALL GAUGES (EACH)','exc-console':'CONSOLE (OVER 16in LENGTH)',
   'fox-lid':'CONSOLE LID','srx-hid':'HEADLIGHT LED OR HID LAMP ASSEMBLY W/BALLAST',
   'saab-tail':'TAILLIGHT ASSEMBLY - SINGLE SIDE','seq-tail-left-0c050':'TAILLIGHT ASSEMBLY - SINGLE SIDE','f150-pedal':'SWITCH, MISC.',
   'gm-switch':'SWITCH, POWER WINDOW (MULTIPLE) ONLY'}},
 'Pick Your Part Memphis':{
  'url':'https://www.pyp.com/prices/memphis-1215/','date':'2026-12-06',
  'rows':{'ANTI LOCK BRAKE (ABS UNIT)':[54.50,10],'AMPLIFIER':[26.50,0],'CARGO COVER':[8.00,0],'CENTER CONSOLE':[19.50,0],
   'DOOR ELECTRICAL SWITCH (MULTI)':[23.50,0]},
  'map':{'rx400h-abs-48060':'ANTI LOCK BRAKE (ABS UNIT)','prius-abs-47050':'ANTI LOCK BRAKE (ABS UNIT)',
   'ls460-abs-50070':'ANTI LOCK BRAKE (ABS UNIT)',
   'gm-bose':'AMPLIFIER','lex-audio':'AMPLIFIER','bmw-audio':'AMPLIFIER','volvo-audio':'AMPLIFIER',
   'sub-cover':'CARGO COVER','honda-cover':'CARGO COVER','exc-console':'CENTER CONSOLE',
   'gm-switch':'DOOR ELECTRICAL SWITCH (MULTI)'}}}
TEXARKANA_CATALOGS={
 'Pickers Texarkana':{
  'url':'https://www.pickerstxk.com/Home/PartPrices','date':'2026-12-10','columns':(6,1,5),
  'rows':{'AMPLIFIER':[16.56,0],'CONSOLE (ANY)':[16.56,0],'CONSOLE LID':[8.28,0],
          'INSTRUMENT CLUSTER':[30,0],'TAIL LIGHT ASSEMBLY':[25,0]},
  'map':{**{r:'AMPLIFIER' for r in ('gm-bose','lex-audio','bmw-audio','volvo-audio','lex-gs-ml')},
         **{r:'CONSOLE (ANY)' for r in ('quick-gmt800-long-gray','quick-gm-short-beige','quick-ram-roof-p74','quick-ram-roof-sunroof','quick-tacoma-gray-tray','quick-tundra-brown-roof','quick-nissan-d40-sunroof')},
         'fox-lid':'CONSOLE LID','gm-z71-cluster':'INSTRUMENT CLUSTER',
         **{r:'TAIL LIGHT ASSEMBLY' for r in ('saab-tail','q50-tail','seq-tail-left-0c050')}}},
 'UAPI Texarkana':{
  'url':'https://uapi.biz/prices','date':'2026-12-10','columns':(4,2,3),'tax_included':True,
  'rows':{'INSTRUMENT CLUSTER - NO REFUND':[35,0],'TAIL LIGHT - NO REFUND':[25,0]},
  'map':{'gm-z71-cluster':'INSTRUMENT CLUSTER - NO REFUND',
         **{r:'TAIL LIGHT - NO REFUND' for r in ('saab-tail','q50-tail','seq-tail-left-0c050')}}}}
LOCAL_CATALOGS={**MEMPHIS_CATALOGS,**TEXARKANA_CATALOGS}

STATE.setdefault('memphis_price_catalogs',{})
def memphis_price(state,yard,rule_id):
 spec=LOCAL_CATALOGS.get(yard)
 if not spec: return None
 name=spec['map'].get(rule_id)
 if not name: return None
 # Never silently apply generic headlights, tail lamps or modules to a more specific part.
 stored=state.get('memphis_price_catalogs',{}).get(yard,{})
 rows=stored.get('rows',spec['rows'])
 value=rows.get(name)
 if not value: return None
 return {'label':name,'base':value[0],'core':value[1],'date':stored.get('date',spec['date']),'url':spec['url'],'tax_included':spec.get('tax_included',False)}
MEMPHIS_YARDS={
 'Pull-A-Part Memphis':{'name':'Pull-A-Part Memphis','address':'2955 Farrisview Blvd, Memphis, TN 38118, USA','phone':'901-543-5400','state':'TN','url':DIRECTORY+'/pull-a-part/pull-a-part-memphis','slug':'pull-a-part-memphis','official':'https://www.pullapart.com/locations/tennessee/memphis/','pricing':'https://www.pullapart.com/used-auto-parts/parts-pricing/'},
 'Pick Your Part Memphis':{'name':'Pick Your Part Memphis','address':'966 W Mitchell Rd, Memphis, TN 38109, USA','phone':'901-785-9285','state':'TN','url':DIRECTORY+'/lkq-pick-your-part/pick-your-part-memphis','slug':'pick-your-part-memphis','official':'https://www.pyp.com/inventory/memphis-1215','pricing':'https://www.pyp.com/prices/memphis-1215/'}}
TEXARKANA_YARDS={
 'Pickers Texarkana':{'name':'Pickers Texarkana','address':'5512 E 9th St, Texarkana, AR 71854, USA',
  'phone':'870-772-1880','state':'AR','url':DIRECTORY+'/auto-parts-pickers/auto-parts-pickers-texarkana',
  'official':'https://www.pickerstxk.com/Home/Inventory','pricing':'https://www.pickerstxk.com/Home/PartPrices',
  'hours_note':'Daily 9 a.m.–5 p.m.; last admission 4:45 p.m.','allow_unpublished_vin':True},
 'UAPI Texarkana':{'name':'UAPI Texarkana','address':'7000 W New Boston Rd, Texarkana, TX 75501, USA',
  'phone':'888-854-8274','state':'TX','url':DIRECTORY+'/uapi-auto-parts/uapi-texarkana',
  'official':'https://uapi.biz/locations/texarkana','pricing':'https://uapi.biz/prices',
  'hours_note':'Mon–Fri 8 a.m.–5 p.m.; Sat 8 a.m.–3 p.m.; Sun closed. Free admission.',
  'allow_unpublished_vin':True}}
YARDS.update(MEMPHIS_YARDS)
YARDS.update(TEXARKANA_YARDS)
TRIP_CITIES={'twin_cities':{'label':'A day in the Twin Cities','state':'MN','yards':list(LEGACY_YARDS)},'memphis':{'label':'A day in Memphis','state':'TN','yards':list(MEMPHIS_YARDS)},'texarkana':{'label':'A day in Texarkana','state':'AR','yards':list(TEXARKANA_YARDS)}}
TRIP_KEYS=('origin','home_zip','home_state','radius','selected_yards','yard_options','tax','out_east','out_rose','back_east','back_rose','between','fuel','admission','open','close','last_entry','start','end','lunch')
STATE['catalog']=YARDS
STATE.setdefault('scan_attempts',{})
STATE['settings'].setdefault('selected_yards',list(LEGACY_YARDS))
STATE['settings'].setdefault('yard_options',{})
STATE['settings'].setdefault('home_zip','')
STATE['settings'].setdefault('home_state','MN')
STATE['settings'].setdefault('radius',100)
def subscribed_yards():
 return {y for city in TRIP_CITIES.values() for y in city['yards']}
SUBSCRIPTIONS=subscribed_yards

def save():
 with LOCK:
  tmp=STATEFILE.with_suffix('.tmp'); tmp.write_text(json.dumps(STATE,indent=2),encoding='utf-8'); tmp.replace(STATEFILE)
def log(msg):
 with LOCK:
  STATE['log']=[{'time':now().isoformat(timespec='seconds'),'message':str(msg)}]+STATE['log'][:199]
  save()

class Tables(HTMLParser):
 def __init__(self): super().__init__(); self.rows=[]; self.row=None; self.cell=None; self.text=[]; self.skip=0
 def handle_starttag(self,t,a):
  if t in ('script','style'): self.skip+=1
  if t=='tr': self.row=[]
  if t in ('td','th') and self.row is not None: self.cell=[]
 def handle_endtag(self,t):
  if t in ('script','style'): self.skip=max(0,self.skip-1)
  if t in ('td','th') and self.cell is not None and self.row is not None: self.row.append(' '.join(' '.join(self.cell).split())); self.cell=None
  if t=='tr' and self.row is not None: self.rows.append(self.row); self.row=None
 def handle_data(self,d):
  if not self.skip:
   self.text.append(d.strip())
   if self.cell is not None: self.cell.append(d)

USER_AGENT='UsedPartsFlipper/1.0 (personal inventory monitor)'
ROBOTS_CACHE={}
ROBOTS_LOCK=threading.Lock()

def fetch(url, robots=True, headers=None):
 u=urlparse(url)
 if u.scheme!='https' or not u.hostname: raise ValueError('HTTPS required')
 if robots:
  root=f'{u.scheme}://{u.netloc}/robots.txt'
  with ROBOTS_LOCK: cached=ROBOTS_CACHE.get(root)
  if cached and time.monotonic()-cached[0]<300: rp=cached[1]
  else:
   rp=RobotFileParser(); rp.set_url(root)
   try:
    with urlopen(Request(root,headers={'User-Agent':USER_AGENT}),timeout=12) as f:
     rp.parse(f.read(256000).decode('utf-8','replace').splitlines())
   except Exception as e:
    if getattr(e,'code',None)!=404: raise RuntimeError('Cannot verify robots.txt: '+str(e))
    rp.parse([])
   with ROBOTS_LOCK:
    if len(ROBOTS_CACHE)>=64: ROBOTS_CACHE.clear()
    ROBOTS_CACHE[root]=(time.monotonic(),rp)
  if not rp.can_fetch(USER_AGENT,url): raise PermissionError('Source robots.txt disallows this request')
 with urlopen(Request(url,headers={'User-Agent':USER_AGENT,**(headers or {})}),timeout=25) as f:
  b=f.read(8_000_001)
  if len(b)>8_000_000: raise ValueError('Response too large')
  return b.decode('utf-8','replace')

def inventory_url(value):
 u=urlparse(str(value).strip())
 if u.scheme!='https' or u.netloc!='junkyardinventory.com' or u.query or u.fragment or not re.fullmatch(r'/[a-z0-9-]+/[a-z0-9-]+/?',u.path): raise ValueError('Use a JunkyardInventory.com location inventory URL (chain/location).')
 if u.path.split('/')[1] in ('locations','blogs','admin','api'): raise ValueError('Choose an actual yard inventory page, not a directory.')
 return DIRECTORY+u.path.rstrip('/')

class DirectoryCards(HTMLParser):
 def __init__(self): super().__init__(); self.links=[]; self.href=None; self.parts=[]
 def handle_starttag(self,t,a):
  if t=='a': self.href=dict(a).get('href',''); self.parts=[]
 def handle_data(self,d):
  if self.href is not None: self.parts.append(d.strip())
 def handle_endtag(self,t):
  if t=='a' and self.href is not None:
   self.links.append((self.href,' '.join(x for x in self.parts if x))); self.href=None

def parse_directory(html,state):
 p=DirectoryCards(); p.feed(html); result={}
 for href,text in p.links:
  if 'View Inventory' not in text or '📍' not in text: continue
  try: url=inventory_url(DIRECTORY+href if href.startswith('/') else href)
  except ValueError: continue
  name,tail=text.split('📍',1); address,_,phone=tail.partition('📞'); address=address.split('View Inventory')[0].strip(); phone=phone.split('View Inventory')[0].strip()
  if not name.strip() or not address or not re.search(r'\b'+state+r'\s*,?\s*\d{5}\b',address): continue
  result[url]={'name':name.strip()[:120],'address':address[:240]+', USA','phone':phone[:40],'state':state,'url':url}
 return list(result.values())

def directory(state):
 if state not in STATE_NAMES: raise ValueError('Select a US state.')
 with DIR_LOCK:
  cached=DIR_CACHE.get(state)
  if cached and time.time()-cached[0]<86400: return cached[1]
  if not STATE['settings']['monitor']: raise ValueError('Owner must enable permitted website monitoring in Settings first. Use the external directory link meanwhile.')
  rows=parse_directory(fetch(DIRECTORY+'/locations/'+STATE_NAMES[state].lower().replace(' ','-')),state)
  if not rows: raise ValueError('No directory cards parsed. Use the external directory and add the exact inventory link manually.')
  DIR_CACHE[state]=(time.time(),rows); return rows

def register_yard(p):
 url=inventory_url(p['url'])
 with LOCK:
  for key,y in YARDS.items():
   if y['url']==url: return key
  if len(YARDS)>=MAX_YARDS: raise ValueError('Shared yard catalog is full (24 locations). Contact the owner.')
  state=str(p.get('state','')).upper()
  if state not in STATE_NAMES: raise ValueError('Choose a state.')
  name=str(p.get('name','')).strip()[:120]; address=str(p.get('address','')).strip()[:240]; phone=str(p.get('phone','')).strip()[:40]
  if not name or not address: raise ValueError('Yard name and address required.')
  # Stable identifiers preserve existing picks; no one can overwrite another yard's metadata.
  key=name+' ('+state+')'; suffix=url.split('/')[-1]
  if key in YARDS: key+=' — '+suffix
  if key in YARDS: raise ValueError('Duplicate yard identifier.')
  YARDS[key]={'name':name,'address':address,'phone':phone,'state':state,'url':url,'slug':suffix}
  STATE['status'][key]={'state':'Awaiting first scan','count':0,'last_success':''}; save(); return key

def region_settings(s, default_legacy=True):
 s={**DEFAULTS,**s}; s.setdefault('selected_yards',list(LEGACY_YARDS) if default_legacy else []); s.setdefault('yard_options',{}); s.setdefault('home_zip',''); s.setdefault('home_state','MN' if default_legacy else ''); s.setdefault('radius',100)
 city=s.get('trip_city')
 migrating=city not in TRIP_CITIES
 if migrating:
  city='memphis' if (s.get('home_state')=='TN' or any(y in MEMPHIS_YARDS for y in s['selected_yards'])) else 'twin_cities'
 s['trip_city']=city
 s.setdefault('city_profiles',{})
 s['home_state']=TRIP_CITIES[city]['state']
 s['selected_yards']=list(TRIP_CITIES[city]['yards'])
 if migrating and city=='memphis':
  if not current_city_is_memphis(s) and 'memphis' not in s['origin'].lower():
   s['origin']='Memphis, Tennessee, USA'; s['home_zip']=''
  s['tax']=9.75
 if not s['origin']: s['origin']={'memphis':'Memphis, Tennessee, USA','texarkana':'Magnolia, Arkansas, USA'}.get(city,'Twin Cities, Minnesota, USA')
 return s

def current_city_is_memphis(s):
 return s.get('trip_city')=='memphis' and s.get('home_zip','').startswith('38')

def choose_city(current,city):
 if city not in TRIP_CITIES: raise ValueError('Choose a listed trip city.')
 s=region_settings(current)
 if s['trip_city']==city: return s
 profiles=copy.deepcopy(s['city_profiles'])
 profiles[s['trip_city']]={k:copy.deepcopy(s[k]) for k in TRIP_KEYS if k in s}
 base={k:copy.deepcopy(DEFAULTS[k]) for k in TRIP_KEYS if k in DEFAULTS}
 base.update(home_zip='',home_state=TRIP_CITIES[city]['state'],radius=100,selected_yards=list(TRIP_CITIES[city]['yards']),yard_options={})
 if city=='memphis':
  base.update(origin='Memphis, Tennessee, USA',tax=9.75,between=30,fuel=20,start='08:00',end='17:00')
 elif city=='texarkana':
  base.update(origin='Magnolia, Arkansas, USA',between=25,fuel=25,start='08:00',end='18:00')
 else:
  base['origin']=DEFAULTS['origin']
 base.update(profiles.get(city,{}))
 s.update(base)
 s.update(trip_city=city,city_profiles=profiles,home_state=TRIP_CITIES[city]['state'],selected_yards=list(TRIP_CITIES[city]['yards']))
 return s

def yard_option(s,y):
 legacy=y in LEGACY_YARDS; east=y=='East Bethel'
 base={'out':s['out_east'] if east else s['out_rose'] if legacy else 45,'back':s['back_east'] if east else s['back_rose'] if legacy else 45,'open':s['open'],'last_entry':s['last_entry'],'close':s['close'],'admission':s['admission'] if legacy else 0,'miles':None,'prices':{},'verified':legacy}
 # Published Pull-A-Part hours/admission are not proof of the user's drive time.
 if y=='Pull-A-Part Memphis': base.update(open='08:00',last_entry='16:30',close='16:30',admission=2)
 if y=='Pickers Texarkana': base.update(out=65,back=65,open='09:00',last_entry='16:45',close='17:00')
 if y=='UAPI Texarkana': base.update(out=75,back=75,open='08:00',last_entry='16:30',close='17:00',admission=0)
 return {**base,**s.get('yard_options',{}).get(y,{})}

def update_region(s,p):
 result=region_settings(s)
 if 'trip_city' in p: result=choose_city(result,p['trip_city'])
 if 'selected_yards' in p and (not isinstance(p['selected_yards'],list) or any(not isinstance(y,str) for y in p['selected_yards']) or set(p['selected_yards'])!=set(TRIP_CITIES[result['trip_city']]['yards'])): raise ValueError('Yards are fixed to the selected trip city.')
 if 'home_state' in p and p['home_state']!=TRIP_CITIES[result['trip_city']]['state']: raise ValueError('Choose the trip city instead.')
 for key in ('home_zip','home_state'):
  if key in p: result[key]=str(p[key]).strip().upper()
 if result['home_zip'] and not re.fullmatch(r'\d{5}',result['home_zip']): raise ValueError('Enter a 5-digit US ZIP code.')
 if result['home_state'] and result['home_state'] not in STATE_NAMES: raise ValueError('Invalid state.')
 if 'radius' in p: result['radius']=int(valid_number(p['radius'],5,500))
 if 'origin' in p: result['origin']=str(p['origin']).strip()[:300]
 if 'selected_yards' in p:
  selected=p['selected_yards']
  if not isinstance(selected,list) or len(selected)>MAX_SELECTED or any(not isinstance(y,str) or y not in YARDS for y in selected): raise ValueError('Select up to six supported yards.')
  result['selected_yards']=list(dict.fromkeys(selected))
 if 'yard_options' in p:
  incoming=p['yard_options']; options=copy.deepcopy(result['yard_options'])
  if not isinstance(incoming,dict) or len(incoming)>MAX_SELECTED: raise ValueError('Invalid yard settings')
  for y,v in incoming.items():
   if y not in result['selected_yards'] or not isinstance(v,dict): raise ValueError('Select yard first.')
   o=yard_option(result,y)
   for k in ('out','back','admission','miles'):
    if k in v: o[k]=None if k=='miles' and v[k] in ('',None) else valid_number(v[k],0,1000)
   for k in ('open','last_entry','close'):
    if k in v:
     if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',str(v[k])): raise ValueError('Invalid time')
     o[k]=v[k]
   if not mins(o['open'])<=mins(o['last_entry'])<=mins(o['close']): raise ValueError('Invalid yard hours')
   if 'verified' in v:
    if not isinstance(v['verified'],bool): raise ValueError('Confirm yard hours and travel settings')
    o['verified']=v['verified']
   if o['verified'] and y not in LEGACY_YARDS and o['miles'] is None: raise ValueError('Enter one-way driving miles before confirming yard settings.')
   if 'prices' in v:
    if not isinstance(v['prices'],dict): raise ValueError('Invalid prices')
    prices={}
    for k,price in v['prices'].items():
     if k not in {r['pricekey'] for r in RULES}: raise ValueError('Unknown price label')
     if price not in ('',None): prices[k]=valid_number(price,0.01,5000)
    o['prices']=prices
   options[y]=o
  result['yard_options']=options
 return result

def iso_date(s):
 for fmt in ('%Y-%m-%d','%m/%d/%Y','%m/%d/%y'):
  try: return dt.datetime.strptime(s.strip(),fmt).date().isoformat()
  except ValueError: pass
 raise ValueError('Invalid date '+s)

VIN_PATTERN=r'[A-HJ-NPR-Z0-9]{17}'
YARD_REF_PATTERN=r'YARD-[A-F0-9]{20}'

def vehicle_key(row):
 return vehicle_first.key(row)

def valid_vehicle_key(value):
 return isinstance(value,str) and bool(re.fullmatch(r'(?:'+VIN_PATTERN+'|'+YARD_REF_PATTERN+')',value))

def yard_inventory_ref(row):
 stock=vehicle_first.stock_key(row)
 if stock: return stock
 fields=[str(row[name]).strip().upper() for name in ('yard','year','make','model','color','row','added')]
 return 'YARD-'+hashlib.sha256(json.dumps(fields).encode()).hexdigest()[:20].upper()

UAPI_MODEL_ALIASES={('CHEVROLET','SUB150'):'Suburban 1500',('CHEVROLET','SILV15'):'Silverado 1500',
                    ('GMC','SIER15'):'Sierra 1500',('TOYOTA','SEQUOI'):'Sequoia'}

def parse_inventory(html,yard):
 p=Tables(); p.feed(html); rows=[]
 stock_col=next((i for h in p.rows if h and h[0].strip().upper()=='YEAR' for i,k in enumerate(h)
  if k.strip().upper() in ('STOCK','STOCK #','STOCK ID','STOCK NUMBER','STOCK NO.','LISTING ID')),None)
 for r in p.rows:
  if len(r)<7 or not re.fullmatch(r'\d{4}',r[0]): continue
  vin=r[5].strip().upper()
  known=bool(re.fullmatch(VIN_PATTERN,vin))
  if not known and (not YARDS.get(yard,{}).get('allow_unpublished_vin') or vin not in ('','—','-','N/A')): continue
  try: added=iso_date(r[6])
  except ValueError: continue
  make='' if r[1] in ('—','-') else r[1]
  model=UAPI_MODEL_ALIASES.get((make.upper(),r[2].upper()),r[2]) if yard=='UAPI Texarkana' else r[2]
  row=dict(yard=yard,year=int(r[0]),make=make,model=model,color=r[3],row=r[4],vin=vin if known else '',
           added=added,source='JunkyardInventory.com')
  if stock_col is not None and stock_col < len(r) and r[stock_col].strip() not in ('','—','-','N/A'):
   row['stock_id']=r[stock_col].strip()
  if not known:
   if not model or not r[4] or r[4] in ('—','-'): continue
   row['inventory_ref']=yard_inventory_ref(row)
  rows.append(row)
 text=' '.join(p.text)
 pages=re.search(r'Page\s+(\d+)\s+of\s+(\d+)\s*[·•]?\s*([\d,]+)\s+vehicles total',text,re.I)
 count=re.search(r'([\d,]+)\s+of\s+([\d,]+)\s+vehicles',text,re.I)
 total=int(pages[3].replace(',','')) if pages else int(count[2].replace(',','')) if count else None
 n=int(pages[2]) if pages else math.ceil(total/100) if total is not None else None
 return rows,n,total

def scan_yard(yard):
 url=YARDS[yard]['url']; first=fetch(url); rows,pages,total=parse_inventory(first,yard); raw=inventory_row_count(first)
 if pages is None or total is None or pages>100 or (total and not raw): raise ValueError('Unexpected inventory layout/count; retained previous snapshot')
 def page_shape(html,rows,no):
  table=Tables(); table.feed(html)
  p=re.search(r'Page\s+(\d+)\s+of\s+(\d+)\s*[·•]?\s*[\d,]+\s+vehicles total',' '.join(table.text),re.I)
  if p and (int(p[1])!=no or int(p[2])!=pages): raise ValueError('Inventory returned an unexpected page')
  return tuple(vehicle_key(row) for row in rows)
 for v in rows: v['source_url']=url
 signatures={page_shape(first,rows,1)}
 for page in range(2,pages+1):
  time.sleep(1.1)
  page_url=url+'?'+urlencode({'page':page})
  page_html=fetch(page_url); new,n,t=parse_inventory(page_html,yard); count=inventory_row_count(page_html)
  if not count or t!=total or n!=pages: raise ValueError('Inventory changed while paging; try next scan')
  signature=page_shape(page_html,new,page)
  if not signature or signature in signatures: raise ValueError('Inventory appears to have repeated a page; retained previous snapshot')
  signatures.add(signature)
  for v in new: v['source_url']=page_url
  rows+=new; raw+=count
 if raw!=total: raise ValueError(f'Incomplete snapshot: {raw} table rows of {total}; no replacement')
 unique={}; conflicts=set()
 for v in rows:
  k=vehicle_key(v)
  if k in conflicts: continue
  old=unique.get(k)
  if old is None: unique[k]=v; continue
  identity=('year','model','row','added','color')
  if not v['vin'] or any(v[f]!=old[f] for f in identity):
   unique.pop(k); conflicts.add(k)
 # Identical rows are often repeated at page boundaries. Conflicting rows are
 # not suitable for a route. Large overlaps still indicate a suspect scan.
 if total and not unique: raise ValueError('No usable vehicle rows; retained snapshot')
 if total>=50 and len(rows)-len(unique)>max(8,total*.18):
  raise ValueError('Excess duplicate or conflicting VINs; retained previous snapshot')
 return list(unique.values()), total-len(unique)

def inventory_row_count(html):
 p=Tables(); p.feed(html); return sum(len(r)>=7 and bool(re.fullmatch(r'\d{4}',r[0])) for r in p.rows)

def parse_prices(html):
 p=Tables();p.feed(html); text=' '.join(p.text); result={}
 # Match catalog labels independently; tolerate whitespace and line breaks.
 for r in RULES:
  key=r['pricekey']; m=re.search(r'(?<![\w/])'+re.escape(key)+r'\s*\$\s*([\d,]+\.\d{2})',text,re.I)
  if m: result[key]=float(m[1].replace(',',''))
 if len(result)<5: raise ValueError('Price layout changed; retained prior prices')
 return result

def valid_number(v,low,high):
 x=float(v)
 if not math.isfinite(x) or not low<=x<=high: raise ValueError(f'Value outside {low}–{high}')
 return x

def ebay_item_id(url):
 """Only direct eBay listing URLs, not sold-search pages or redirects."""
 try: parsed=urlparse(str(url or '').strip())
 except ValueError: return None
 if parsed.scheme!='https' or parsed.netloc not in ('www.ebay.com','ebay.com'): return None
 match=re.fullmatch(r'/itm/(?:[^/]+/)?([0-9]{9,15})/?',parsed.path)
 return match.group(1) if match else None

def ebay_photo_url(url):
 """Only the eBay-hosted image format; never fetch arbitrary input server-side."""
 try: parsed=urlparse(str(url or '').strip())
 except ValueError: return None
 if parsed.scheme!='https' or parsed.netloc!='i.ebayimg.com': return None
 if not re.fullmatch(r'/images/g/[A-Za-z0-9_~-]{4,48}/s-l[0-9]{2,4}\.(?:jpg|jpeg|png|webp)',parsed.path): return None
 return 'https://i.ebayimg.com'+parsed.path

SOLD_PHOTOS=load(ROOT/'sold_photos.json')

def with_sale_photo(comp):
 if not comp: return comp
 item=ebay_item_id(comp.get('url'))
 if not item: return comp
 photo=ebay_photo_url(comp.get('photo_url')) or ebay_photo_url(SOLD_PHOTOS.get(item))
 return {**comp,'photo_url':photo} if photo else comp

def store_owner_phone_sales(payload, module=None):
 module=module or phone_sales
 with LOCK:
  prior={field:STATE.get(field,{}) for field in ('phone_market','phone_market_links','phone_fit','phone_estimates')}
  updated=prior.copy()
  count=module.save(updated,STATE,payload,__import__(__name__))
  STATE.update(updated)
  try: save()
  except OSError:
   STATE.update(prior)
   raise
 return count

def normalize_comp(r):
 rid=str(r['rule_id']).strip(); date=iso_date(str(r['sold_date'])); status=str(r.get('status','confirmed')).strip().lower(); url=str(r.get('url','')).strip()
 if rid not in {x['id'] for x in RULES}: raise ValueError('Unknown rule: '+rid)
 if status not in ('confirmed','displayed','offer_unknown'): raise ValueError('Invalid status: '+status)
 if date>now().date().isoformat(): raise ValueError('Sale date is in the future')
 if url and urlparse(url).scheme not in ('http','https'): raise ValueError('Invalid source URL')
 row=dict(rule_id=rid,sold_date=date,price=valid_number(r['price'],.01,100000),url=url,status=status,notes=str(r.get('notes',''))[:500])
 photo=ebay_photo_url(r.get('photo_url'))
 if photo and ebay_item_id(url): row['photo_url']=photo
 return row

def import_comps(text, skip_unrecognized_rules=False):
 reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
 if not {'rule_id','sold_date','price','status','url'}<=set(reader.fieldnames or []): raise ValueError('Required columns: rule_id,sold_date,price,status,url (notes optional)')
 known_ids={r['id'] for r in RULES}
 rows=[normalize_comp(r) for r in reader if not skip_unrecognized_rules or r.get('rule_id','').strip() in known_ids]
 if not rows: raise ValueError('Empty import')
 with LOCK:
  # Dedupe by listing URL (per rule), or by price/date/notes without URL.
  key=lambda r:(r['rule_id'],r['url'].rstrip('/').split('?')[0]) if r['url'] else (r['rule_id'],r['sold_date'],r['price'],r['notes'])
  d={key(r):r for r in STATE['comps']}
  for r in rows: d[key(r)]=r
  STATE['comps']=list(d.values()); save()
 return len(rows)

def parse_memphis_prices(html,yard):
 spec=LOCAL_CATALOGS[yard]
 if yard=='Pull-A-Part Memphis' and 'Pull-A-Part - Memphis' not in html and 'Pull-A-Part Memphis' not in html: raise ValueError('Memphis not listed in chain catalog')
 p=Tables(); p.feed(html); rows={}
 wanted={x.upper():x for x in spec['map'].values()}
 def dollars(v):
  if v.strip() in ('','-','—','–'): return 0.0
  if not re.fullmatch(r'\$[\d,]+\.\d{2}',v.strip()): raise ValueError('Unrecognized price cell')
  return float(v.strip()[1:].replace(',',''))
 for row in p.rows:
  if 'columns' in spec:
   expected,base_i,core_i=spec['columns']
   if len(row)!=expected: continue
   if yard=='Pickers Texarkana' and row[4].casefold()!='each': continue
  else:
   if len(row)!=3 and not (yard=='Pick Your Part Memphis' and len(row)>=4): continue
   base_i,core_i=(2,3) if yard=='Pick Your Part Memphis' and len(row)>=4 else (1,2)
  label=row[0].strip().upper()
  if label not in wanted: continue
  # PYP official catalog displays total / base / core / optional guarantee.
  # Never use the headline total as the base and add the core a second time.
  base=dollars(row[base_i]); core=dollars(row[core_i])
  if base<=0: raise ValueError('Invalid base price')
  rows[wanted[label]]=[base,core]
 if not set(wanted.values())<=set(rows): raise ValueError('Price catalog incomplete; retained previous snapshot')
 return rows

PAP_MEMPHIS_PRICES='https://enterpriseservice.pullapart.com/partprice/GetPartsTermSearch/17?exact=0'

def vehicle_pap_prices(raw):
 # Location 17 is Memphis (2955 Farrisview Blvd) in Pull-A-Part’s public location directory.
 # Use only the website’s displayed standard, fixed unit prices.
 rows={}; conflicts=set()
 for row in json.loads(raw):
  if not row.get('showWeb') or row.get('hasVariablePrice') or row.get('perFoot') or row.get('priceTypeName')!='Standard': continue
  label=str(row['partname']).strip().upper()
  pair=[row.get('price'),row.get('corePrice')]
  if not vehicle_first.money_pair(pair) or pair[0]<=0: continue
  if label in rows and rows[label]!=pair: conflicts.add(label)
  rows[label]=pair
 for label in conflicts: rows.pop(label,None)
 if len(rows)<10: raise ValueError('Official Memphis price response did not contain a usable catalog')
 return rows

def vehicle_tabular_prices(html,yard):
 spec=LOCAL_CATALOGS[yard]
 if yard=='Pull-A-Part Memphis': return {}
 p=Tables();p.feed(html);rows={}; conflicts=set()
 for row in p.rows:
  label=row[0].strip().upper() if row else ''
  if not label: continue
  if yard in TEXARKANA_YARDS:
   expected,base_col,core_col=spec['columns']
   if len(row)!=expected: continue
   if yard=='Pickers Texarkana' and row[4].casefold()!='each': continue
  else:
   if len(row)<4: continue
   base_col,core_col=2,3
  base=re.fullmatch(r'\$([\d,]+\.\d{2})',row[base_col].strip())
  core=re.fullmatch(r'\$([\d,]+\.\d{2})',row[core_col].strip())
  if not base or (not core and row[core_col].strip() not in ('-','—','–')): continue
  pair=[float(base[1].replace(',','')),float(core[1].replace(',','')) if core else 0.]
  if label in rows and rows[label]!=pair: conflicts.add(label)
  rows[label]=pair
 for label in conflicts: rows.pop(label,None)
 return rows

def refresh_memphis_prices(yard):
 spec=LOCAL_CATALOGS[yard]
 if yard=='Pull-A-Part Memphis':
  try: expanded=vehicle_pap_prices(fetch(PAP_MEMPHIS_PRICES))
  except (OSError,ValueError,RuntimeError) as e: log(f'{yard} official catalog: {e}'); expanded={}
  if expanded:
   with LOCK:
    STATE.setdefault('vehicle_yard_prices',{})[yard]={'rows':expanded,'date':now().date().isoformat(),'url':YARDS[yard]['pricing']}
    mapped={label:expanded[label.strip().upper()] for label in spec['map'].values() if label.strip().upper() in expanded}
    if mapped: STATE['memphis_price_catalogs'][yard]={'rows':mapped,'date':now().date().isoformat()}
    save()
   log(f'{yard}: refreshed {len(expanded)} official published categories')
   return
 html=fetch(spec['url'])
 expanded=vehicle_tabular_prices(html,yard)
 if expanded:
  with LOCK:
   STATE.setdefault('vehicle_yard_prices',{})[yard]={'rows':expanded,'date':now().date().isoformat(),'url':spec['url']}
   save()
 rows=parse_memphis_prices(html,yard)
 with LOCK:
  STATE['memphis_price_catalogs'][yard]={'rows':rows,'date':now().date().isoformat()}
  save()
 log(f'{yard}: refreshed {len(rows)} mapped local price categories')

# A separate, throttled sold-feed refresh never blocks dashboard loading.
COMP_LOCK=threading.Lock()
COMP_TTL=600
DAILY_COMP_FEED='https://raw.githubusercontent.com/stevethenun/PartsFlipper/sold-data/daily_sold_comps.csv'
SWEEP_FEED='https://raw.githubusercontent.com/stevethenun/PartsFlipper/sold-data/sweep_market.json'
# Researched sold prices for any OEM number or model generation (format in market_feed.py).
MARKET_FEED='https://raw.githubusercontent.com/stevethenun/PartsFlipper/sold-data/market_sales.csv'
# GitHub feed files are small and never touch eBay, so check them hourly.
FEED_INTERVAL=3600
SWEEP_CREATOR_LEADS=load(ROOT/'sweep_creators.json')
VIDEO_SEEDS=sweep.video_leads.validate(load(ROOT/'video_leads_seed.json'),{c[0] for c in sweep.CATEGORIES})

def with_video_seeds(market):
 return {**market,'video_leads':VIDEO_SEEDS+market.get('video_leads',[])}

STATE.setdefault('sweep_market',sweep.feed((ROOT/'sweep_market_seed.json').read_text(encoding='utf-8'),now().date()))

STATE.setdefault('comp_refresh',{'attempt':'','success':'','state':'Not checked','rows':0})
STATE.setdefault('feed_market',{})

def refresh_market_feed():
 # A missing or unreadable research file keeps the last good one. Returns None on failure.
 try: result=market_feed.parse(fetch(MARKET_FEED,robots=False),now().date(),ebay_item_id)
 except Exception:
  with LOCK:
   stamp=now().isoformat()
   STATE['comp_refresh'].update(market_failed=stamp,failed=stamp,failure='Researched sold-price file could not be read'); save()
  return None
 if result['rejected'] and not result['accepted']:
  # A file with rows where none are usable is a broken file, unlike an intentional header-only one.
  with LOCK:
   stamp=now().isoformat()
   STATE['comp_refresh'].update(market_failed=stamp,failed=stamp,failure='Researched sold-price file had no usable rows',market_rejected=result['rejected']); save()
  return None
 with LOCK:
  if result['accepted']: STATE['feed_market']=result['market']
  STATE['comp_refresh'].update(market_success=now().isoformat(),market_rows=result['accepted'],market_rejected=result['rejected']); save()
 return result['accepted']
def refresh_sweep():
 try:
  result=sweep.feed(fetch(SWEEP_FEED,robots=False),now().date())
  with LOCK:
   if result['checked']>=STATE.get('sweep_market',{}).get('checked',''):
    STATE['sweep_market']=result
   save()
 except Exception:
  # A missing or invalid research file must not wipe previous verified evidence.
  pass

def refresh_comps():
 if not COMP_LOCK.acquire(blocking=False): return
 try:
  with LOCK:
   status=STATE['comp_refresh']; opts=STATE['settings'].copy()
   if status.get('attempt') and (now()-dt.datetime.fromisoformat(status['attempt'])).total_seconds()<COMP_TTL: return
   inbox=DATA/'sold_comps.csv'
   configured=bool(DAILY_COMP_FEED or opts['comps_feed'] or inbox.exists())
   status.update(attempt=now().isoformat(),state='Checking daily GitHub comps file' if configured else 'No sold feed configured')
   save()
  if not configured: return
  count=0; ok=True
  try:
   if DAILY_COMP_FEED:
    # Each sold-price file succeeds or fails on its own; a failure keeps earlier prices.
    try: daily_rows=import_comps(fetch(DAILY_COMP_FEED,robots=False),skip_unrecognized_rules=True)
    except Exception:
     ok=False
     with LOCK:
      stamp=now().isoformat()
      STATE['comp_refresh'].update(daily_failed=stamp,failed=stamp,failure='Daily sold-price file could not be read'); save()
    else:
     count+=daily_rows
     with LOCK:
      STATE['comp_refresh'].update(daily_success=now().isoformat(),daily_rows=daily_rows); save()
    market_rows=refresh_market_feed()
    if market_rows is None: ok=False
    else: count+=market_rows
   if inbox.exists(): count+=import_comps(inbox.read_text(encoding='utf-8-sig'))
   if opts['comps_feed']:
    headers={}; token=os.getenv('FLIPPER_FEED_TOKEN')
    if token: headers['Authorization']='Bearer '+token
    count+=import_comps(fetch(opts['comps_feed'],robots=False,headers=headers))
   with LOCK:
    if ok: STATE['comp_refresh'].update(success=now().isoformat(),state='Daily comps file checked',rows=count)
    else: STATE['comp_refresh'].update(state='Some sold-price files could not be read — earlier prices kept',rows=count)
    save()
  except Exception:
   with LOCK:
    stamp=now().isoformat()
    STATE['comp_refresh'].update(state='Comps file/feed refresh failed — saved comps retained',import_failed=stamp,failed=stamp,failure='Sold-price import failed'); save()
 finally:
  refresh_sweep()
  COMP_LOCK.release()

def request_comp_refresh():
 if COMP_LOCK.locked(): return
 with LOCK:
  stamp=STATE['comp_refresh'].get('attempt')
  if stamp and (now()-dt.datetime.fromisoformat(stamp)).total_seconds()<COMP_TTL: return
 threading.Thread(target=refresh_comps,daemon=True).start()

def refresh(only_yards=None, manual=False, release_key=None):
 global RUNNING
 if not SCAN.acquire(blocking=False): return
 RUNNING=True
 try:
  with LOCK:
   completed=STATE.setdefault('release_inventory_checks',[])
   if release_key and (release_key in completed or STATE.get('release_inventory_check')==release_key): return
   if release_key: completed.append(release_key)
   opts=STATE['settings'].copy(); STATE['scan_at']=now().isoformat(); save()
  if opts['monitor'] or manual or release_key:
   with LOCK: targets=sorted(SUBSCRIPTIONS() & set(YARDS))
   if only_yards is not None: targets=[y for y in targets if y in only_yards]
   if release_key: print('Day Plan initial yard refresh started',flush=True)
   for yard in targets:
    with LOCK: STATE['scan_attempts'][yard]=now().isoformat(); STATE['status'].setdefault(yard,{'state':'Awaiting first scan','count':0,'last_success':''}); save()
    try:
     rows,omitted=scan_yard(yard)
     with LOCK:
      old={vehicle_key(v) for v in STATE['vehicles'] if v['yard']==yard}; fresh={vehicle_key(v) for v in rows}
      STATE['vehicles']=[v for v in STATE['vehicles'] if v['yard']!=yard]+rows
      STATE['status'][yard]={'state':'Full snapshot retrieved'+(f' ({omitted} duplicate or unusable rows omitted)' if omitted else ''),'count':len(rows),'omitted':omitted,'last_success':now().isoformat(),'new':len(fresh-old),'removed':len(old-fresh)}; save()
     log(f'{yard}: {len(rows)} vehicles; {len(fresh-old)} newly observed, {len(old-fresh)} no longer listed')
     if release_key: print(f'Day Plan inventory: {yard}: {len(rows)} listed donors',flush=True)
    except Exception as e:
     if release_key: print(f'Day Plan inventory: {yard}: refresh failed; prior snapshot retained',flush=True)
     with LOCK: STATE['status'][yard]['state']='Refresh failed — previous data retained'; save()
     log(f'{yard}: {e}')
   for yard in targets:
    if yard in LOCAL_CATALOGS:
     try: refresh_memphis_prices(yard)
     except Exception as e: log(f'{yard} pricing: {e}; last catalog retained')
   try:
    if not set(targets)&set(LEGACY_YARDS): raise LookupError('No Minnesota yard selected for this scan')
    html=fetch(PRICE_URL); prices=parse_prices(html)
    try: wide=vehicle_first.read_mn_prices(html)
    except ValueError: wide={}
    with LOCK:
     for y in (set(targets)&set(LEGACY_YARDS) if wide else []):
      STATE.setdefault('vehicle_yard_prices',{})[y]={'rows':wide,'url':PRICE_URL,'date':now().date().isoformat()}
     STATE['prices'].update(prices); STATE['pricing_status']=f'{len(prices)} labels refreshed {now().isoformat(timespec="minutes")}'; save()
    log(f'Updated {len(prices)} catalog prices')
   except LookupError: pass
   except Exception as e: log('Pricing refresh: '+str(e))
   request_vehicle_profiles()
  else: log('Inventory monitoring disabled in settings; no website requests')
  request_comp_refresh()
 finally: RUNNING=False; SCAN.release()

def scheduler():
 while True:
  try:
   with LOCK:
    stamp=STATE['scan_at']; opts=STATE['settings']; hours=opts['interval_hours']; cutoff=hours*3600
    due={y for y in SUBSCRIPTIONS() if y in YARDS and (not STATE['scan_attempts'].get(y) or (now()-dt.datetime.fromisoformat(STATE['scan_attempts'][y])).total_seconds()>=cutoff)} if opts['monitor'] else set()
    comp_stamp=STATE.get('comp_refresh',{}).get('attempt')
    feed_due=(bool(DAILY_COMP_FEED or opts['comps_feed']) or (DATA/'sold_comps.csv').exists()) and (
     not comp_stamp or (now()-dt.datetime.fromisoformat(comp_stamp)).total_seconds()>=min(cutoff,FEED_INTERVAL))
   if due: refresh(due)
   if feed_due: request_comp_refresh()
  except Exception as e: log('Scheduler: '+str(e))
  time.sleep(20)

@lru_cache(maxsize=512)
def legacy_model_pattern(model):
 return re.compile(r'(?<![A-Z0-9])(?:'+ '|'.join(re.escape(m) for m in model.split('|')) + r')(?![A-Z0-9])')

def match(v,r):
 if not r['years'][0]<=v['year']<=r['years'][1]: return False
 if r['model']=='*': return True
 text=' '.join([v.get('make',''),v['model'],v.get('_decoded_identity','')]).upper()
 return bool(legacy_model_pattern(r['model']).search(text))

def sold_link(q): return 'https://www.ebay.com/sch/i.html?'+urlencode({'_nkw':search_terms.simplify(q),'LH_Sold':1,'LH_Complete':1,'_sop':13})
def age(date,day): return (day-dt.date.fromisoformat(date)).days

CHECK_RESULTS = {'part_found', 'part_gone', 'car_gone', 'undo'}

def yard_check_blocks(state, opportunity):
 checks=state.get('yard_checks',{})
 key=opportunity['yard']+'|'+vehicle_key(opportunity)
 return key in checks or opportunity['id'] in checks

def record_yard_check(target,state,p):
 """Use stable yard/VIN/rule keys, not dates or changing inventory rows."""
 if not isinstance(p,dict): raise ValueError('Expected a yard check.')
 result=p.get('result'); key=p.get('id')
 if not isinstance(result,str) or result not in CHECK_RESULTS or not isinstance(key,str):
  raise ValueError('Invalid yard check.')
 checks=dict(target.get('yard_checks',{}))
 if result=='undo':
  if key not in checks: raise ValueError('This check is no longer saved.')
  del checks[key]
 else:
  settings=region_settings(state['settings'])
  pieces=key.split('|')
  if len(pieces)!=3 or not valid_vehicle_key(pieces[1]):
   raise ValueError('This part needs a stable yard listing to record a check.')
  yard,vin,rule=pieces
  if yard not in settings['selected_yards']: raise ValueError('Switch to this part’s trip city first.')
  vehicles=[v for v in state['vehicles'] if v['yard']==yard and vehicle_key(v)==vin]
  donor_state={**state,'vehicles':vehicles}
  rows=yard_list_opportunities(settings,donor_state)
  # Preserve marking a part from a saved, dated timed route.
  if settings.get('trip_date') and not any(o['id']==key for o in rows):
   rows=opportunities(settings,donor_state)
  row=next((o for o in rows if o['id']==key),None)
  if row is None and vehicles:
   pipe=vehicle_pipeline(state,settings)
   v=pipe.by_id.get(vin)
   if v and v['yard']==yard and not v.get('yard_conflict'):
    part=next((x for x in pipe.catalog_rows(v) if x['id']==key),None)
    if part:
     row={**v,**part,'vehicle':vehicle_first.label(v)}
  if row is None: raise ValueError('This target changed. Reload the trip and try again.')
  check_key=yard+'|'+vin if result=='car_gone' else key
  # Retain earlier part checks in case a whole-car check is later undone.
  checks[check_key]={'id':check_key,'result':result,'yard':yard,'vin':row['vin'],'inventory_ref':row.get('inventory_ref',''),
    'vehicle':row['vehicle'],'row':row['row'],'part':None if result=='car_gone' else row['part'],
    'checked_at':now().isoformat()}
 target['yard_checks']=checks

def opportunities(s, state=None, donor_lookup=False):
 s=region_settings(s)
 state=STATE if state is None else state
 # Dates are anchored to current trip date, never count future observations.
 day=dt.date.fromisoformat(s['trip_date']) if s['trip_date'] else now().date()
 result=[]
 for v in state['vehicles']:
  if v['yard'] not in s.get('selected_yards',LEGACY_YARDS): continue
  days=age(v['added'],day)
  if days<0 or days>s['max_age']: continue
  for r in RULES:
   if r.get('premium') or r['id']=='generic-manual': continue
   if not match(v,r): continue
   comps=[c for c in state['comps'] if c['rule_id']==r['id'] and not (r.get('local_only')) and 0<=age(c['sold_date'],day)<=s['fresh_comps_days']]
   confirmed=[c for c in comps if c['status']=='confirmed']; displayed=[c for c in comps if c['status']=='displayed']; usable=confirmed or displayed
   if usable:
    median=statistics.median(c['price'] for c in usable); sale=round(median*(.95 if len(confirmed)>=3 else .85 if confirmed else .8),2); evidence='Confirmed' if confirmed else 'Displayed sale'; confidence=1 if len(confirmed)>=3 else .82 if confirmed else .60
   else: sale=r['estimate']; evidence='Estimate only'; confidence=.35
   if s['confirmed_only'] and not confirmed: continue
   if not s['allow_estimates'] and not usable: continue
   yo=yard_option(s,v['yard']); local=yo['prices'].get(r['pricekey']); legacy=v['yard'] in LEGACY_YARDS
   reference=memphis_price(state,v['yard'],r['id'])
   price_known=local is not None or reference is not None or (legacy and (not r.get('research_rule') or r['pricekey'] in state['prices']))
   cost=local if local is not None else state['prices'].get(r['pricekey'],r['cost']) if legacy else reference['base']+reference['core'] if reference is not None else r['cost']; landed=round(cost*(1 if local is None and reference and reference['tax_included'] else 1+s['tax']/100),2); fee=round(sale*s['fee']/100+s['order_fee'],2); reserve=round(sale*s['return_reserve']/100,2)
   profit=round(sale-landed-r['shipping']-fee-reserve,2); roi=round(100*profit/landed,1)
   score=round(profit*confidence*(1+max(0,7-days)*.015)/(1+r['minutes']/90),3)
   ident=v['yard']+'|'+vehicle_key(v)+'|'+r['id']; query=search_terms.rule_query(r,v.get('make',''),v['model']) if r['model']!='*' else f"{v.get('make','')} {v['model']} owner manual"
   picked=state['picks'].get(ident,'')
   stale=not premium.timely(state['status'].get(v['yard'],{}),now()) or v.get('research_snapshot',False)
   result.append(dict(id=ident,rule_id=r['id'],yard=v['yard'],vehicle=f"{v['year']} {v['model']}",vin=v['vin'],inventory_ref=v.get('inventory_ref',''),row=v['row'],color=v['color'],added=v['added'],age=days,part=r['part'],cost=cost,landed=round(landed,2),sale=sale,shipping=r['shipping'],fees=round(fee,2),reserve=round(reserve,2),profit=profit,roi=roi,score=score,minutes=r['minutes'],tools=r['tools'],location=r['location'],check=r['check'],evidence=evidence,comps=sorted(comps,key=lambda x:x['sold_date'],reverse=True),confirmed=len(confirmed),count=len(usable),latest=max((c['sold_date'] for c in usable),default=''),sold_url=sold_link(query),picked=picked,local_only=r.get('local_only',False),research_snapshot=stale,inventory_source=v.get('source',''),source_url=v.get('source_url',YARDS[v['yard']]['url']),catalog_price=reference if local is None else None,official_price_url=YARDS[v['yard']].get('pricing',PRICE_URL),price_source='User-entered local price' if local is not None else ('Refreshed Minnesota label' if r['pricekey'] in state['prices'] else 'Minnesota baseline / verify checkout') if legacy else (('Published catalog: '+reference['label']+' (checked '+reference['date']+'; core included, confirm fees)') if reference is not None else 'UNKNOWN local price — Minnesota fallback, research only'),price_known=price_known,eligible=bool(usable) and price_known and not r.get('local_only') and not stale and profit>=s['minimum_profit'] and roi>=s['minimum_roi'] and picked not in ('purchased','skip')))
 result.extend(premium_opportunities(s,state,day,donor_lookup))
 result.extend(discovery_opportunities(s,state,day,result))
 for o in result:
  o['yard_checked']=yard_check_blocks(state,o)
  if o['yard_checked']: o['eligible']=False; o['priority']=False
  usable=[c for c in premium.usable_comps(o['comps']) if c['status']=='confirmed' or not s['confirmed_only']]
  o['recent_sale']=with_sale_photo(max(usable,key=lambda c:(c['sold_date'],c['status']=='confirmed',c['url']),default=None))
  o['recent_sales_count']=len(usable)
 return sorted(result,key=lambda x:(x.get('priority',False),x.get('market_verified',bool(x['count'])),x['profit'],x['score']),reverse=True)

def discovery_opportunities(s,state,day,existing):
 """Promote documented OEM matches, never a raw video or research queue hit."""
 result=[]
 occupied={}
 for o in existing:
  donor=(o['yard'],vehicle_key(o))
  for number in o.get('part_numbers',[]):
   occupied.setdefault(donor,set()).add(''.join(sweep.norm(number).split()))
 market=state.get('sweep_market',{})
 for r in sorted(market.get('discoveries',[]),key=lambda r:r['id']):
  # Fill these from an independently checked fitment source and exact sold items.
  if not r['fitment_url']: continue
  comps=[c for c in r['sales'] if 0<=age(c['sold_date'],day)<=s['fresh_comps_days']
         and (not s['confirmed_only'] or c['status']=='confirmed')]
  m=premium.market(comps,r['shipping'],s,10,0)
  if not m or m['repeats']<2: continue
  pn=''.join(sweep.norm(r['part_number']).split())
  for v in state['vehicles']:
   days=age(v['added'],day); y=v['yard']
   if y not in s['selected_yards'] or not 0<=days<=s['max_age'] or not sweep.matches_discovery(v,r): continue
   if not valid_vehicle_key(vehicle_key(v)): continue
   numbers=occupied.setdefault((y,vehicle_key(v)),set())
   if pn in numbers: continue
   numbers.add(pn)
   label=r['yard_label']
   local=yard_option(s,y)['prices'].get(label)
   pair=market.get('yard_prices',{}).get(y,{}).get(label) if label else None
   # Only use the same yard's published tier, with an explicit base and core.
   # Do not multiply a per-item price into a set or guess the core charge.
   if pair and (pair[1] is None or re.search(r'\b(?:SET|PAIR|[2-9][ -]?PIECE)\b',r['part'].upper())): pair=None
   cost=local if local is not None else (sum(pair) if pair else None)
   tax_included=local is None and bool(LOCAL_CATALOGS.get(y,{}).get('tax_included'))
   landed=round(cost*(1 if tax_included else 1+s['tax']/100),2) if cost is not None else 0
   profit=round(m['available']-landed,2) if cost is not None else 0
   roi=round(100*profit/landed,1) if landed else 0
   stale=not premium.timely(state['status'].get(y,{}),now()) or v.get('research_snapshot',False)
   ident=y+'|'+vehicle_key(v)+'|'+r['id']
   picked=state['picks'].get(ident,'')
   result.append(dict(id=ident,rule_id=r['id'],yard=y,vehicle=f"{v['year']} {v['model']}",
    vin=v['vin'],inventory_ref=v.get('inventory_ref',''),row=v['row'],color=v['color'],added=v['added'],
    age=days,part=r['part'],cost=cost or 0,landed=landed,sale=m['sale'],shipping=r['shipping'],
    fees=m['fees'],reserve=m['reserve'],profit=profit,roi=roi,score=profit/(1+r['minutes']/90),
    minutes=r['minutes'],tools=['Flashlight','Phone for OEM label','Check fasteners before pulling'],
    location='Check exact OEM label on this donor',check=r['verify'],evidence=m['evidence'],
    comps=m['comps'],confirmed=m['confirmed'],count=m['repeats'],latest=max(c['sold_date'] for c in m['comps']),
    sold_url=sweep.sold_url(r['part_number']+' OEM used'),picked=picked,local_only=False,
    research_snapshot=stale,inventory_source=v.get('source',''),source_url=v.get('source_url',YARDS[y]['url']),
    catalog_price=None,official_price_url=YARDS[y].get('pricing',PRICE_URL),
    price_source='User-entered local price' if local is not None else 'Yard catalog • '+label if pair else 'Get a quote for the exact part',
    price_known=cost is not None,eligible=False,priority=False,market_verified=True,part_numbers=[r['part_number']],
    fit='Catalog match • confirm option and OEM label at the car',technical_source=r['fitment_url']))
 # Newly discovered parts can appear in the full list and VIN backups, but the
 # automated timed route needs reviewed tools, duration and removal procedure.
 return result

def premium_watchlist(s,state,day,donor_lookup=False):
 result=[]
 for r in RULES:
  if not r.get('premium') or (r.get('donor_only') and not donor_lookup): continue
  window=min(r.get('watch_days',s['fresh_comps_days']),s['fresh_comps_days'])
  comps=[c for c in state['comps'] if c['rule_id']==r['id'] and 0<=age(c['sold_date'],day)<=180]
  if s['confirmed_only']: comps=[c for c in comps if c['status']=='confirmed']
  recent=[c for c in comps if age(c['sold_date'],day)<=window]
  m=premium.market(recent,r['shipping'],s,r['return_floor'],r.get('min_net',premium.TARGET_NET))
  result.append({**r,'market':m,'recent_observations':len(recent),'sold_url':sold_link(search_terms.rule_query(r)),
   'window':window,'latest_samples':sorted(premium.usable_comps(comps),key=lambda c:c['sold_date'],reverse=True)[:3]})
 return sorted(result,key=lambda r:(bool(r['market'] and r['market']['repeats']>=premium.MIN_REPEATS),
     r['market']['checkout_cap'] if r['market'] else 0,r['market']['repeats'] if r['market'] else 0),reverse=True)

def premium_opportunities(s,state,day,donor_lookup=False):
 result=[]
 for r in premium_watchlist(s,state,day,donor_lookup):
  m=r['market']
  if not m and (s['confirmed_only'] or not s['allow_estimates']): continue
  sale=m['sale'] if m else 0
  needed=r.get('min_repeats',premium.MIN_REPEATS)
  floor=r.get('min_net',premium.TARGET_NET)
  repeated=bool(m and m['repeats']>=needed)
  evidence=m['evidence'] if m else 'Estimate only'
  for v in state['vehicles']:
   if v['yard'] not in s['selected_yards']: continue
   yard=v['yard']
   days=age(v['added'],day)
   if not 0<=days<=s['max_age']: continue
   fit=premium.model_match(v,r)
   if not fit: continue
   uncertain=fit.startswith('Verify')
   if not v['vin'] and r.get('pricekey')=='ABS PUMP': uncertain=True; fit='Verify VIN and trim in person'
   yo=yard_option(s,yard); local=yo['prices'].get(r['pricekey'])
   reference=memphis_price(state,yard,r['id']) if not r['quote'] else None
   listed=yard in LEGACY_YARDS and not r['quote'] and (r['pricekey']=='ABS PUMP' or r.get('quick') or r.get('donor_only'))
   known=local is not None or listed or reference is not None
   cost=local if local is not None else (state['prices'].get(r['pricekey'],r['cost'])+r['core']) if listed else (
     reference['base']+reference['core'] if reference else r['cost'])
   landed=round(cost*(1 if local is None and reference and reference['tax_included'] else 1+s['tax']/100),2)
   profit=round(m['available']-landed,2) if m and known else 0
   roi=round(100*profit/landed,1) if landed else 0
   stale=not premium.timely(state['status'].get(yard,{}),now()) or v.get('research_snapshot',False)
   ident=yard+'|'+vehicle_key(v)+'|'+r['id']; picked=state['picks'].get(ident,'')
   priority=repeated and known and not uncertain and not stale and profit>=max(floor,s['minimum_profit']) and roi>=s['minimum_roi']
   eligible=priority and not r.get('donor_only') and picked not in ('purchased','skip')
   hold=('Checkout quote needed' if not known else 'Verify engine or trim by VIN' if uncertain else
         'Inventory needs a fresh check' if stale else f'Need {needed} recent matching sold prices' if not repeated else
         'Below this trip’s profit / ROI hurdle' if not priority else 'Exact part label and condition must be checked')
   rows=m['comps'] if m else []
   result.append(dict(id=ident,rule_id=r['id'],yard=yard,vehicle=f"{v['year']} {v['model']}",vin=v['vin'],inventory_ref=v.get('inventory_ref',''),row=v['row'],color=v['color'],
    added=v['added'],age=days,part=r['part'],cost=cost,landed=landed,sale=sale,shipping=r['shipping'],fees=m['fees'] if m else 0,
    reserve=m['reserve'] if m else 0,profit=profit,roi=roi,score=round(profit*(.9 if evidence=='Confirmed' else .75)/(1+r['minutes']/90),3),
    minutes=r['minutes'],tools=r['tools'],location=r['location'],check=r['check'],evidence=evidence,comps=sorted(rows,key=lambda c:c['sold_date'],reverse=True),
    confirmed=m['confirmed'] if m else 0,count=len(rows),latest=max((c['sold_date'] for c in rows),default=''),sold_url=r['sold_url'],picked=picked,
    local_only=False,research_snapshot=stale,inventory_source=v.get('source',''),source_url=v.get('source_url',YARDS[yard]['url']),
    catalog_price=reference if local is None else None,official_price_url=YARDS[yard].get('pricing',PRICE_URL),
    price_source='User-entered local price' if local is not None else 'MN published catalog; verify checkout classification and core' if listed else
     'Published catalog base + core; verify warranty/fees' if reference else 'Get exact assembly quote at this yard',
    price_known=known,eligible=eligible,priority=eligible and not r.get('quick'),premium=True,quick=r.get('quick',False),market_verified=bool(m),part_numbers=r['part_numbers'],
    checkout_cap=m['checkout_cap'] if repeated else None,hold_reason=hold,fit=fit,technical_source=r.get('technical_source','')))
 return result

def mins(x): h,m=map(int,x.split(':')); return h*60+m
def clock(x): return f'{int(x)//60:02d}:{int(x)%60:02d}'
def route_url(order,s):
 return 'https://www.google.com/maps/dir/?'+urlencode({'api':1,'origin':s['origin'],'destination':s['origin'],'waypoints':'|'.join(YARDS[y]['address'] for y in order),'travelmode':'driving'})
def plan(s,ops):
 day=dt.date.fromisoformat(s['trip_date']) if s['trip_date'] else now().date()
 results=[]; selected=[y for y in s.get('selected_yards',LEGACY_YARDS) if not (y=='UAPI Texarkana' and day.weekday()==6) and y in YARDS and yard_option(s,y)['verified'] and (yard_option(s,y)['miles'] is None or yard_option(s,y)['miles']<=s.get('radius',100))]
 by_yard={y:[o for o in ops if o['yard']==y and o['eligible']] for y in selected}
 # Evaluate up to three stops among up to six selected yards, using explicit travel estimates.
 for n in range(1,min(3,len(selected))+1):
  for order in itertools.permutations(selected,n):
   start=mins(s['start']); end=mins(s['end']); first=yard_option(s,order[0]); back=yard_option(s,order[-1])['back']; current=start+first['out']; budget=s['budget']; chosen=[]; stops=[]; counts={}; viable=True
   for idx,y in enumerate(order):
    yo=yard_option(s,y)
    if y=='UAPI Texarkana' and day.weekday()==5: yo={**yo,'last_entry':min(yo['last_entry'],'14:45'),'close':min(yo['close'],'15:00')}
    current=max(current,mins(yo['open'])); rest=len(order)-idx-1; deadline=min(mins(yo['close']),end-back-rest*(s['between']+s['lunch']+15))-15
    if current>mins(yo['last_entry']) or current>=deadline: viable=False; break
    available=deadline-current; allot=available if not rest else int(available/(rest+1))
    if allot<10: viable=False; break
    candidates=sorted(by_yard[y],key=lambda o:(o.get('priority',False),o['score']),reverse=True); picks=[]; used=0; vins=set()
    for o in candidates:
     overhead=0 if vehicle_key(o) in vins else 5
     if o['landed']>budget+1e-6 or used+o['minutes']+overhead>allot or counts.get(o['rule_id'],0)>=s['max_per_rule']: continue
     budget-=o['landed']; used+=o['minutes']+overhead; counts[o['rule_id']]=counts.get(o['rule_id'],0)+1; picks.append(o); vins.add(vehicle_key(o))
    if not picks: viable=False; break
    picks.sort(key=lambda o:(int(o['row']) if o['row'].isdigit() else 99999,o['row'],vehicle_key(o),-o['score']))
    stops.append({'yard':y,**YARDS[y],'arrive':clock(current),'depart':clock(current+used+15),'minutes':used,'parts':picks})
    chosen+=picks; current+=used+15
    if rest: current+=s['between']+s['lunch']
   if not viable or current+back>end: continue
   trip=s['fuel']+sum(yard_option(s,y)['admission'] for y in order); profit=round(sum(o['profit'] for o in chosen)-trip,2); adjusted=sum(o['profit']*({'Confirmed':1,'Displayed sale':.65,'Estimate only':.35}[o['evidence']]) for o in chosen)-trip
   results.append({'order':order,'stops':stops,'depart':s['start'],'return':clock(current+back),'cost':round(sum(o['landed'] for o in chosen),2),'revenue':round(sum(o['sale'] for o in chosen),2),'profit':profit,'trip_cost':trip,'adjusted':round(adjusted,2),'tools':sorted(set(['Safety glasses','Cut-resistant gloves','Flashlight','Fastener bags','Phone + battery','Cash for gate','Weather-appropriate clothing / boots']+[t for o in chosen for t in o['tools'] if t!='None'])),'parts':len(chosen),'url':route_url(order,s),'estimated_only':sum(o['evidence']=='Estimate only' for o in chosen)})
 results.sort(key=lambda x:x['adjusted'],reverse=True)
 return {'best':results[0] if results else None,'alternatives':results[:12],'method':'Greedy risk-adjusted selection, up to three yards; user-entered travel times, no live traffic or physical yard map.','date':s['trip_date'] or now().date().isoformat()}

def yard_list_settings(s):
 # A current inventory listing is useful until the yard removes it. Arrival
 # age, drive time, duplicate limits and budget only constrain the timed route.
 return {**s,'max_age':100000,'trip_date':''}

def yard_list_opportunities(s,state):
 # The full walk list keeps specific donor matches that still need verification.
 # Lifting evidence filters here does not lift them for priced picks or routes.
 settings=yard_list_settings(s)
 strict=opportunities(settings,state,donor_lookup=True)
 if not settings['confirmed_only'] and settings['allow_estimates']: return strict
 known={o['id'] for o in strict}
 broad={**settings,'confirmed_only':False,'allow_estimates':True}
 for row in opportunities(broad,state,donor_lookup=True):
  if row['id'] in known or row['local_only'] or row['rule_id']=='generic-manual': continue
  strict.append({**row,'walk_only':True,'eligible':False,'priority':False})
 return strict

def valid_pick_id(state,key):
 if not isinstance(key,str) or len(key)>250: return False
 yard,sep,tail=key.partition('|')
 vin,sep2,_=tail.partition('|')
 if not sep or not sep2: return False
 s=region_settings(state['settings'])
 scoped={**state,'vehicles':[v for v in state['vehicles'] if v['yard']==yard and vehicle_key(v)==vin]}
 if any(o['id']==key for o in yard_list_opportunities(s,scoped)): return True
 return bool(s['trip_date']) and any(o['id']==key for o in opportunities(s,scoped))

def yard_picklist(s,ops,status):
 day=now().date()
 result={}
 for y in s['selected_yards']:
  feed=status.get(y,{})
  result[y]={'yard':y,'count':feed.get('count',0),'fresh':premium.timely(feed,now()),
             'last_success':feed.get('last_success',''),'ids':[],'quote_ids':[],'lead_ids':[],'types':0,
             'priced_vehicles':0,'lead_vehicles':0,'walk_vehicles':0,
             'missing_cost':0,'thin_sales':0,'checked':0}
 groups={y:[] for y in result}; quotes={y:[] for y in result}; leads={y:[] for y in result}
 for o in ops:
  y=o['yard']
  if y not in result or not result[y]['fresh'] or o['research_snapshot'] or o['local_only']: continue
  if o['rule_id']=='generic-manual': continue
  if o['yard_checked'] or o['picked'] in ('purchased','skip'):
   result[y]['checked']+=1; continue
  comps=[c for c in premium.usable_comps(o['comps']) if c['status']=='confirmed' or not s['confirmed_only']]
  latest=max(comps,key=lambda c:(c['sold_date'],c['status']=='confirmed',c['url']),default=None)
  if latest and o['price_known'] and (o['profit']<=0 or latest['price']<=o['cost']): continue
  needs_fit=o.get('fit','').startswith('Verify')
  within_60=sum(0<=age(c['sold_date'],day)<=60 for c in comps)
  thin=bool(latest and o['price_known'] and o['profit']<15 and within_60<2)
  if thin: result[y]['thin_sales']+=1
  if not latest or needs_fit or thin or o.get('walk_only'):
   reason=('Verify trim or option on this car' if needs_fit else
           'Not enough recent sales for this small margin' if thin else
           'No matching recent sale on file' if not latest else 'Verify exact fit and sale before buying')
   o['walk_note']=reason
   if s['confirmed_only'] and not latest: o['recent_sale']=None
   leads[y].append((not bool(latest), not bool(o.get('part_numbers')),o.get('minutes',99),o['id']))
   continue
  if not o['price_known']:
   result[y]['missing_cost']+=1
   quotes[y].append((latest['price'],o['id']))
   continue
  groups[y].append((round(latest['price']-o['cost'],2),o['profit'],o['score'],o['id'],o['rule_id']))
 for y,rows in groups.items():
  ordered=sorted(rows,key=lambda r:(-r[0],-r[1],-r[2],r[3]))
  result[y]['ids']=[r[3] for r in ordered]
  result[y]['types']=len({r[4] for r in rows})
  result[y]['quote_ids']=[pid for price,pid in sorted(quotes[y],key=lambda r:(-r[0],r[1]))]
  result[y]['lead_ids']=[r[3] for r in sorted(leads[y])]
  donors=lambda ids:{key.rsplit('|',1)[0] for key in ids}
  result[y]['priced_vehicles']=len(donors(result[y]['ids']))
  result[y]['lead_vehicles']=len(donors(result[y]['lead_ids']))
  result[y]['walk_vehicles']=len(donors(result[y]['ids']+result[y]['quote_ids']+result[y]['lead_ids']))
 return list(result.values())

def trip_readiness(s,ops,status,route):
 """Explain why a zero-route day did not route, and keep sourced leads visible."""
 yard_rows=[]
 for yard in s['selected_yards']:
  if yard not in YARDS: continue
  flags=status.get(yard,{})
  opt=yard_option(s,yard)
  yard_rows.append({'yard':yard,'count':flags.get('count',0),'last_success':flags.get('last_success',''),
                    'fresh':premium.timely(flags,now()),'verified':bool(opt['verified']),
                    'outside_radius':opt['miles'] is not None and opt['miles']>s['radius']})
 if route['best']:
  return {'yards':yard_rows,'reason':'ready','leads':[]}
 active=[o for o in ops if not o['yard_checked'] and o['picked'] not in ('purchased','skip')
         and not o['research_snapshot'] and not o['local_only'] and o['recent_sale']]
 matches=[o for o in active if o['eligible']]
 price_check=[o for o in active if not o['price_known']]
 if not any(y['fresh'] for y in yard_rows): reason='inventory'
 elif matches and not any(y['verified'] and not y['outside_radius'] and
                          any(o['yard']==y['yard'] for o in matches) for y in yard_rows):
  reason='route_settings'
 elif matches: reason='trip_limits'
 elif price_check: reason='missing_prices'
 elif active: reason='profit_rules'
 else: reason='no_sold_matches'
 # Keep this list short; these are not itinerary stops or confirmed installed parts.
 priced=matches or [o for o in active if o['price_known'] and o['recent_sale']['price']>o['cost']]
 leads=[]; seen=set()
 for o in sorted(priced,key=lambda o:(o.get('priority',False),o['profit'],str(o['row']).isdigit(),-o['age']),reverse=True):
  key=(o['yard'],o['rule_id'])
  if key in seen: continue
  seen.add(key); leads.append(o['id'])
  if len(leads)==3: break
 return {'yards':yard_rows,'reason':reason,'leads':leads,'eligible_count':len(matches)}

def day_market(s,state,ops,route,status):
 market=sweep_view(state,findings_only=True)
 ready=[o for o in ops if o['eligible']]
 ready.sort(key=lambda o:(bool(o.get('priority')),o['profit'],o['score']),reverse=True)
 # Show high-confidence leads independently of budget, hours or route verification.
 # The optimizer and the trip-pack export still use only eligible route picks.
 highlights=[o['id'] for o in ready if o.get('priority')][:5]
 watch=[o for o in ops if o.get('premium') and not o['eligible'] and o['profit']>0
        and o['count'] and not o.get('yard_checked') and o['picked'] not in ('purchased','skip')]
 watch.sort(key=lambda o:(not o.get('research_snapshot'),o['profit']),reverse=True)
 watch_by_rule={}
 for o in watch: watch_by_rule.setdefault(o['rule_id'],o['id'])
 selected_watches=list(watch_by_rule.values())[:4]
 discoveries=[f for f in market['findings'] if f['matches']]
 yards=[{'yard':y,'last_success':v.get('last_success',''),'fresh':premium.timely(v,now()),
          'count':v.get('count',0),'state':v.get('state','')}
       for y,v in status.items()]
 unverified=[y for y in s['selected_yards'] if not yard_option(s,y)['verified']]
 return {'eligible':len(ready),'route_picks':(route['best'] or {}).get('parts',0),
         'highlights':highlights,'watch_ids':selected_watches,
         'discoveries':discoveries[:6],'market_checked':market['market_checked'],
         'market_jobs':market['completed_jobs'],'yards':yards,'unverified_yards':unverified}

VIN_PROFILE_LOCK=threading.Lock()

def request_vehicle_profiles():
 # Piggyback on an authorized inventory refresh, not a page load or a new
 # scheduler. At most 300 missing/outdated VINs, six official batch calls.
 if VIN_PROFILE_LOCK.locked(): return
 def worker():
  if not VIN_PROFILE_LOCK.acquire(blocking=False): return
  try:
   import vehicle_profiles
   path=DATA/'vehicle_profiles.json'
   with LOCK:
    rows=list(STATE['vehicles'])
    live={v.get('vin') for v in rows if v.get('vin')}
   previous=load(path) if path.exists() else {}
   cached={v:item for v,item in previous.items() if v in live}
   enriched,errors=vehicle_profiles.enrich(rows,cached,limit=300)
   if enriched!=previous:
    stage=path.with_suffix('.worker.tmp')
    stage.write_text(json.dumps(enriched),encoding='utf-8');stage.replace(path)
   if errors: log(f'VIN profile check incomplete ({len(errors)} batch errors); existing profiles kept')
  except (OSError,ValueError,TypeError,AttributeError) as e:
   log('VIN profile refresh did not finish; saved cache retained: '+str(e)[:180])
  finally: VIN_PROFILE_LOCK.release()
 threading.Thread(target=worker,daemon=True).start()

def vehicle_pipeline(state,settings=None):
 # New local research/identity data are read from persistent files, no sold
 # lookups or VIN decodes are performed by a page load.
 scoped=dict(state)
 for filename,field,nested in [('vehicle_profiles.json','vehicle_profiles',None),
                               ('vehicle_research.json','vehicle_market','market')]:
  f=DATA/filename
  if f.is_file() and f.stat().st_size<8_000_000:
   try:
    value=load(f)
    scoped[field]=value.get(nested,{}) if nested else value
   except (OSError,ValueError,AttributeError): pass
 return vehicle_first.Pipeline(scoped,settings or region_settings(state['settings']),__import__(__name__))

def vehicle_detail(state,yard,ident):
 if not valid_vehicle_key(ident): raise ValueError('Choose a valid yard listing.')
 return vehicle_pipeline(state).donor(yard,ident)

def sold_freshness(state):
 """When sold-price files last loaded, whether a later check failed, and the newest sale on file."""
 day=now().date().isoformat(); newest=''
 def consider(c):
  nonlocal newest
  d=c.get('sold_date')
  if c.get('status') in ('confirmed','displayed') and isinstance(d,str) and d<=day and d>newest: newest=d
 for c in state.get('comps',[]): consider(c)
 for source in ('feed_market','phone_market','vehicle_market'):
  for entry in (state.get(source) or {}).values():
   for c in entry.get('sales',[]): consider(c)
 r=state.get('comp_refresh',{})
 # Each source is judged only against its own last success, so a recovered file never hides a broken one.
 failures=[]
 for source,label,good,bad in (('daily','Daily sold-price file','daily_success','daily_failed'),
                              ('market','Researched sold-price file','market_success','market_failed'),
                              ('import','Sold-price import','success','import_failed')):
  failed=r.get(bad) or ''
  if failed and failed>(r.get(good) or ''): failures.append({'source':source,'label':label,'failed':failed,'last_good':r.get(good) or ''})
 checked=max(r.get(k) or '' for k in ('success','daily_success','market_success'))
 latest=max(failures,key=lambda f:f['failed'],default=None)
 return {'checked':checked,'failures':failures,'failed':latest['failed'] if latest else '',
         'failure':(latest['label']+' could not be read') if latest else '','newest_sale':newest}

def view(state=None):
 state=STATE if state is None else state
 with LOCK:
  s=region_settings(state['settings'])
  selected=set(s['selected_yards'])
  vehicles=[v for v in state['vehicles'] if v['yard'] in selected]
  scoped={**state,'vehicles':vehicles}
  route_ops=opportunities(s,scoped)
  p=plan(s,route_ops)
  ops=yard_list_opportunities(s,scoped)
  by_id={o['id']:o for o in ops}
  route_eligible={o['id'] for o in route_ops if o['eligible']}
  for o in ops: o['route_eligible']=o['id'] in route_eligible
  # Opportunities can still open targets from any dated route.
  ops+= [o for o in route_ops if o['id'] not in by_id]
  status={y:state['status'].get(y,{'state':'Awaiting first scan','count':0,'last_success':''}) for y in s['selected_yards'] if y in YARDS}
  catalog={y:{**v,'options':yard_option(s,y)} for y,v in YARDS.items() if y in selected}
  return {'vehicle_first':vehicle_pipeline(state,s).summary(),'sold_freshness':sold_freshness(state),'yard_checks':list(state.get('yard_checks',{}).values()),'trip_readiness':trip_readiness(s,route_ops,status,p),'yard_picklist':yard_picklist(s,[o for o in ops if o['id'] in by_id],status),'day_market':day_market(s,state,route_ops,p,status),'comp_refresh':{**state.get('comp_refresh',{}),'configured':bool(DAILY_COMP_FEED or STATE['settings']['comps_feed'] or (DATA/'sold_comps.csv').exists()),'running':COMP_LOCK.locked()},'trip_cities':TRIP_CITIES,'settings':s,'vehicles':vehicles,'opportunities':ops,'premium_watchlist':premium_watchlist(s,state,dt.date.fromisoformat(s['trip_date']) if s['trip_date'] else now().date()),'plan':p,'status':status,'catalog':catalog,'local_price_catalogs':{y:{'url':LOCAL_CATALOGS[y]['url'],'date':state.get('memphis_price_catalogs',{}).get(y,{}).get('date',LOCAL_CATALOGS[y]['date']),'mapped_rules':len(LOCAL_CATALOGS[y]['map'])} for y in selected if y in LOCAL_CATALOGS},'states':STATE_NAMES,'pricekeys':sorted({r['pricekey'] for r in RULES}),'pricing_status':state['pricing_status'] if selected&set(LEGACY_YARDS) else 'Published local catalog references with core included when mapped. Unmatched parts require local prices. Check official checkout fees.','log':state['log'][:30],'running':RUNNING,'last_scan':state['scan_at'],'comps':state['comps'],'rules':RULES,'ledger':state['ledger'],'today':now().date().isoformat(),'sources':{**{k:v['url'] for k,v in catalog.items()},'directory':DIRECTORY+'/locations','official_inventory':'https://upullrparts.com/inventory/' if selected&set(LEGACY_YARDS) else '', 'pricing':PRICE_URL if selected&set(LEGACY_YARDS) else ''}}

def sweep_view(state, findings_only=False):
 s=region_settings(state['settings'])
 market=with_video_seeds(state.get('sweep_market',{}))
 selected=set(s['selected_yards'])
 rows=[v for v in state['vehicles'] if v['yard'] in selected]
 def matcher(v,r): return bool(premium.model_match(v,r)) if r.get('premium') else match(v,r)
 day=now().date()
 counts,exact,discovery=({},[],[]) if findings_only else sweep.rollup(rows,RULES,state['comps'],state['status'],market,day,s['max_age'],matcher)
 jobs=[j for j in discovery if j['kind']=='video'][:36]+exact[:72]+[j for j in discovery if j['kind']=='category'][:108]
 for j in jobs: j['sold_url']=sweep.sold_url(j['query'])
 findings=[]
 for r in market.get('discoveries',[]):
  hit=[v for v in rows if 0<=age(v['added'],day)<=s['max_age'] and sweep.matches_discovery(v,r)]
  comps=[c for c in r['sales'] if 0<=age(c['sold_date'],day)<=s['fresh_comps_days'] and
         (not s['confirmed_only'] or c['status']=='confirmed')]
  m=premium.market(comps,r['shipping'],s,10)
  options=[]
  for v in sorted(hit,key=lambda v:v['added'],reverse=True)[:8]:
   y=v['yard']
   local=yard_option(s,y)['prices'].get(r['yard_label']) if r['yard_label'] else None
   posted=state['prices'].get(r['yard_label']) if r['yard_label'] and y in LEGACY_YARDS else None
   price_snapshot=market.get('yard_prices',{}).get(y,{}).get(r['yard_label'])
   if posted is None and price_snapshot: posted=price_snapshot[0]+(price_snapshot[1] or 0)
   cost=local if local is not None else posted
   landed=round(cost*(1+s['tax']/100),2) if cost is not None else None
   # Yard catalog categories may not cover all options in a complete assembly.
   net=round(m['available']-landed,2) if m and m['repeats']>=3 and landed is not None else None
   options.append(dict(cost=cost,yard=y,row=v['row'],vin=v['vin'],inventory_ref=v.get('inventory_ref',''),vehicle=f"{v['year']} {v['model']}",added=v['added'],
    source_url=v.get('source_url',YARDS[y]['url']),landed=landed,net=net,
    price_note='User-entered checkout estimate' if local is not None else
     'Catalog estimate incl. stated core; verify fees' if price_snapshot and price_snapshot[1] is not None else
     'Catalog cost may not include core/fees' if posted is not None else 'Get a yard quote'))
  findings.append({**r,'market':{k:v for k,v in m.items() if k!='comps'} if m else None,
    'matching_donors':len(hit),'matches':options,'sold_url':sweep.sold_url(r['make']+' '+r['model']+' '+r['part_number']+' OEM used')})
 findings.sort(key=lambda x:(bool(x['matching_donors']),bool(x['market'] and x['market']['repeats']>=3),
   x['market']['checkout_cap'] if x['market'] else 0),reverse=True)
 creators={c['url']:c for c in SWEEP_CREATOR_LEADS+market.get('creator_sources',[])}
 return {'coverage':counts,'jobs':jobs,'findings':findings,'creators':list(creators.values()),
   'market_checked':market.get('checked'),'scanned_yards':market.get('scanned_yards',{}),'completed_jobs':len(market.get('checked_jobs',{})),'as_of':day.isoformat()}

def validated_settings(p, current):
 with LOCK:
  s=region_settings(current)
  for k,v in p.items():
   if k not in DEFAULTS: continue
   if isinstance(DEFAULTS[k],bool):
    if not isinstance(v,bool): raise ValueError('Boolean required: '+k)
    s[k]=v
   elif isinstance(DEFAULTS[k],(float,int)):
    ranges={'interval_hours':(1,168),'tax':(0,30),'fee':(0,50),'return_reserve':(0,50),'max_age':(1,3650),'max_per_rule':(1,20),'fresh_comps_days':(1,1095),'sold_days':(30,90),'minimum_roi':(0,1000),'budget':(0,50000),'minimum_profit':(0,5000)}
    n=valid_number(v,*ranges.get(k,(0,2000))); s[k]=int(n) if isinstance(DEFAULTS[k],int) else n
   else: s[k]=str(v)[:1000]
  for k in ('start','end','open','close','last_entry'):
   if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s[k]): raise ValueError('Invalid time: '+k)
  if not mins(s['start'])<mins(s['end']) or not mins(s['open'])<=mins(s['last_entry'])<=mins(s['close']): raise ValueError('Invalid trip/yard time window')
  if s['trip_date']: s['trip_date']=iso_date(s['trip_date'])
  if s['comps_feed'] and urlparse(s['comps_feed']).scheme!='https': raise ValueError('Feed must be an authorized HTTPS CSV endpoint')
  return s

def update_settings(p):
 with LOCK:
  STATE['settings']=validated_settings(p,STATE['settings']); save()

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def send(self,data,typ='application/json; charset=utf-8',code=200,filename=None):
  if not isinstance(data,(str,bytes)): data=json.dumps(data,ensure_ascii=False)
  if isinstance(data,str): data=data.encode()
  state_json=urlparse(self.path).path=='/api/state' and code==200 and len(data)>=65536
  encodings=[x.strip().lower() for x in self.headers.get('Accept-Encoding','').split(',')]
  allows_gzip=any(x.split(';')[0].strip()=='gzip' and not re.search(r';\s*q=0(?:\.0*)?$',x) for x in encodings)
  if state_json and allows_gzip: data=gzip.compress(data,compresslevel=3,mtime=0)
  self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
  if state_json: self.send_header('Vary','Accept-Encoding')
  if state_json and allows_gzip: self.send_header('Content-Encoding','gzip')
  if filename: self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
  self.end_headers(); self.wfile.write(data)
 def do_GET(self):
  path=urlparse(self.path).path
  if path=='/': self.send((ROOT/'dashboard.html').read_text(encoding='utf-8'),'text/html; charset=utf-8')
  elif path in ('/manifest.webmanifest','/sw.js','/icon-192.png','/icon-512.png','/apple-touch-icon.png'):
   types={'.webmanifest':'application/manifest+json','.js':'application/javascript; charset=utf-8','.png':'image/png'}
   f=ROOT/path.lstrip('/'); self.send(f.read_bytes(),types[f.suffix])
  elif path=='/api/vehicle-parts':
   from urllib.parse import parse_qs
   q=parse_qs(urlparse(self.path).query)
   try: self.send(vehicle_detail(STATE,q.get('yard',[''])[0],q.get('id',[''])[0]))
   except ValueError as e: self.send({'error':str(e)},code=400)
   except LookupError as e: self.send({'error':str(e)},code=404)
  elif path=='/api/vehicle-research':
   self.serve_vehicle_research(STATE)
  elif path=='/api/state': self.send(view())
  elif path=='/api/export': self.send(view(),filename='flipper-snapshot.json')
  else: self.send({'error':'Not found'},code=404)
 def serve_vehicle_research(self,state):
  from urllib.parse import parse_qs
  q=parse_qs(urlparse(self.path).query,keep_blank_values=True)
  try: self.send(research_list.page(vehicle_pipeline(state),q))
  except ValueError as e: self.send({'error':str(e)},code=400)
 def do_POST(self):
  try:
   # Hosted handler validates origin before calling this method.
   if not self.headers.get('Content-Type','').startswith('application/json'): raise ValueError('JSON required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=3_000_000: raise ValueError('Invalid body size')
   p=json.loads(self.rfile.read(n)); path=urlparse(self.path).path
   if path=='/api/settings': update_settings(p)
   elif path=='/api/refresh':
    if RUNNING: return self.send({'error':'An inventory scan is already running.'},code=409)
    with LOCK:
     targets=list(region_settings(STATE['settings'])['selected_yards'])
     current=now()
     due=[y for y in targets if not STATE['scan_attempts'].get(y) or
          (current-dt.datetime.fromisoformat(STATE['scan_attempts'][y])).total_seconds()>=COMP_TTL]
    if not due: return self.send({'error':'This city was checked in the last 10 minutes. See Monitor for the result.'},code=429)
    threading.Thread(target=refresh,args=(due,),kwargs={'manual':True},daemon=True).start()
   elif path=='/api/comps':
    if 'csv' in p: count=import_comps(p['csv'])
    else:
     r=normalize_comp(p); output=io.StringIO(); w=csv.DictWriter(output,fieldnames=list(r)); w.writeheader(); w.writerow(r); count=import_comps(output.getvalue())
    log(f'Imported {count} sold comparable(s)')
   elif path=='/api/vehicle-sales':
    return self.send({'ok':True,'count':store_owner_phone_sales(p)})
   elif path=='/api/vehicle-estimate':
    return self.send({'ok':True,'saved':store_owner_phone_sales(p,phone_estimates)})
   elif path=='/api/yard-check':
    with LOCK:
     updated={'yard_checks':STATE.get('yard_checks',{})}
     record_yard_check(updated,STATE,p)
     old=STATE.get('yard_checks',{})
     STATE['yard_checks']=updated['yard_checks']
     try: save()
     except OSError:
      STATE['yard_checks']=old
      raise
   elif path=='/api/pick':
    if p['status'] not in ('','found','purchased','skip'): raise ValueError('Unknown status')
    with LOCK:
     if not valid_pick_id(STATE,p['id']): raise ValueError('Unknown opportunity')
     STATE['picks'][p['id']]=p['status']; save()
   elif path=='/api/ledger':
    with LOCK:
     row={'date':iso_date(p['date']),'part':str(p['part'])[:300],'cost':valid_number(p['cost'],0,100000),'sale':valid_number(p['sale'],0,100000),'shipping':valid_number(p['shipping'],0,100000),'fees':valid_number(p['fees'],0,100000),'other':valid_number(p.get('other',0),0,100000)}
     row['profit']=round(row['sale']-row['cost']-row['shipping']-row['fees']-row['other'],2); STATE['ledger'].append(row); save()
   else: self.send({'error':'Not found'},code=404); return
   self.send({'ok':True})
  except Exception as e: self.send({'error':str(e)},code=400)

def seed_premium_inventory():
 evidence=load(ROOT/'premium_inventory.json')
 checked=evidence['checked_at']
 known={(v['yard'],v['vin']) for v in STATE['vehicles']}
 for v in evidence['vehicles']:
  latest=STATE['status'].get(v['yard'],{}).get('last_success','')
  if latest and latest>=checked: continue
  if (v['yard'],v['vin']) not in known:
   STATE['vehicles'].append({**v,'research_snapshot':True})

def seed_memphis_research():
 # Do not overwrite a complete snapshot or resurrect removed VINs after a successful scan.
 rows=load(ROOT/'memphis_research.json')
 for yard in MEMPHIS_YARDS:
  status=STATE['status'].get(yard,{})
  if status.get('last_success'): continue
  existing={(v['yard'],v['vin']) for v in STATE['vehicles']}
  for v in rows:
   if v['yard']==yard and (yard,v['vin']) not in existing:
    STATE['vehicles'].append(v)
  count=sum(v['yard']==yard for v in STATE['vehicles'])
  if count:
   STATE['status'][yard]={**status,'state':'Dated research snapshot (partial; verify availability)','count':count,'last_success':''}

STATE['settings']=region_settings(STATE['settings'])
if not STATE.get('safe_inventory_dedupe_v1'):
 for zone,status in STATE['status'].items():
  if 'failed' in status['state'].lower(): STATE['scan_attempts'].pop(zone,None)
 STATE['safe_inventory_dedupe_v1']=True
seed_memphis_research()
seed_premium_inventory()
# Dated public sold-page observations. Displayed price, not guaranteed accepted offer.
RESEARCH_COMPS=[
 ('srx-hid','2026-10-27',299.99,'158180191060','Right HID OEM; displayed sold price, offer possible.'),
 ('q50-adaptive-led','2026-11-08',299.95,'278445606578','Left adaptive LED OEM; displayed sold price, exclude shipping.'),
 ('q50-tail','2026-09-14',65.00,'158157388563','Outer right OEM; displayed sold price.'),
 ('gm-z71-cluster','2026-09-11',99.95,'287136514149','Z71 carbon cluster, 214153 miles; displayed sold price.'),
 ('lex-gs-nav','2026-09-02',449.00,'234536384888','Complete 2007 navigation/radio/climate assembly; historical observation outside default 90-day window.')
]
known={(c['rule_id'],c.get('url','').split('?')[0].rstrip('/')) for c in STATE['comps']}
for rid,date,price,item,notes in RESEARCH_COMPS:
 url='https://www.ebay.com/itm/'+item
 if (rid,url) not in known and rid in {r['id'] for r in RULES}:
  STATE['comps'].append(dict(rule_id=rid,sold_date=date,price=price,url=url,status='displayed',notes=notes))

for filename in ('premium_comps.csv','quick_comps.csv','donor_comps.csv','yard_list_comps.csv'):
 if not (ROOT/filename).exists(): continue
 for row in csv.DictReader(io.StringIO((ROOT/filename).read_text(encoding='utf-8'))):
  c=normalize_comp(row)
  if (c['rule_id'],c['url']) not in known: STATE['comps'].append(c)

if __name__=='__main__':
 raise SystemExit('Use python hosted.py for authenticated web service.')
