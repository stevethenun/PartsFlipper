"""Build a bounded discovery queue for the morning task from actual yard inventory.

The script reads yard inventory, the project's evidence feeds, and public yard
prices. It does not connect to eBay or YouTube. Use the returned searches in
approved research sources; then record observations in the project evidence feeds.
"""
import argparse
import concurrent.futures
import datetime as dt
import json
from pathlib import Path

import app
import sweep
import video_leads

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument('--live',action='store_true',help='Read complete public yard snapshots through the existing source checks.')
 parser.add_argument('--city',choices=['all',*app.TRIP_CITIES],default='all')
 parser.add_argument('--age',type=int,default=100000,choices=range(1,100001),metavar='DAYS',help='Defaults to every car in the yard snapshot.')
 parser.add_argument('--budget',type=int,default=60,choices=range(4,241),metavar='4..240')
 parser.add_argument('--video-input',type=Path,help='Add validated public video leads found this run from a local JSON array.')
 parser.add_argument('--video-plan',action='store_true',help='Print rotating public-video searches without running yard scans.')
 args=parser.parse_args()
 if args.video_plan:
  print(json.dumps(video_leads.search_plan(app.now().date()),indent=2)); return
 fresh=[]
 if args.video_input:
  try:
   with args.video_input.open(encoding='utf-8') as f: raw=f.read(300001)
   if len(raw)>300000: raise ValueError('Video input is oversized')
   fresh=video_leads.validate(json.loads(raw),{c[0] for c in sweep.CATEGORIES})
  except (OSError,TypeError,KeyError,ValueError) as e: parser.error(f'invalid video input: {e}')
 yards=list(dict.fromkeys(y for city in app.TRIP_CITIES.values() for y in city['yards'])) if args.city=='all' else app.TRIP_CITIES[args.city]['yards']
 state=app.STATE
 vehicles=[v for v in state['vehicles'] if v['yard'] in yards]
 prices={}; errors={}; live_yards={}
 market=state.get('sweep_market',{})
 if args.live:
  def inventory(y):
   out,omitted=app.scan_yard(y)
   return out,omitted
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as workers:
   pending={workers.submit(inventory,y):y for y in yards}
   for f in concurrent.futures.as_completed(pending):
    y=pending[f]
    try:
     rows,omitted=f.result()
     live_yards[y]={'count':len(rows),'duplicate_or_unusable':omitted}
     vehicles=[v for v in vehicles if v['yard']!=y]+rows
    except Exception as e:
     errors[y]='Inventory unavailable: '+str(e)[:170]
  try:
   if any(y in app.LEGACY_YARDS for y in yards):
    prices['MN']=app.parse_prices(app.fetch(app.PRICE_URL))
  except Exception as e: errors['MN prices']=str(e)[:170]
  for y in yards:
   if y not in app.LOCAL_CATALOGS: continue
   try:
    spec=app.LOCAL_CATALOGS[y]
    # Accept only labels in the recognized official/public yard catalog.
    prices[y]=app.parse_memphis_prices(app.fetch(spec['url']),y)
   except Exception as e: errors[y+' prices']=str(e)[:170]
  try:
   app.import_comps(app.fetch(app.DAILY_COMP_FEED,robots=False),skip_unrecognized_rules=True)
  except Exception as e: errors['daily sold file']=str(e)[:170]
  try: market=sweep.feed(app.fetch(app.SWEEP_FEED,robots=False),app.now().date())
  except Exception as e: errors['sweep evidence']=str(e)[:170]
 def match(v,r): return bool(app.premium.model_match(v,r)) if r.get('premium') else app.match(v,r)
 market=app.with_video_seeds(market)
 if fresh: market={**market,'video_leads':fresh+market['video_leads']}
 counts,exact,discovery=sweep.rollup(vehicles,app.RULES,state['comps'],state['status'],market,app.now().date(),args.age,match)
 jobs=video_leads.budget_jobs(exact,discovery,args.budget,inventory_first=True)
 for row in jobs: row['sold_url']=sweep.sold_url(row['query'])
 normalized_prices={}
 for y in yards:
  if y in app.LEGACY_YARDS and prices.get('MN'):
   normalized_prices[y]={k:[v,None] for k,v in prices['MN'].items() if k in sweep.LABELS}
  elif y in prices and y in app.MEMPHIS_YARDS:
   names={'AMPLIFIER':'AMPLIFIER/EQUALIZER','ANTI LOCK BRAKE (ABS UNIT)':'ABS PUMP',
          'HEADLIGHT LED OR HID LAMP ASSEMBLY W/BALLAST':'HEADLAMP HID','CARGO COVER, SHADE TYPE':'CARGO COVER',
          'TAILLIGHT ASSEMBLY - SINGLE SIDE':'TAILLIGHT','CENTER CONSOLE':'CONSOLE (ANY)'}
   mapped={names.get(k,k):v for k,v in prices[y].items() if names.get(k,k) in sweep.LABELS}
   if mapped: normalized_prices[y]=mapped
 print(json.dumps({'as_of':app.now().isoformat(),'live_yards':live_yards,'scan_errors':errors,
  'coverage':counts,'prices':prices,'yard_prices':normalized_prices,'budgeted_queries':len(jobs),'queued_by_lane':{k:sum(j['kind']==k for j in jobs) for k in ('video','exact','category')},'jobs':jobs},indent=2))

if __name__=='__main__':
 main()
