"""Editable model-year research buckets. Never use these as interchange evidence."""
import functools
import re
from pathlib import Path
from collections import defaultdict

DATA = Path(__file__).with_name('model_generations.tsv')
MAKES = tuple(sorted((
    'ACURA','ALFA ROMEO','AM GENERAL','AUDI','BMW','BUICK','CADILLAC','CHEVROLET',
    'CHRYSLER','DAEWOO','DODGE','EAGLE','FIAT','FORD','GENESIS','GEO','GMC',
    'HONDA','HUMMER','HYUNDAI','INFINITI','ISUZU','JAGUAR','JEEP','KIA','LAND ROVER',
    'LEXUS','LINCOLN','MAZDA','MERCEDES BENZ','MERCURY','MINI','MITSUBISHI',
    'NISSAN','OLDSMOBILE','PLYMOUTH','PONTIAC','PORSCHE','RAM','SAAB','SATURN',
    'SCION','SMART','SUBARU','SUZUKI','TESLA','TOYOTA','VOLKSWAGEN','VOLVO',
), key=len, reverse=True))
MAKE_ALIASES = {'CHEVY':'CHEVROLET', 'VW':'VOLKSWAGEN', 'MERCEDES':'MERCEDES BENZ', 'DATSUN':'NISSAN'}
MODEL_ALIASES = {
    'CRV':'CR-V','CR V':'CR-V','HRV':'HR-V','HR V':'HR-V','RAV 4':'RAV4',
    'F150':'F-150','F 150':'F-150','F250':'F-250','F 250':'F-250','F350':'F-350','F 350':'F-350',
    'F450':'F-450','F 450':'F-450','MAZDA 3':'MAZDA3','MAZDA 5':'MAZDA5','MAZDA 6':'MAZDA6',
    'CX 3':'CX-3','CX 5':'CX-5','CX 7':'CX-7','CX 9':'CX-9','MX 5':'MX-5','MIATA':'MX-5',
    'SEQUOI':'SEQUOIA','MERC GR MARQUIS':'GRAND MARQUIS','GR MARQUIS':'GRAND MARQUIS',
    'ODYSSE':'ODYSSEY','ELANTR':'ELANTRA','EXPEDI':'EXPEDITION','CHARGE':'CHARGER','CARAVN':'CARAVAN','GRANDM':'GRAND MARQUIS','MUSTAN':'MUSTANG','EXPLOR':'EXPLORER',
    'SILV15':'SILVERADO 1500','SILV25':'SILVERADO 2500','SIER15':'SIERRA 1500','SIER25':'SIERRA 2500',
    'SILVRADO':'SILVERADO','FIVEHUNDRED':'FIVE HUNDRED','CHEROKEE GRAND':'GRAND CHEROKEE',
    'IMPALA LIMITED':'IMPALA LIMITED','GRANDCARAVAN':'GRAND CARAVAN','TOWNCOUNTRY':'TOWN AND COUNTRY',
    'TOWN COUNTRY':'TOWN AND COUNTRY','SANTA FE XL':'SANTA FE XL','FOCNRS':'FOCUS',
    'FTF150':'F-150','FTF250':'F-250','FTF350':'F-350','FOCUSS':'FOCUS','DPU15':'RAM 1500',
    'DPU25':'RAM 2500','DPU35':'RAM 3500','CV':'C/V','ESCALA':'ESCALADE',
    'CADCTS':'CTS',
    'HIGHLANDER HV':'HIGHLANDER HYBRID','NEW BEETLE':'BEETLE',
}
# Common raw feed aliases only. An unrecognized code stays distinct.
MAKE_MODEL_ALIASES = {
    ('CHEVROLET','SUB150'):'SUBURBAN 1500', ('CHEVROLET','SUB250'):'SUBURBAN 2500',
    ('CHEVROLET','PU1500'):'SILVERADO 1500', ('FORD','FOF150'):'F-150',
    ('GMC','YUKON XL'):'YUKON XL', ('CHEVROLET','AVALANCHE 1500'):'AVALANCHE', ('DODGE','DURANG'):'DURANGO',
    ('HONDA','CRV UT'):'CR-V', ('TOYOTA','COROLL'):'COROLLA',
    ('TOYOTA','HIGHLN'):'HIGHLANDER', ('KIA','SORENT'):'SORENTO',
    ('HYUNDAI','SANTAF'):'SANTA FE', ('MITSUBISHI','OUTLAN'):'OUTLANDER',
    ('CHRYSLER','TCVAN'):'TOWN AND COUNTRY', ('DODGE','CARVAN'):'CARAVAN',
}
# Use only specific feed/model tokens; don't guess a brand from a VIN prefix.
UNIQUE_MAKE = {
    'ACCENT':'HYUNDAI','ACCORD':'HONDA','ALTIMA':'NISSAN','AVALANCHE':'CHEVROLET',
    'CAMRY':'TOYOTA','CAPTIVA SPORT':'CHEVROLET','CARAVAN':'DODGE','CAVALIER':'CHEVROLET',
    'CIVIC':'HONDA','COBALT':'CHEVROLET','COROLLA':'TOYOTA','CR-V':'HONDA','CRUZE':'CHEVROLET','CTS':'CADILLAC',
    'DURANGO':'DODGE','ECLIPSE':'MITSUBISHI','ELANTRA':'HYUNDAI','ENCLAVE':'BUICK',
    'EQUINOX':'CHEVROLET','ESCAPE':'FORD','EXPEDITION':'FORD','EXPLORER':'FORD',
    'F-150':'FORD','F-250':'FORD','F-350':'FORD','FOCUS':'FORD','FORESTER':'SUBARU',
    'FREESTAR':'FORD','FRONTIER':'NISSAN','FUSION':'FORD','G6':'PONTIAC',
    'GRAND AM':'PONTIAC','GRAND CARAVAN':'DODGE','GRAND CHEROKEE':'JEEP',
    'GRAND MARQUIS':'MERCURY','GRAND PRIX':'PONTIAC','HIGHLANDER':'TOYOTA',
    'HIGHLANDER HYBRID':'TOYOTA','IMPALA':'CHEVROLET','IMPREZA':'SUBARU',
    'JETTA':'VOLKSWAGEN','JOURNEY':'DODGE','LA CROSSE':'BUICK','LACROSSE':'BUICK','LEGACY':'SUBARU','LESABRE':'BUICK','LIBERTY':'JEEP','MALIBU':'CHEVROLET',
    'MAXIMA':'NISSAN','MURANO':'NISSAN','MUSTANG':'FORD','ODYSSEY':'HONDA','OPTIMA':'KIA',
    'OUTBACK':'SUBARU','OUTLANDER':'MITSUBISHI','PASSAT':'VOLKSWAGEN','PATHFINDER':'NISSAN',
    'PILOT':'HONDA','PRIUS':'TOYOTA','PT CRUISER':'CHRYSLER','RAV4':'TOYOTA','REGAL':'BUICK',
    'ROGUE':'NISSAN','SABLE':'MERCURY','SANTA FE':'HYUNDAI','SEDONA':'KIA','SENTRA':'NISSAN',
    'SIENNA':'TOYOTA','SIERRA':'GMC','SILVERADO':'CHEVROLET','SONATA':'HYUNDAI','SORENTO':'KIA',
    'SPORTAGE':'KIA','SRX':'CADILLAC','SUBURBAN':'CHEVROLET','TACOMA':'TOYOTA','TAHOE':'CHEVROLET',
    'TAURUS':'FORD','TERRAIN':'GMC','VUE':'SATURN','TITAN':'NISSAN','TOWN AND COUNTRY':'CHRYSLER',
    'TRAILBLAZER':'CHEVROLET','TRAVERSE':'CHEVROLET','TUCSON':'HYUNDAI','TUNDRA':'TOYOTA',
    'VERSA':'NISSAN','VIBE':'PONTIAC','VOYAGER':'CHRYSLER','WRANGLER':'JEEP','YUKON':'GMC',
    'YUKON XL':'GMC',
}

