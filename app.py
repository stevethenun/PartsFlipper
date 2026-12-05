"""Used Parts Flipper — local, single-user dashboard. Python 3.10+, no dependencies."""
import argparse, csv, datetime as dt, io, json, math, os, re, statistics, threading, time
from pathlib import Path
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlparse
from urllib.robotparser import RobotFileParser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
try: TZ=ZoneInfo('America/Chicago')
except ZoneInfoNotFoundError: TZ=dt.datetime.now().astimezone().tzinfo
now=lambda: dt.datetime.now(TZ)
YARDS={
 'East Bethel':{'address':'20418 Highway 65 NE, East Bethel, MN 55011, USA','phone':'763-434-5229','slug':'u-pull-r-parts-east-bethel'},
 'Rosemount':{'address':'2985 160th Street W, Rosemount, MN 55068, USA','phone':'651-322-1800','slug':'u-pull-r-parts-rosemount'}}
BASE='https://junkyardinventory.com/u-pull-r-parts/'
PRICE_URL='https://upullrparts.com/part-pricing/'
DEFAULTS={'origin':'Cameron, Wisconsin, USA','budget':300,'tax':7.5,'fee':13.6,'order_fee':.4,'return_reserve':8,'minimum_profit':15,'minimum_roi':40,'max_age':30,'max_per_rule':2,'fresh_comps_days':90,'allow_estimates':True,'confirmed_only':False,'start':'06:30','end':'19:00','out_east':150,'out_rose':150,'between':65,'back_east':150,'back_rose':150,'fuel':45,'admission':3.18,'lunch':30,'interval_hours':6,'monitor':False,'last_entry':'16:30','open':'09:00','close':'17:00','comps_feed':'','trip_date':''}
LOCK=threading.RLock(); SCAN=threading.Lock(); RUNNING=False

def load(p): return json.loads(p.read_text(encoding='utf-8'))
RULES=load(ROOT/'rules.json')
STATEFILE=DATA/'state.json'
def initial():
 return {'settings':DEFAULTS.copy(),'vehicles':load(ROOT/'seed_inventory.json'),'comps':load(ROOT/'seed_comps.json'),'prices':{},'status':{y:{'state':'Research snapshot (partial)','count':0,'last_success':''} for y in YARDS},'pricing_status':'Published baseline prices; not yet refreshed','log':[],'scan_at':'','picks':{},'ledger':[]}
STATE=load(STATEFILE) if STATEFILE.exists() else initial()
STATE['settings']={**DEFAULTS,**STATE.get('settings',{})}
STATE.setdefault('ledger',[])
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
def fetch(url, robots=True, headers=None):
 u=urlparse(url)
 if u.scheme!='https' or not u.hostname: raise ValueError('HTTPS required')
 if robots:
  rp=RobotFileParser(); rp.set_url(f'{u.scheme}://{u.netloc}/robots.txt')
  try:
   with urlopen(Request(rp.url,headers={'User-Agent':USER_AGENT}),timeout=12) as f: rp.parse(f.read(256000).decode('utf-8','replace').splitlines())
  except Exception as e:
   if getattr(e,'code',None)!=404: raise RuntimeError('Cannot verify robots.txt: '+str(e))
   rp.parse([])
  if not rp.can_fetch(USER_AGENT,url): raise PermissionError('Source robots.txt disallows this request')
 with urlopen(Request(url,headers={'User-Agent':USER_AGENT,**(headers or {})}),timeout=25) as f:
  b=f.read(8_000_001)
  if len(b)>8_000_000: raise ValueError('Response too large')
  return b.decode('utf-8','replace')

def iso_date(s):
 for fmt in ('%Y-%m-%d','%m/%d/%Y','%m/%d/%y'):
  try: return dt.datetime.strptime(s.strip(),fmt).date().isoformat()
  except ValueError: pass
 raise ValueError('Invalid date '+s)

def parse_inventory(html,yard):
 p=Tables(); p.feed(html); rows=[]
 for r in p.rows:
  if len(r)<7 or not re.fullmatch(r'\d{4}',r[0]) or not re.fullmatch(r'[A-HJ-NPR-Z0-9]{17}',r[5].upper()): continue
  try: added=iso_date(r[6])
  except ValueError: continue
  rows.append(dict(yard=yard,year=int(r[0]),make='' if r[1] in ('—','-','') else r[1],model=r[2],color=r[3],row=r[4],vin=r[5].upper(),added=added,source='JunkyardInventory.com'))
 text=' '.join(p.text)
 pages=re.search(r'Page\s+(\d+)\s+of\s+(\d+)\s*[·•]?\s*([\d,]+)\s+vehicles total',text,re.I)
 count=re.search(r'([\d,]+)\s+of\s+([\d,]+)\s+vehicles',text,re.I)
 total=int(pages[3].replace(',','')) if pages else int(count[2].replace(',','')) if count else None
 n=int(pages[2]) if pages else math.ceil(total/100) if total is not None else None
 return rows,n,total

