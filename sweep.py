"""Inventory-first research queue. No automated fetching from eBay or YouTube."""
import datetime as dt
import hashlib
import json
import math
import re
from urllib.parse import urlencode, urlsplit

import premium
import video_leads

# Separate query buckets stop a common cheap part from burying rare variants.
CATEGORIES=(
 ('brakes','ABS actuator hydraulic module complete OEM used -repair -reman','ABS unit; exact labels, no safety-defective parts'),
 ('lamps-front','adaptive HID LED headlight OEM used complete -aftermarket -repair','Headlamps: side, AFS, ballast, tabs'),
 ('lamps-rear','LED tail light lamp OEM used outer inner -aftermarket','Tail lamps: side, inner/outer and trim'),
 ('mirrors','power fold heated blind spot tow mirror OEM used -glass','Mirrors: connector, camera, fold and tow features'),
 ('stereo','navigation radio screen head unit OEM used -digitizer -repair','Screens: OEM number, navigation, code'),
 ('audio','premium amplifier JBL Bose Harman Mark Levinson OEM used -repair','Amps: audio package and exact connector'),
 ('switches','window master switch seat heater switch OEM used','Switches: door count, illumination, options'),
 ('overhead','overhead console homelink compass sunroof OEM used','Roof consoles: length, color, display, switches'),
 ('trim','dash bezel console trim cupholder lid OEM used -carbon -aftermarket','Trim: finish, lids, inserts, tabs'),
 ('modules','body comfort gateway suspension control module OEM used -repair','Modules: suffix, tune, programming and water damage'),
 ('instrument','instrument cluster gauge display OEM used -repair','Clusters: exact suffix, mileage disclosure'),
 ('climate','HVAC climate temperature control panel OEM used -repair','HVAC: automatic vs manual, heated-seat controls'),
 ('cargo','retractable cargo cover privacy shade OEM used','Cargo trim: dimensions, color and seats'),
 ('liftgate','power liftgate drive actuator latch rear wiper motor OEM used','Tailgate: drive unit vs strut or latch'),
 ('intake','air intake resonator air box throttle valve OEM used -aftermarket','Engine-specific low-voltage components'),
 ('roof','sunroof motor map light garage door switch OEM used','Roof equipment: plugs, switches, exact number'),
 ('keyless','keyless entry receiver antenna module OEM used -keychain','Keyless system: exact receiver, pairing'),
 ('seating','power seat switch lumbar control memory seat module OEM used -airbag','Seat controls: connector, side and memory'),
 ('wheel-trim','OEM wheel center cap hub cover used set factory -aftermarket','Wheel trim: count, finish and intact clips'),
 ('grilles','grille emblem molding bezel radiator trim OEM used -aftermarket','Exterior trim: option, finish, mounting clips'),
 ('top-controls','convertible top switch hardtop latch roof lock OEM used','Convertible roof parts: exact hardware and production date'),
 ('drive-switches','transfer case switch four wheel drive control OEM used','Drivetrain controls: application, connector and calibration'),
 ('door-motors','window regulator motor door lock latch actuator OEM used','Window and lock motors: door, side, one-touch options'),
 ('storage','glovebox latch cargo organizer rear cubby console pocket OEM used','Storage trim: color, tabs and complete insert'),
 ('wiper-linkage','windshield wiper motor transmission linkage OEM used','Front vs rear, motor only vs complete linkage'),
 ('pedals','adjustable accelerator pedal assembly OEM used','Exact sensor connector and drivetrain application'),
 ('fuse-boxes','underhood fuse relay box junction block OEM used -cover','Match full assembly, suffix and options'),
 ('sensors','parking sensor blind spot radar OEM used','Position, pairing and calibration; avoid damaged units'),
 ('shifters','automatic gear selector shifter assembly OEM used','Trim and transmission, exact revision'),
 ('transfer-actuators','transfer case shift motor actuator OEM used','Transfer case model and connector'),
 ('four-wheel-hubs','manual locking hub OEM used','Match axle, spline and quantity'),
 ('door-hardware','exterior door handle keyless OEM used','Door position, smart key and finish'),
 ('small-glass','quarter window vent glass OEM used','Door count, tint, side and glass shipping'),
 ('hvac-motors','blower motor HVAC actuator OEM used','Motor vs controller; match plug and exact number'),
 ('rear-glass-hardware','liftgate glass hinges release OEM used','Separate lift glass vs full hatch hardware'),
 ('hatch-trim','tailgate handle camera trim OEM used','Trim color, camera and latch configuration'),
 ('truck-bed','bed rail cap cargo tie down stake pocket OEM used','Cab/bed length, side and whether singles or sets'),
 ('bumper-trim','bumper tow hook cover fog bezel OEM used','Paint, side and bumper package'),
 ('convertible-trim','convertible wind deflector windscreen OEM used','Check mounting hardware and model generation'),
 ('interior-handles','interior door pull handle grab handle OEM used','Color, door side and fasteners'),
 ('seat-trim','seat adjustment knob hinge cover trim OEM used','Color, seat style and split'),
 ('emissions-sensors','EVAP leak detection pump OEM used','Match emissions certification, exact number and connector'),

)
VIN=re.compile(r'[A-HJ-NPR-Z0-9]{17}')
CODE=re.compile(r'[a-z0-9-]{5,70}')
PN=re.compile(r'(?=.*\d)[A-Z0-9][A-Z0-9. -]{4,29}')
LABELS={'ABS PUMP','HEADLAMP HID','HEADLAMP','TAILLIGHT','AMPLIFIER/EQUALIZER','RADIO-CD PLAYER',
 'ELECT MODULE OTHER THAN ECM','ECM','CONSOLE (ANY)','BEZEL','CONSOLE LID','CARGO COVER','MIRROR OUTSIDE',
 'SWITCH, MISC.','CLUSTER','HEATER CONTROL','WINDOW SWITCH','HUB CAP','WHEEL CENTER CAP','WIPER MOTOR','WINDOW MOTOR','WINDOW REGULATOR'}