def clean(s):
    return ' '.join(re.sub(r'[^A-Z0-9]+',' ',str(s or '').upper()).split())

def _model(make, model, series='', trim=''):
    model = clean(model)
    if make and model.startswith(make+' ') and not (make=='MAZDA' and model[6:].split()[0] in ('2','3','5','6')):
        model = model[len(make)+1:]
    model = re.sub(r'\s+(PICKUP|UTILITY VEHICLE|SEDAN|4DR|2DR)$','',model)
    van=re.fullmatch(r'(EXPRESS|SAVANA)(?:\s+(1500|2500|3500))?(?:\s+(?:VAN|CARGO|PASSENGER|CUTAWAY))?',model)
    if van and make in ('','CHEVROLET','GMC'):
        name,size=van.groups()
        valid_make='CHEVROLET' if name=='EXPRESS' else 'GMC'
        if make in ('',valid_make):
            size=size or next(iter(re.findall(r'(?<![0-9])(1500|2500|3500)(?![0-9])',series)),None)
            return f'{name} {size}' if size else name
    model = MAKE_MODEL_ALIASES.get((make,model),MODEL_ALIASES.get(model,model))
    if make=='FORD' and model=='F SERIES' and re.search(r'(?<![0-9])(150|250|350|450)(?![0-9])',series):
        return 'F-'+re.search(r'(?<![0-9])(150|250|350|450)(?![0-9])',series)[1]
    if make=='GMC' and re.fullmatch(r'YUKON XL(?: 1500)?',model): return 'YUKON XL'
    family_match = re.fullmatch(r'(SILVERADO|SIERRA|SUBURBAN)(?:\s+(1500|2500|3500)(?:\s*HD)?)?',model)
    if family_match:
        base, size=family_match.groups()
        size=size or next(iter(re.findall(r'(?<![0-9])(1500|2500|3500)(?![0-9])',series)),None)
        return (base+' '+size) if size and (base!='SUBURBAN' or size!='1500') else base
    if make=='CHEVROLET':
        p=re.fullmatch(r'(?:C K |C ?|K ?)(1500|2500|3500)(?: SERIES)?',model)
        if p: return 'C/K '+p[1]
    if make=='FORD':
        if model=='EXPLORER' and 'SPORT TRAC' in trim: return 'EXPLORER SPORT TRAC'
        if model in ('F 150 HERITAGE','F150 HERITAGE') or (model in ('F 150','F150') and 'HERITAGE' in trim):
            return 'F-150 HERITAGE'
        p=re.fullmatch(r'F\s*(150|250|350|450)(?:\s+SUPER DUTY)?',model)
        if p: return 'F-'+p[1]
        p=re.fullmatch(r'(?:ECONOLINE )?E\s*(150|250|350|450)(?:\s+(?:ECONOLINE|SUPER DUTY|CLUB WAGON|CUTAWAY|VAN|WAGON))*',model)
        if not p and model in ('E SERIES','ECONOLINE'):
            p=re.search(r'(?:^|\s)E?\s*(150|250|350|450)(?:\s|$)',series+' '+trim)
        if p: return 'E-'+p[1]
    if make=='LEXUS':
        p=re.fullmatch(r'(RX|ES|GS|IS|LS|GX|LX|NX|UX|SC|RC)\s*([0-9]{3}[A-Z]?)',model)
        if p: return p[1]+' '+p[2]
        p=re.fullmatch(r'(RX|ES|GS|IS|LS|GX|LX|NX|UX|SC|RC)',model)
        code=re.search(r'(?<![0-9])[0-9]{3}[A-Z]?(?![0-9])',trim)
        if p and code: return model+' '+code[0]
    if make=='BMW':
        if re.fullmatch(r'[3-8](?: SERIES|ER)',model): return model[0]+' SERIES'
        if re.fullmatch(r'[3-8][0-9]{2}(?:I|D|E|CI|XI|IS|LI|D XDRIVE|I XDRIVE|IXDRIVE|XD)?',model): return model[0]+' SERIES'
    if make=='MERCEDES BENZ':
        p=re.fullmatch(r'([CSE]|GLK|GLC|GLE|GLS|ML|GL|CLA|SL|SLK|CLK)\s*(?:[0-9]{3}|CLASS)',model)
        if p: return p[1]+' CLASS'
    if model=='PRIUS' and re.search(r'\b(PRIME|PLUG IN)\b',trim): return 'PRIUS '+re.search(r'\b(PRIME|PLUG IN)\b',trim)[0]
    if model=='HIGHLANDER' and 'HYBRID' in trim: return 'HIGHLANDER HYBRID'
    if make in ('RAM','DODGE'):
        p=re.fullmatch(r'(?:RAM\s*)?(1500|2500|3500)(?:\s+CLASSIC)?',model)
        if p: return 'RAM '+p[1]+(' CLASSIC' if model.endswith(' CLASSIC') else '')
    return model