def scan_yard(yard):
 url=BASE+YARDS[yard]['slug']; rows,pages,total=parse_inventory(fetch(url),yard)
 if not rows or pages is None or total is None or pages>60: raise ValueError('Unexpected inventory layout/count; retained previous snapshot')
 for page in range(2,pages+1):
  time.sleep(1.1)
  new,n,t=parse_inventory(fetch(url+'?'+urlencode({'page':page})),yard)
  if not new or t!=total: raise ValueError('Inventory changed while paging; try next scan')
  rows+=new
 unique={r['vin']:r for r in rows}
 if len(unique)!=total: raise ValueError(f'Incomplete snapshot: {len(unique)} unique of {total}; no replacement')
 return list(unique.values())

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

def normalize_comp(r):
 rid=str(r['rule_id']).strip(); date=iso_date(str(r['sold_date'])); status=str(r.get('status','confirmed')).strip().lower(); url=str(r.get('url','')).strip()
 if rid not in {x['id'] for x in RULES}: raise ValueError('Unknown rule: '+rid)
 if status not in ('confirmed','displayed','offer_unknown'): raise ValueError('Invalid status: '+status)
 if date>now().date().isoformat(): raise ValueError('Sale date is in the future')
 if url and urlparse(url).scheme not in ('http','https'): raise ValueError('Invalid source URL')
 return dict(rule_id=rid,sold_date=date,price=valid_number(r['price'],.01,100000),url=url,status=status,notes=str(r.get('notes',''))[:500])

def import_comps(text):
 reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
 if not {'rule_id','sold_date','price','status','url'}<=set(reader.fieldnames or []): raise ValueError('Required columns: rule_id,sold_date,price,status,url (notes optional)')
 rows=[normalize_comp(r) for r in reader]
 if not rows: raise ValueError('Empty import')
 with LOCK:
  # Dedupe by listing URL (per rule), or by price/date/notes without URL.
  key=lambda r:(r['rule_id'],r['url'].rstrip('/').split('?')[0]) if r['url'] else (r['rule_id'],r['sold_date'],r['price'],r['notes'])
  d={key(r):r for r in STATE['comps']}
  for r in rows: d[key(r)]=r
  STATE['comps']=list(d.values()); save()
 return len(rows)

def refresh():
 global RUNNING
 if not SCAN.acquire(blocking=False): return
 RUNNING=True
 try:
  with LOCK: opts=STATE['settings'].copy(); STATE['scan_at']=now().isoformat(); save()
  if opts['monitor']:
   for yard in YARDS:
    try:
     rows=scan_yard(yard)
     with LOCK:
      old={v['vin'] for v in STATE['vehicles'] if v['yard']==yard}; fresh={v['vin'] for v in rows}
      STATE['vehicles']=[v for v in STATE['vehicles'] if v['yard']!=yard]+rows
      STATE['status'][yard]={'state':'Full snapshot retrieved','count':len(rows),'last_success':now().isoformat(),'new':len(fresh-old),'removed':len(old-fresh)}; save()
     log(f'{yard}: {len(rows)} vehicles; {len(fresh-old)} newly observed, {len(old-fresh)} no longer listed')
    except Exception as e:
     with LOCK: STATE['status'][yard]['state']='Refresh failed — previous data retained'; save()
     log(f'{yard}: {e}')
   try:
    prices=parse_prices(fetch(PRICE_URL))
    with LOCK: STATE['prices'].update(prices); STATE['pricing_status']=f'{len(prices)} labels refreshed {now().isoformat(timespec="minutes")}'; save()
    log(f'Updated {len(prices)} catalog prices')
   except Exception as e: log('Pricing refresh: '+str(e))
  else: log('Inventory monitoring disabled in settings; no website requests')
  try:
   inbox=DATA/'sold_comps.csv'
   if inbox.exists(): log(f'Local comp feed: {import_comps(inbox.read_text(encoding="utf-8-sig"))} rows processed')
   if opts['comps_feed']:
    headers={}; token=os.getenv('FLIPPER_FEED_TOKEN')
    if token: headers['Authorization']='Bearer '+token
    log(f'Authorized sold feed: {import_comps(fetch(opts["comps_feed"],robots=False,headers=headers))} rows processed')
  except Exception as e: log('Sold feed: '+str(e))
 finally: RUNNING=False; SCAN.release()