MAX_DISCOVERIES=500
MAX_OBSERVATIONS=2400

def norm(v):
 return ' '.join(re.findall(r'[A-Z0-9]+',str(v).upper()))

def text(v,n):
 if not isinstance(v,str) or any(ord(c)<32 for c in v) or len(v)>n: raise ValueError('Invalid sweep text field')
 return v.strip()

def number(v,lo,hi):
 if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError('Invalid sweep number')
 return v

def iso(value):
 if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): raise ValueError('Expected ISO date')
 return dt.date.fromisoformat(value)

def ref_url(value):
 u=urlsplit(text(value,350))
 if u.scheme!='https' or not u.hostname or u.username or u.password or u.port: raise ValueError('Invalid source URL')
 return u.geturl()

def observation(row,today):
 date=iso(row['sold_date'])
 if date>today or (today-date).days>365: raise ValueError('Invalid observation date')
 status=row['status']
 if status not in ('confirmed','displayed','offer_unknown'): raise ValueError('Invalid sale evidence')
 url=ref_url(row['url'])
 item=premium.listing_key(url)
 if not item: raise ValueError('An item-level eBay URL is required')
 return {'sold_date':date.isoformat(),'price':number(row['price'],.01,25000),'status':status,
         'url':'https://www.ebay.com/itm/'+item,'notes':text(row.get('notes',''),250)}