def identity(v,profile=None):
    """Normalize cosmetic spelling differences, never infer an unknown model."""
    raw_make=clean(v.get('make'))
    raw_make=MAKE_ALIASES.get(raw_make,raw_make)
    raw_word=v.get('model','')
    raw_model=clean(raw_word)
    if '/' in str(raw_word): raw_model='/'.join(clean(x) for x in str(raw_word).split('/'))
    if raw_make in ('','UNKNOWN'):
        raw_make=next((name for name in MAKES if raw_model.startswith(name+' ')),'')
        if not raw_make:
            for alt,val in MAKE_ALIASES.items():
                if raw_model.startswith(alt+' '):
                    raw_make=val;raw_model=raw_model[len(alt)+1:];break
    profile=profile or v.get('_profile') or {}
    p_make=clean(profile.get('make'))
    trusted=(not profile.get('partial') and str(profile.get('year',''))==str(v.get('year',''))
             and bool(p_make) and (raw_make in ('','UNKNOWN',p_make) or {raw_make,p_make}=={'DODGE','RAM'}))
    if trusted and profile.get('model'):
        model=_model(p_make,profile['model'],clean(profile.get('series')),clean(profile.get('trim')))
        # VIN decodes can omit the useful submodel; enrich from the named listing without
        # replacing an explicit decoded submodel with conflicting text.
        raw=_model(p_make,raw_model)
        if model in ('SILVERADO','SIERRA','RX','ES','GS','IS','LS','GX','LX','F SERIES','E SERIES','EXPRESS','SAVANA') and (
            raw.startswith(model+' ') or (model in ('F SERIES','E SERIES') and raw.startswith(model[0]+'-'))):
            model=raw
        if p_make in ('DODGE','RAM') and model=='RAM':
            size=re.search(r'(?<!\d)(1500|2500|3500)(?!\d)',str(profile.get('series','')))
            if size: model='RAM '+size[0]
            elif raw in ('RAM 1500','RAM 2500','RAM 3500'): model=raw
        if p_make=='DODGE' and model=='CARAVAN GRAND CARAVAN' and raw in ('CARAVAN','GRAND CARAVAN'):
            model='GRAND CARAVAN' if int(v['year'])>=2008 else raw
        if p_make=='MERCEDES BENZ' and model=='M CLASS': model='ML CLASS'
        if p_make=='CHEVROLET' and model=='GMT 400':
            # A platform is not a model. Use an explicitly named pickup series or
            # a separately named listing; leave unresolved combined descriptions alone.
            size=re.fullmatch(r'(?:C/K |C K |C |K )?(1500|2500|3500)(?: SERIES)?',raw)
            compact=re.fullmatch(r'[CK](1500|2500|3500)',raw)
            if size or compact: model='C/K '+(size or compact)[1]
            elif raw=='EXPRESS' or raw.startswith('EXPRESS '):
                model=_model(p_make,raw,clean(profile.get('series')))
            elif raw in ('TAHOE','SUBURBAN'): model=raw
        return (('RAM' if model.startswith('RAM ') and p_make in ('DODGE','RAM') else p_make),model)
    if '/' in raw_model:
        return raw_make if raw_make!='UNKNOWN' else '',raw_model
    model=_model(raw_make,raw_model)
    make=raw_make if raw_make not in ('','UNKNOWN') else UNIQUE_MAKE.get(model,'')
    if not make and model.startswith('SILVERADO '): make='CHEVROLET'
    if not make and model.startswith('SIERRA '): make='GMC'
    if not make and (model=='EXPRESS' or model.startswith('EXPRESS ')): make='CHEVROLET'
    if not make and (model=='SAVANA' or model.startswith('SAVANA ')): make='GMC'
    if model.startswith('RAM ') and make in ('DODGE','RAM',''): make='RAM'
    return make,model or 'UNKNOWN'

