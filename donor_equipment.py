"""Conservative vehicle/powertrain gates for parts research, not factory fitment."""
import re
import sweep

def n(value): return sweep.norm(str(value or ''))

def has(text,values): return any(value in text for value in values)

def equipment(v):
    profile=v.get('_profile',{})
    model=n(v.get('model')); engine=n(v.get('engine')); name=n(v.get('_decoded_identity'))
    identity=' '.join((n(v.get('make')),model,name))
    body,fuel,trans,drive,trim=(n(v.get(k)) for k in ('body','fuel','transmission','drive','trim'))
    y=v['year']
    # vPIC 4x2 does not name the driven axle. Only an explicit drive value or a
    # powertrain that is known not to use a longitudinal rear differential decides.
    prius=bool(re.search(r'\bPRIUS\b',identity))
    rxhy=bool(re.search(r'\bRX ?(?:400|450|500)H\b',identity)) or ('LEXUS RX' in identity and bool(re.search(r'\b(?:400|450|500)H\b',identity)))
    full=has(fuel,('STRONG HEV','FULL HEV','FULL HYBRID','PHEV','PLUG IN')) or prius or rxhy
    electric=('ELECTRIC' in fuel and not has(fuel,('HYBRID','GASOLINE','DIESEL','HEV'))) or bool(
      re.search(r'\b(?:MUSTANG MACH E|CHEVROLET BOLT|NISSAN LEAF|TESLA|IONIQ 5|IONIQ 6|KIA EV[569]|FORD F 150 LIGHTNING|BMW I4|BMW IX)\b',identity))
    hybrid=full or has(fuel,('HEV','HYBRID')) or has(identity,('HYBRID',' PHEV',' VOLT',' ESCAPE HEV'))
    plug=has(fuel+' '+identity,('PLUG IN','PRIME','PHEV',' VOLT'))
    combustion=not electric
    turbo_yes=n(profile.get('turbo')) in ('YES','Y','TRUE')
    supercharged=bool(re.search(r'\b(?:SUPERCHARGED|SUPER CHARGED)\b',engine+' '+trim)) or (
      bool(re.search(r'\b(?:L67|L32|LT4|LS9)\b',engine)))
    # Unambiguous family labels/engine codes only; no inference from displacement alone.
    turbo=turbo_yes or bool(re.search(r'\b(?:TURBO(?:CHARGED)?|ECOBOOST|TWINPOWER TURBO|TDI|N54|N55|B58|N20|EA888|K20C1|L15B7|L15BE|L3 VDT|VQ30DETT|VR30DDTT|VQ25DET|FA20DIT|EJ255|EJ257|4G63T|DURAMAX)\b',
         engine+' '+trim+' '+identity)) or ('POWER STROKE' in engine and y>=1994)
    if n(profile.get('turbo')) in ('NO','N','FALSE'): turbo=False
    intercooled=combustion and (has(engine+' '+trim,('INTERCOOLED','CHARGE AIR COOLER')) or
       (turbo and bool(re.search(r'\b(?:ECOBOOST|EA888|N54|N55|B58|N20|K20C1|L15B7|VR30DDTT|FA20DIT|EJ255|EJ257|DURAMAX|TDI)\b',engine+' '+trim))))
    # Shared engine codes that switched ignition technology are also year-gated.
    toyota_code=engine.replace('4A FE','4AFE').replace('5S FE','5SFE').replace('7A FE','7AFE')
    distributor=combustion and not hybrid and (
        bool(re.search(r'\b(?:D15B\d|D16[AYZ]\d|B16A\d|B18[ABC]\d|F22[AB]\d|H22A\d|L05|L03|LB4|L35|L31|LG3)\b',engine))
        or (y<=1996 and bool(re.search(r'\b(?:4AFE|5SFE|7AFE)\b',toyota_code))))
    pickup=has(body,('PICKUP',)) or has(identity,('PICKUP','SILVERADO','SIERRA','TUNDRA','TACOMA','F 150','F150','F 250','F250','RANGER','FRONTIER','RAM 1500'))
    enclosed=has(body,('UTILITY','WAGON','HATCH','VAN','SUV'))
    front=has(drive,('FWD','FRONT WHEEL'))
    # Front-drive-only Prius before the AWD-e option; other Prius variants need explicit vPIC drive.
    front=front or (prius and y<=2018)
    rear=not front and (has(drive,('RWD','REAR WHEEL','AWD','ALL WHEEL','4WD','4X4','4 WHEEL')))
    four=not front and has(drive,('AWD','ALL WHEEL','4WD','4X4','4 WHEEL'))
    # Require a selectable mechanical 4WD system, not just a marketing
    # badge. Generic 4x4 is accepted only for known pickup/utility lines
    # whose listed 4x4 variants offer a selectable two-wheel mode.
    part_time_declared=bool(re.search(r'\b(?:PART TIME|SELECTABLE)\b',drive))
    excluded_4x4=has(drive,('AWD','ALL WHEEL','FULL TIME','PERMANENT','4X2','2WD')) or has(trim,('DENALI','LIMITED','ESCALADE','SRT','TRACKHAWK','ALTITUDE'))
    documented_4x4=bool(re.search(r'\b(?:SILVERADO|SIERRA|F ?150|F ?250|F ?350|F ?450|RANGER|TACOMA|TUNDRA|COLORADO|CANYON|FRONTIER|TITAN|RAM (?:1500|2500|3500)|WRANGLER|GLADIATOR|BRONCO|X ?TERRA|SEQUOIA|TAHOE|SUBURBAN|EXPEDITION)\b',identity))
    truck_or_suv=pickup or documented_4x4 or has(body,('SPORT UTILITY','SUV','MULTIPURPOSE'))
    crossover=has(identity,('BRONCO SPORT','RAV4','CR V','HIGHLANDER','PILOT','EQUINOX','TRAVERSE','ACADIA','ESCAPE','EXPLORER','TRAILBLAZER',' ROGUE','MURANO',' RX','NX ','OUTBACK','FORESTER','CX 5','CX 9','TUCSON','SPORTAGE'))
    part_time=four and truck_or_suv and not (excluded_4x4 or crossover or hybrid or electric) and (part_time_declared or documented_4x4)
    light=not has(body,('MOTORCYCLE','INCOMPLETE','BUS','TRAILER','LOW SPEED'))
    explicit_eps=n(profile.get('steering_type')) in ('ELECTRIC','ELECTRIC POWER STEERING','EPS')
    eps=explicit_eps or full or electric or (('COROLLA' in identity and y>=2009) or ('CIVIC' in identity and y>=2012))
    hydraulic=not (full or electric or eps) and (n(profile.get('steering_type'))=='HYDRAULIC' or 'LM7' in engine)
    abs_value=n(profile.get('abs'))
    radio=light and (y>=1985 or 'RADIO' in trim)
    return {
      'hybrid':hybrid,'hybrid-display':hybrid,'plug-in':electric or plug,
      'combustion':combustion,'gas':combustion and 'DIESEL' not in fuel,
      'older-gas':combustion and not hybrid and y<=2005 and 'DIESEL' not in fuel,
      'diesel':combustion and has(fuel+' '+engine+' '+identity,('DIESEL','POWER STROKE','CUMMINS','DURAMAX',' TDI')),
      'turbo':combustion and turbo,'intercooled':intercooled,'supercharged':combustion and supercharged,'distributor':distributor,
      'conventional-accessory':combustion and not full and not hybrid,
      'vacuum-pump':combustion and not full and not hybrid and (has(fuel,('DIESEL',)) or turbo),
      'combustion-ac':combustion and not hybrid,
      'automatic':combustion and 'MANUAL' not in trans,
      'manual':combustion and not hybrid and 'AUTOMATIC' not in trans,
      'four-wheel-drive':four,'part-time-four-wheel-drive':part_time,'driven-rear':rear,'pickup':pickup,
      'not-pickup':not (pickup or enclosed),'enclosed-cargo':enclosed or (not (body or pickup) and has(identity,(' SUV',' WAGON',' VAN',' HATCH'))),
      'rear-hvac':enclosed and (has(body,('VAN',)) or has(identity,('SUBURBAN','YUKON','PILOT','HIGHLANDER','TAHOE','EXPEDITION','SEQUOIA','TRAVERSE','ACADIA'))),
      'rear-doors':str(profile.get('doors',''))!='2' and not has(body,('COUPE',)),
      'convertible':'CONVERTIBLE' in body or ('CONVERTIBLE' in model),
      'radio':radio,'abs':light and abs_value not in ('NO','NOT AVAILABLE','NOT EQUIPPED') and (y>=1996 or abs_value in ('STANDARD','OPTIONAL','YES')),
      'alloy':light and ('ALLOY' in trim or y>=1990 and bool(body)),  # check the wheel; trim may use steel
      'tow':combustion and (pickup or 'TOW' in trim),
      'headlamp':light,'hvac-blower':light,'electric-steering':eps,'hydraulic-steering':hydraulic,
      'hood-latch':light,'any':light,
    }

def present(part,v,context=None):
    if not part.get('min_year',0) <= v['year'] <= part.get('max_year',9999):
        return False
    return (context or equipment(v)).get(part.get('requires','any'),False)