def feed(text_json,today):
 if len(text_json)>1_000_000: raise ValueError('Sweep file is oversized')
 incoming=json.loads(text_json)
 if not isinstance(incoming,dict) or incoming.get('version')!=1: raise ValueError('Invalid sweep version')
 updated=iso(incoming['checked'])
 if updated>today: raise ValueError('Future sweep date')
 discoveries=incoming.get('discoveries',[])
 history=incoming.get('checked_jobs',[])
 video_hints=video_leads.validate(incoming.get('video_leads',[]),{c[0] for c in CATEGORIES})
 video_checks=video_leads.checks(incoming.get('video_checks',[]),today,iso)
 videos=incoming.get('creator_sources',[])
 if not isinstance(videos,list) or len(videos)>80: raise ValueError('Invalid creator-source list')
 valid_videos=[]
 seen_videos=set()
 for src in videos:
  url=ref_url(src['url'])
  parsed=urlsplit(url)
  unique_id=(parsed.query if parsed.hostname in ('youtube.com','www.youtube.com','m.youtube.com') else parsed.path).strip('/')
  if parsed.hostname not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be') or not unique_id:
   raise ValueError('Use a public YouTube creator or video link')
  if url in seen_videos: continue
  seen_videos.add(url)
  valid_videos.append({'url':url,'name':text(src['name'],70),'title':text(src['title'],115),'leads':text(src['leads'],400)})
 scans=incoming.get('scanned_yards',{})
 prices=incoming.get('yard_prices',{})
 if not isinstance(prices,dict) or len(prices)>12: raise ValueError('Invalid sweep price file')
 safe_prices={}
 for y,labels in prices.items():
  if not isinstance(labels,dict) or len(labels)>100: raise ValueError('Invalid yard price labels')
  p={}
  for label,pair in labels.items():
   label=text(label,64).upper()
   if label not in LABELS: continue
   if not isinstance(pair,list) or len(pair)!=2: raise ValueError('Expected base price and optional core')
   p[label]=[number(pair[0],.1,10000),number(pair[1],0,5000) if pair[1] is not None else None]
  safe_prices[text(y,50)]=p
 if not isinstance(discoveries,list) or len(discoveries)>MAX_DISCOVERIES or not isinstance(history,list) or len(history)>MAX_OBSERVATIONS:
  raise ValueError('Invalid sweep list sizes')
 if not isinstance(scans,dict) or len(scans)>12: raise ValueError('Invalid yard scan summary')
 valid=[]
 seen=set()
 for r in discoveries:
  ident=text(r['id'],70)
  if not CODE.fullmatch(ident) or not ident.startswith('market-') or ident in seen: raise ValueError('Invalid or duplicate discovery id')
  seen.add(ident)
  pn=text(r['part_number'],30).upper()
  if not PN.fullmatch(pn): raise ValueError('An exact OEM label is required')
  start=number(r['year_start'],1981,2099)
  end=number(r['year_end'],start,min(2099,start+15))
  if type(start) is not int or type(end) is not int: raise ValueError('Years must be integers')
  label=text(r.get('yard_label',''),64).upper()
  if label and label not in LABELS: raise ValueError('Use a known yard part category')
  make=norm(text(r['make'],30))
  model=norm(text(r['model'],60))
  group=text(r.get('category',''),30)
  if not make or not model or group not in {x[0] for x in CATEGORIES}: raise ValueError('Invalid donor match or category')
  rows=r.get('sales',[])
  if not isinstance(rows,list) or not rows or len(rows)>12: raise ValueError('Invalid discovery observations')
  sales_by_url={}
  for raw in rows:
   row=observation(raw,today)
   if row['url'] not in sales_by_url or row['status']=='confirmed': sales_by_url[row['url']]=row
  sample=dict(id=ident,make=make,model=model,part_number=pn,part=text(r['part'],96),year_start=start,year_end=end,
   category=group,verify=text(r['verify'],350),yard_label=label,shipping=number(r['shipping'],.1,200),
   minutes=number(r['minutes'],1,240),fitment_url=ref_url(r['fitment_url']) if r.get('fitment_url') else '',
   sales=list(sales_by_url.values()))
  if not sample['part'] or not sample['verify']: raise ValueError('Part and verification notes required')
  valid.append(sample)
 checked={}
 for job in history:
  name=text(job['id'],70)
  day=iso(job['date'])
  status=job['result']
  if not CODE.fullmatch(name) or day>today or status not in ('sold_evidence','no_usable_evidence','source_limited'):
   raise ValueError('Invalid research result')
  if (today-day).days<=180 and (name not in checked or day.isoformat()>=checked[name]['date']):
   checked[name]={'date':day.isoformat(),'result':status}
 return {'version':1,'checked':updated.isoformat(),'discoveries':valid,'checked_jobs':checked,
  'scanned_yards':{text(k,50):int(number(v,0,100000)) for k,v in scans.items()},'yard_prices':safe_prices,'creator_sources':valid_videos,'video_leads':video_hints,'video_checks':video_checks}