@functools.lru_cache(maxsize=1)
def table():
    out=defaultdict(list)
    if not DATA.exists():
        return {}
    last={}
    for i,line in enumerate(DATA.read_text(encoding='utf8').splitlines(),1):
        if not line.strip() or line.startswith('#'): continue
        fields=line.split('\t')
        if len(fields)!=6: raise ValueError(f'Model generation row {i} needs 6 columns')
        make,model,first,end,confidence,source=fields
        first,end=int(first),int(end)
        k=(make,model)
        if first>end or first<=last.get(k,0): raise ValueError(f'Overlapping or invalid range on row {i}')
        if end-first+1>10: raise ValueError(f'Research range exceeds ten model years on row {i}')
        last[k]=end
        out[k].append((first,end,confidence,'' if source=='-' else source))
    return dict(out)

def generation_info(year, make, model):
    """Return the documented range and research confidence, or an exact-year fallback."""
    y=int(year)
    for first,last,confidence,source in table().get((make,model),()):
        if first<=y<=last:
            return (f'{first}-{last}' if first!=last else str(first), confidence, source)
    return str(y), 'exact-year fallback', ''

def generation(year,make,model):
    """Stable key and search-year label. This function makes no fitment claim."""
    group,_,_=generation_info(year,make,model)
    return group,group