def scheduler():
 while True:
  with LOCK: stamp=STATE['scan_at']; enabled=STATE['settings']['monitor'] or bool(STATE['settings']['comps_feed']) or (DATA/'sold_comps.csv').exists(); hours=STATE['settings']['interval_hours']
  if enabled and (not stamp or (now()-dt.datetime.fromisoformat(stamp)).total_seconds()>=hours*3600): refresh()
  time.sleep(20)

def match(v,r):
 if not r['years'][0]<=v['year']<=r['years'][1]: return False
 if r['model']=='*': return True
 text=' '.join([v.get('make',''),v['model']]).upper()
 return any(re.search(r'(?<![A-Z0-9])'+re.escape(m)+r'(?![A-Z0-9])',text) for m in r['model'].split('|'))

def sold_link(q): return 'https://www.ebay.com/sch/i.html?'+urlencode({'_nkw':q,'LH_Sold':1,'LH_Complete':1,'_sop':13})
def age(date,day): return (day-dt.date.fromisoformat(date)).days

def opportunities(s):
 # Dates are anchored to current trip date, never count future observations.
 day=dt.date.fromisoformat(s['trip_date']) if s['trip_date'] else now().date()
 result=[]
 for v in STATE['vehicles']:
  days=age(v['added'],day)
  if days<0 or days>s['max_age']: continue
  for r in RULES:
   if not match(v,r): continue
   comps=[c for c in STATE['comps'] if c['rule_id']==r['id'] and 0<=age(c['sold_date'],day)<=s['fresh_comps_days']]
   confirmed=[c for c in comps if c['status']=='confirmed']; displayed=[c for c in comps if c['status']=='displayed']; usable=confirmed or displayed
   if usable:
    median=statistics.median(c['price'] for c in usable); sale=round(median*(.95 if len(confirmed)>=3 else .85 if confirmed else .8),2); evidence='Confirmed' if confirmed else 'Displayed sale'; confidence=1 if len(confirmed)>=3 else .82 if confirmed else .60
   else: sale=r['estimate']; evidence='Estimate only'; confidence=.35
   if s['confirmed_only'] and not confirmed: continue
   if not s['allow_estimates'] and not usable: continue
   cost=STATE['prices'].get(r['pricekey'],r['cost']); landed=round(cost*(1+s['tax']/100),2); fee=round(sale*s['fee']/100+s['order_fee'],2); reserve=round(sale*s['return_reserve']/100,2)
   profit=round(sale-landed-r['shipping']-fee-reserve,2); roi=round(100*profit/landed,1)
   score=round(profit/max(5,r['minutes'])*confidence*(1+max(0,7-days)*.04),3)
   ident=v['yard']+'|'+v['vin']+'|'+r['id']; query=r['query'] if r['model']!='*' else f"{v['year']} {v['model']} owner manual OEM"
   picked=STATE['picks'].get(ident,'')
   result.append(dict(id=ident,rule_id=r['id'],yard=v['yard'],vehicle=f"{v['year']} {v['model']}",vin=v['vin'],row=v['row'],color=v['color'],added=v['added'],age=days,part=r['part'],cost=cost,landed=round(landed,2),sale=sale,shipping=r['shipping'],fees=round(fee,2),reserve=round(reserve,2),profit=profit,roi=roi,score=score,minutes=r['minutes'],tools=r['tools'],location=r['location'],check=r['check'],evidence=evidence,comps=sorted(comps,key=lambda x:x['sold_date'],reverse=True),confirmed=len(confirmed),count=len(usable),latest=max((c['sold_date'] for c in usable),default=''),sold_url=sold_link(query),picked=picked,price_source='Refreshed label' if r['pricekey'] in STATE['prices'] else 'Baseline / verify checkout',eligible=profit>=s['minimum_profit'] and roi>=s['minimum_roi'] and picked not in ('purchased','skip')))
 return sorted(result,key=lambda x:(x['eligible'],x['score']),reverse=True)

def mins(x): h,m=map(int,x.split(':')); return h*60+m
def clock(x): return f'{int(x)//60:02d}:{int(x)%60:02d}'
def route_url(order,s):
 return 'https://www.google.com/maps/dir/?'+urlencode({'api':1,'origin':s['origin'],'destination':s['origin'],'waypoints':'|'.join(YARDS[y]['address'] for y in order),'travelmode':'driving'})