def job_id(kind,*words):
 return kind+'-'+hashlib.sha256('|'.join(map(str,words)).encode()).hexdigest()[:18]

def sold_url(query):
 return 'https://www.ebay.com/sch/i.html?'+urlencode({'_nkw':query,'LH_Sold':1,'LH_Complete':1,'_sop':13})

def vehicle_family(v):
 make=norm(v.get('make',''))
 model=norm(v.get('model',''))
 codes=('LEXUS','TOYOTA','HONDA','CHEVROLET','GMC','FORD','DODGE','RAM','NISSAN','INFINITI','HYUNDAI','KIA',
  'ACURA','VOLKSWAGEN','BMW','MERCEDES BENZ','SUBARU','MAZDA','ISUZU','SUZUKI','CHRYSLER','LINCOLN','CADILLAC','BUICK','PONTIAC',
  'SATURN','SCION','JEEP','AUDI','VOLVO','LAND ROVER','MITSUBISHI','GEO','OLDSMOBILE','SAAB','MERCURY')
 if make in ('','UNKNOWN'):
  for c in codes:
   if model.startswith(c+' '):
    make=c
    model=model[len(c)+1:]
    break
 if make and model.startswith(make+' '): model=model[len(make)+1:]
 prefix=str(v.get('vin','')).upper()[:6]
 if model.startswith('HIGHLANDER') and v.get('year')==2006 and prefix in ('JTEGW2','JTEDW2','JTEHW2','JTEEW2') and 'HYBRID' not in model:
  model+=' HYBRID'
 if not model or model in ('OTHER','UNKNOWN','PARTS CAR'): return None
 return make,model

def enrich(row):
 family=vehicle_family(row)
 if not family: return row
 return {**row,'_decoded_identity':' '.join(family)}

