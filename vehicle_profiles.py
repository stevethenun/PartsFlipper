"""Opt-in batch enrichment from NHTSA vPIC; stores identity, not installed options."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request,urlopen

ENDPOINT='https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVINValuesBatch/'
VIN=re.compile(r'[A-HJ-NPR-Z0-9]{17}')
FIELDS={'Make':'make','Model':'model','ModelYear':'year','Trim':'trim','Series':'series',
        'DriveType':'drive','BodyClass':'body','EngineModel':'engine','DisplacementL':'liters',
        'FuelTypePrimary':'fuel','ElectrificationLevel':'electrification','Doors':'doors',
        'TransmissionStyle':'transmission','Turbo':'turbo','ABS':'abs','SteeringType':'steering_type'}

def decode_chunk(chunk):
    data=urlencode({'format':'json','data':';'.join(f'{v},{y}' for v,y in chunk)}).encode()
    request=Request(ENDPOINT,data=data,headers={'User-Agent':'UsedPartsFlipper/1.0 (VIN identity)','Accept':'application/json'})
    with urlopen(request,timeout=35) as response:
        payload=response.read(4_000_001)
    if len(payload)>4_000_000:
        raise ValueError('Oversized VIN response')
    years=dict(chunk); today=date.today().isoformat(); out={}
    for row in json.loads(payload)['Results']:
        vin=str(row.get('VIN','')).strip().upper()
        if vin not in years:
            continue
        if str(row.get('ModelYear','')).strip()!=str(years[vin]) or not row.get('Make') or not row.get('Model'):
            out[vin]={'checked':today,'partial':True}
            continue
        result={dest:str(row.get(src) or '').strip()[:120] for src,dest in FIELDS.items()}
        result={k:v for k,v in result.items() if v and v.casefold() not in ('not applicable','not available','n/a')}
        out[vin]={**result,'partial':str(row.get('ErrorCode','')).strip()!='0','checked':today,'schema':2}
    return out

def enrich(rows,prior=None,limit=None):
    profiles=dict(prior or {})
    cutoff=(date.today()-timedelta(days=30)).isoformat()
    cars={v['vin']:v['year'] for v in rows if VIN.fullmatch(v.get('vin','')) and
          (profiles.get(v['vin'],{}).get('checked','')<cutoff or profiles.get(v['vin'],{}).get('schema')!=2)}
    keys=list(cars.items())[:limit]
    errors=[]
    for i in range(0,len(keys),50):
        batch=keys[i:i+50]
        try:
            profiles.update(decode_chunk(batch))
        except (OSError,ValueError,KeyError) as e:
            errors.append(str(e))
            if getattr(e,'code',0) in (403,429,503):
                break
        if i+50<len(keys):
            time.sleep(.3)
    return profiles,errors

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--limit',type=int)
    args=p.parse_args()
    snap=json.loads(args.snapshot.read_text())
    rows=[v for item in snap.values() for v in item.get('rows',[])]
    prior=json.loads(args.output.read_text()) if args.output.exists() else {}
    found,errors=enrich(rows,prior,args.limit)
    tmp=args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(found)); tmp.replace(args.output)
    print(json.dumps({'VINs':len(found),'full':sum(not v['partial'] for v in found.values()),'errors':errors}))
if __name__=='__main__':
    main()