def plan(s,ops):
 # Evaluate both orders and each single yard. Greedy risk-adjusted selection with shared constraints.
 results=[]
 for order in [('East Bethel',),('Rosemount',),('East Bethel','Rosemount'),('Rosemount','East Bethel')]:
  start=mins(s['start']); end=mins(s['end']); opening=mins(s['open']); close=mins(s['close']); last=mins(s['last_entry']); back=s['back_east'] if order[-1]=='East Bethel' else s['back_rose']; out=s['out_east'] if order[0]=='East Bethel' else s['out_rose']
  current=max(start+out,opening); deadline=min(close,end-back)-15
  budget=s['budget']; chosen=[]; stops=[]; counts={}; viable=True
  for idx,y in enumerate(order):
   if current>last or current>=deadline: viable=False; break
   rest=len(order)-idx-1; available=deadline-current-rest*(s['between']+s['lunch']+15)
   allot=available if not rest else int(available*.58)
   if allot<10: viable=False; break
   candidates=[o for o in ops if o['yard']==y and o['eligible']]; picks=[]; used=0; vins=set()
   for o in candidates:
    overhead=0 if o['vin'] in vins else 5
    if o['landed']>budget+1e-6 or used+o['minutes']+overhead>allot or counts.get(o['rule_id'],0)>=s['max_per_rule']: continue
    budget-=o['landed']; used+=o['minutes']+overhead; counts[o['rule_id']]=counts.get(o['rule_id'],0)+1; picks.append(o); vins.add(o['vin'])
   if not picks: viable=False; break
   # Cluster numerically by row; within a vehicle, highest score first. No yard layout claim.
   picks.sort(key=lambda o:(int(o['row']) if o['row'].isdigit() else 99999,o['row'],o['vin'],-o['score']))
   stops.append({'yard':y,**YARDS[y],'arrive':clock(current),'depart':clock(current+used+15),'minutes':used,'parts':picks})
   chosen+=picks; current+=used+15
   if rest: current+=s['between']+s['lunch']
  if not viable or current+back>end: continue
  trip=s['fuel']+s['admission']*len(order); profit=round(sum(o['profit'] for o in chosen)-trip,2); adjusted=sum(o['profit']*({'Confirmed':1,'Displayed sale':.65,'Estimate only':.35}[o['evidence']]) for o in chosen)-trip
  results.append({'order':order,'stops':stops,'depart':s['start'],'return':clock(current+back),'cost':round(sum(o['landed'] for o in chosen),2),'revenue':round(sum(o['sale'] for o in chosen),2),'profit':profit,'trip_cost':trip,'adjusted':round(adjusted,2),'tools':sorted(set(['Safety glasses','Cut-resistant gloves','Flashlight','Fastener bags','Phone + battery','Cash for gate','Warm clothing / boots']+[t for o in chosen for t in o['tools'] if t!='None'])),'parts':len(chosen),'url':route_url(order,s),'estimated_only':sum(o['evidence']=='Estimate only' for o in chosen)})
 results.sort(key=lambda x:x['adjusted'],reverse=True)
 return {'best':results[0] if results else None,'alternatives':results,'method':'Greedy risk-adjusted profit within time, budget, arrival cutoffs and duplicate caps; no live traffic or physical yard map.','date':s['trip_date'] or now().date().isoformat()}

def view():
 with LOCK:
  s=STATE['settings'].copy(); ops=opportunities(s); p=plan(s,ops)
  return {'settings':s,'vehicles':STATE['vehicles'],'opportunities':ops,'plan':p,'status':STATE['status'],'pricing_status':STATE['pricing_status'],'log':STATE['log'][:30],'running':RUNNING,'last_scan':STATE['scan_at'],'comps':STATE['comps'],'rules':RULES,'ledger':STATE['ledger'],'today':now().date().isoformat(),'sources':{**{k:BASE+v['slug'] for k,v in YARDS.items()},'official_inventory':'https://upullrparts.com/inventory/','pricing':PRICE_URL}}