def rollup(vehicles,rules,comps,status,market,today,max_age,matcher):
 counts={'donors':0,'families':0,'exact_searches':0,'category_searches':0,'category_count':len(CATEGORIES)}
 buckets={}
 for v in vehicles:
  if not VIN.fullmatch(v.get('vin','')) and not re.fullmatch(r'YARD-[A-F0-9]{20}',v.get('inventory_ref','')): continue
  try: age=(today-iso(v['added'])).days
  except (ValueError,TypeError,KeyError): continue
  if not 0<=age<=max_age: continue
  f=vehicle_family(v)
  if not f: continue
  counts['donors']+=1
  key=(*f,v['year'])
  buckets.setdefault(key,[]).append(v)
 counts['families']=len(buckets)
 old=market.get('checked_jobs',{})
 last_by_rule={}
 recent_by_rule={}
 for c in comps:
  if c['status'] not in ('confirmed','displayed'): continue
  if c['sold_date']<=today.isoformat():
   if c['sold_date']>last_by_rule.get(c['rule_id'],''):
    last_by_rule[c['rule_id']]=c['sold_date']
   if 0<=(today-iso(c['sold_date'])).days<=90:
    recent_by_rule.setdefault(c['rule_id'],[]).append(c['price'])
 jobs=[]
 exact={}
 def add_meta(rows):
  ys=sorted({v['yard'] for v in rows})
  return {'count':len(rows),'yards':ys,'freshest':max(v['added'] for v in rows),
    'examples':[{'yard':v['yard'],'row':v['row'],'vin':v['vin'],'inventory_ref':v.get('inventory_ref',''),'added':v['added'],'vehicle':str(v['year'])+' '+v['model']}
       for v in sorted(rows,key=lambda r:r['added'],reverse=True)[:3]]}
 for (make,model,year),rows in buckets.items():
  v=enrich(rows[0]); meta=add_meta(rows)
  terms=' '.join(str(x) for x in (year,make,model) if x)
  for group,needle,verify in CATEGORIES:
   ident=job_id('family',year,make,model,group)
   prior=old.get(ident,{})
   jobs.append(dict(id=ident,kind='category',label=group+' · '+terms,query=terms+' '+needle,
      verify=verify,last_evidence='',last_check=prior.get('date',''),result=prior.get('result',''),**meta))
  for r in rules:
   if r.get('id')=='generic-manual' or r.get('local_only') or not matcher(v,r): continue
   query=r['query'].replace('{make}',make).replace('{model}',model).replace('{year}',str(year))
   slot=(r['id'],query)
   if slot not in exact: exact[slot]=(r,[])
   exact[slot][1].extend(rows)
 for (rid,query),(r,rows) in exact.items():
  ident=job_id('exact',rid,query)
  prior=old.get(ident,{})
  prices=sorted(recent_by_rule.get(rid,[]))
  # Used only to order research, not to present checkout advice.
  upside=max(0,(prices[(len(prices)-1)//4]*.7-r['shipping']-r['cost']) if prices else 0)
  jobs.append(dict(id=ident,kind='exact',label=r['part'],query=query,rule_id=rid,verify=r['check'],ordering_upside=upside,
    last_evidence=last_by_rule.get(rid,''),last_check=prior.get('date',''),result=prior.get('result',''),**add_meta(rows)))
 # One query per model/part/label range, even when multiple creators mention it.
 hinted={}
 for h in market.get('video_leads',[]):
  key=(norm(h['make']),norm(h['model']),h['year_start'],h['year_end'],h['category'],norm(h['part_number'] or h['part']))
  if key not in hinted: hinted[key]=[h,{}]
  hinted[key][1][h['url']]={'url':h['url'],'title':h['title'],'creator':h['creator']}
 for (make,model,start,end,group,part_key),(h,sources) in hinted.items():
  candidate={**h,'make':make,'model':model,'year_start':start or 1981,'year_end':end or 2099}
  rows=[v for (mk,mdl,yr),bucket in buckets.items() if matches_family((mk,mdl),yr,candidate) for v in bucket]
  if not rows: continue
  ident=job_id('video',make,model,start,end,group,part_key); prior=old.get(ident,{})
  year=str(start) if start==end and start else ''
  if start and end and start!=end: year=str(max(rows,key=lambda v:v['added'])['year'])
  query=' '.join(x for x in (h['part_number'],year,make,model,norm(h['part']) if not h['part_number'] else '', 'OEM used') if x)
  jobs.append(dict(id=ident,kind='video',label=make+' '+model+' · '+h['part'],query=query,verify=h['verify'],
    sources=list(sources.values())[:5],part_number=h['part_number'],last_evidence='',last_check=prior.get('date',''),
    result=prior.get('result',''),**add_meta(rows)))
 counts['video_searches']=sum(j['kind']=='video' for j in jobs)
 counts['video_sources']=len({h['url'] for h in market.get('video_leads',[])})
 counts['video_reviewed']=len(market.get('video_checks',[]))
 counts['exact_searches']=len(exact)
 counts['category_searches']=counts['families']*len(CATEGORIES)
 def rank(j):
  days=(today-iso(j['last_check'])).days if j['last_check'] else 120
  fresh=(today-iso(j['freshest'])).days
  recent_hit=bool(j['last_evidence'] and (today-iso(j['last_evidence'])).days<=90)
  shuffle=int(job_id('day',today.isoformat(),j['id'])[-5:],16)/0xfffff
  return (bool(j['last_check'] and days<3),-(5 if recent_hit else 0)-min(j.get('ordering_upside',0),270)/12+fresh*.6-min(j['count'],12)*.3-min(days,120)*.04-shuffle*6)
 # Both lanes are separately ordered. The morning runner reserves research slots for each.
 exact_rows=sorted((j for j in jobs if j['kind']=='exact'),key=rank)
 category_rows=sorted((j for j in jobs if j['kind']!='exact'),key=lambda j:(j['kind']!='video',rank(j),not bool(j.get('part_number'))))
 return counts,exact_rows,category_rows

def matches_discovery(v,r):
 return matches_family(vehicle_family(v),v['year'],r)

def matches_family(f,year,r):
 if not f or not r['year_start']<=year<=r['year_end']: return False
 make,model=f
 if make!=r['make']: return False
 # Require a whole model family, not a substring (RX vs a different RX model).
 model_key=''.join(model.split())
 target_key=''.join(r['model'].split())
 return model_key==target_key or any(''.join(model.split()[:i])==target_key for i in range(1,len(model.split())))