def update_settings(p):
 with LOCK:
  s=STATE['settings'].copy()
  for k,v in p.items():
   if k not in DEFAULTS: continue
   if isinstance(DEFAULTS[k],bool):
    if not isinstance(v,bool): raise ValueError('Boolean required: '+k)
    s[k]=v
   elif isinstance(DEFAULTS[k],(float,int)):
    ranges={'interval_hours':(1,168),'tax':(0,30),'fee':(0,50),'return_reserve':(0,50),'max_age':(1,3650),'max_per_rule':(1,20),'fresh_comps_days':(1,1095),'minimum_roi':(0,1000),'budget':(0,50000),'minimum_profit':(0,5000)}
    n=valid_number(v,*ranges.get(k,(0,2000))); s[k]=int(n) if isinstance(DEFAULTS[k],int) else n
   else: s[k]=str(v)[:1000]
  for k in ('start','end','open','close','last_entry'):
   if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s[k]): raise ValueError('Invalid time: '+k)
  if not mins(s['start'])<mins(s['end']) or not mins(s['open'])<=mins(s['last_entry'])<=mins(s['close']): raise ValueError('Invalid trip/yard time window')
  if s['trip_date']: s['trip_date']=iso_date(s['trip_date'])
  if s['comps_feed'] and urlparse(s['comps_feed']).scheme!='https': raise ValueError('Feed must be an authorized HTTPS CSV endpoint')
  STATE['settings']=s; save()

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def send(self,data,typ='application/json; charset=utf-8',code=200,filename=None):
  if not isinstance(data,(str,bytes)): data=json.dumps(data,ensure_ascii=False)
  if isinstance(data,str): data=data.encode()
  self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
  if filename: self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
  self.end_headers(); self.wfile.write(data)
 def do_GET(self):
  path=urlparse(self.path).path
  if path=='/': self.send((ROOT/'dashboard.html').read_text(encoding='utf-8'),'text/html; charset=utf-8')
  elif path in ('/manifest.webmanifest','/sw.js','/icon-192.png','/icon-512.png','/apple-touch-icon.png'):
   types={'.webmanifest':'application/manifest+json','.js':'application/javascript; charset=utf-8','.png':'image/png'}
   f=ROOT/path.lstrip('/'); self.send(f.read_bytes(),types[f.suffix])
  elif path=='/api/state': self.send(view())
  elif path=='/api/export': self.send(view(),filename='flipper-snapshot.json')
  else: self.send({'error':'Not found'},code=404)
 def do_POST(self):
  try:
   # Local single-user UI; reject cross-origin browser writes.
   origin=self.headers.get('Origin'); host=self.headers.get('Host')
   if origin and urlparse(origin).netloc!=host:
    forwarded=self.headers.get('X-Forwarded-Host','')
    if self.client_address[0] not in ('127.0.0.1','::1') or urlparse(origin).netloc!=forwarded or self.headers.get('Sec-Fetch-Site')!='same-origin': raise ValueError('Cross-origin write blocked')
   if not self.headers.get('Content-Type','').startswith('application/json'): raise ValueError('JSON required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=3_000_000: raise ValueError('Invalid body size')
   p=json.loads(self.rfile.read(n)); path=urlparse(self.path).path
   if path=='/api/settings': update_settings(p)
   elif path=='/api/refresh': threading.Thread(target=refresh,daemon=True).start()
   elif path=='/api/comps':
    if 'csv' in p: count=import_comps(p['csv'])
    else:
     r=normalize_comp(p); output=io.StringIO(); w=csv.DictWriter(output,fieldnames=list(r)); w.writeheader(); w.writerow(r); count=import_comps(output.getvalue())
    log(f'Imported {count} sold comparable(s)')
   elif path=='/api/pick':
    if p['status'] not in ('','found','purchased','skip'): raise ValueError('Unknown status')
    with LOCK:
     if p['id'] not in {o['id'] for o in opportunities(STATE['settings'])}: raise ValueError('Unknown opportunity')
     STATE['picks'][p['id']]=p['status']; save()
   elif path=='/api/ledger':
    with LOCK:
     row={'date':iso_date(p['date']),'part':str(p['part'])[:300],'cost':valid_number(p['cost'],0,100000),'sale':valid_number(p['sale'],0,100000),'shipping':valid_number(p['shipping'],0,100000),'fees':valid_number(p['fees'],0,100000),'other':valid_number(p.get('other',0),0,100000)}
     row['profit']=round(row['sale']-row['cost']-row['shipping']-row['fees']-row['other'],2); STATE['ledger'].append(row); save()
   else: self.send({'error':'Not found'},code=404); return
   self.send({'ok':True})
  except Exception as e: self.send({'error':str(e)},code=400)

def main():
 p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=8765); p.add_argument('--scan-once',action='store_true'); args=p.parse_args()
 if args.scan_once: refresh(); return
 save(); threading.Thread(target=scheduler,daemon=True).start(); server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
 print(f'Used Parts Flipper: http://127.0.0.1:{args.port} — keep this process running to monitor. Ctrl+C stops.'); server.serve_forever()
if __name__=='__main__': main()
