"""Public creator hints. No video downloads or resale prices in this lane."""
import re
from urllib.parse import parse_qs, urlsplit

MAX_LEADS=240

def canonical(url):
    if not isinstance(url,str) or len(url)>350: raise ValueError('Invalid video URL')
    p=urlsplit(url)
    if p.scheme!='https' or p.username or p.password or p.port or not p.hostname: raise ValueError('Use a public video URL')
    host=p.hostname.removeprefix('www.').removeprefix('m.')
    parts=p.path.strip('/').split('/')
    if host in ('youtube.com','youtu.be'):
        if host=='youtu.be': token=parts[0] if len(parts)==1 else ''
        elif parts==['watch']: token=parse_qs(p.query).get('v',[''])[0]
        elif len(parts)==2 and parts[0]=='shorts': token=parts[1]
        else: token=''
        if re.fullmatch(r'[A-Za-z0-9_-]{11}',token): return 'https://www.youtube.com/watch?v='+token
    if host=='facebook.com' and len(parts)==2 and parts[0]=='reel' and re.fullmatch(r'\d{8,22}',parts[1]):
        return 'https://www.facebook.com/reel/'+parts[1]
    if host=='instagram.com' and len(parts)==2 and parts[0]=='reel' and re.fullmatch(r'[A-Za-z0-9_-]{7,24}',parts[1]):
        return 'https://www.instagram.com/reel/'+parts[1]+'/'
    if host=='tiktok.com' and len(parts)==3 and re.fullmatch(r'@[\w.]{1,40}',parts[0]) and parts[1]=='video' and re.fullmatch(r'\d{10,24}',parts[2]):
        return 'https://www.tiktok.com/'+'/'.join(parts)
    raise ValueError('Use a canonical public video URL, not login, share or profile links')

def validate(rows,categories):
    if not isinstance(rows,list) or len(rows)>MAX_LEADS: raise ValueError('Invalid video lead count')
    def clean(x,n):
        if not isinstance(x,str) or len(x)>n or any(ord(c)<32 for c in x): raise ValueError('Invalid video lead text')
        return x.strip()
    result={}
    for r in rows:
        if not isinstance(r,dict): raise ValueError('Invalid video lead row')
        url=canonical(r['url'])
        row={k:clean(r[k],n) for k,n in [('creator',70),('title',115),('make',30),('model',60),('part',90),('category',30),('verify',350)]}
        part_number=clean(r.get('part_number',''),30).upper()
        if part_number and not re.fullmatch(r'(?=.*\d)[A-Z0-9][A-Z0-9. -]{4,29}',part_number): raise ValueError('Invalid OEM label')
        start,end=r.get('year_start'),r.get('year_end')
        if (start is not None or end is not None) and not (type(start) is type(end) is int and 1981<=start<=end<=2099 and end-start<=25):
            raise ValueError('Invalid video donor years')
        if not all(row.values()) or row['category'] not in categories or not all(re.search(r'[A-Za-z0-9]',row[k]) for k in ('make','model','part')):
            raise ValueError('Video hints need a make, model, part, category and verification note')
        row.update(url=url,part_number=part_number,year_start=start,year_end=end)
        result[(url,row['make'].upper(),row['model'].upper(),row['category'],(part_number or row['part']).upper(),start,end)]=row
    return list(result.values())

def budget_jobs(exact, broad, budget, inventory_first=False):
    """Reserve slots without letting a new channel replace independent searches."""
    video=[j for j in broad if j['kind']=='video']
    generic=[j for j in broad if j['kind']=='category']
    lane_sizes=[round(budget*.3),budget//10] if inventory_first else [round(budget*.4),max(1,budget//4)]
    if inventory_first:
        # Round-robin regions and categories instead of filling the batch
        # with the largest yard or the same type of part on different cars.
        buckets={}
        for job in generic:
            region=tuple(job.get('yards',[]))
            category=job.get('label','').split(' · ',1)[0]
            buckets.setdefault((region,category),[]).append(job)
        generic=[]
        regions={}
        for region,category in buckets:
            regions.setdefault(region,[]).append(iter(buckets[region,category]))
        def interleave(iters):
            while iters:
                alive=[]
                for it in iters:
                    try: item=next(it)
                    except StopIteration: continue
                    alive.append(it)
                    yield item
                iters=alive
        generic=list(interleave([interleave(groups) for groups in regions.values()]))
    if len(video)>lane_sizes[1]:
        # A creator can’t take over the whole lane when other sources match.
        ordered=[]; deferred=[]; per_creator={}
        for job in video:
            creator=job['sources'][0]['creator'].casefold()
            if per_creator.get(creator,0)<max(1,lane_sizes[1]//2):
                ordered.append(job); per_creator[creator]=per_creator.get(creator,0)+1
            else: deferred.append(job)
        video=ordered+deferred
    a=exact[:lane_sizes[0]]; b=video[:lane_sizes[1]]; c=generic[:budget-len(a)-len(b)]
    extra=budget-len(a)-len(b)-len(c)
    extra_generic=generic[len(c):len(c)+extra]; c+=extra_generic; extra-=len(extra_generic)
    extra_exact=exact[len(a):len(a)+extra]; a+=extra_exact; extra-=len(extra_exact)
    b+=video[len(b):len(b)+extra]
    return a+b+c

def checks(entries,today,iso):
    """Deduplicated public clips already considered, including inconclusive ones."""
    if not isinstance(entries,list) or len(entries)>500: raise ValueError('Invalid reviewed-video history')
    result={}
    for r in entries:
        if not isinstance(r,dict): raise ValueError('Invalid video review row')
        url=canonical(r['url']); checked=iso(r['checked']); status=r['status']
        if status not in ('extracted','no_part_detail','source_limited') or checked>today:
            raise ValueError('Invalid video review result')
        stamp=checked.isoformat()
        if (today-checked).days<=365 and (url not in result or stamp>=result[url]['checked']):
            result[url]={'url':url,'checked':stamp,'status':status}
    return list(result.values())

def search_plan(day):
    """Rotating searches for the public web tool, not a crawler."""
    groups=[
        'Toyota Lexus Scion', 'Honda Acura Mazda Subaru', 'Ford Lincoln Mercury',
        'Chevy GMC Cadillac Pontiac', 'Dodge Ram Jeep Chrysler', 'Nissan Infiniti Suzuki',
        'BMW Mercedes Volkswagen Audi Volvo Land Rover Hyundai Kia']
    niches=['ABS actuator or body control module','overhead console trim or switches',
            'headlights mirrors or audio amplifier','rare OEM interior trim or gauge cluster']
    group=groups[day.weekday()].split()
    make=group[(day.toordinal()//7)%len(group)]
    category=niches[(day.toordinal()//7)%len(niches)]
    return [
        'site:youtube.com/watch junkyard parts flip what I pulled selling OEM used eBay',
        'site:youtube.com/shorts junkyard used car parts flip sold eBay '+make,
        'site:facebook.com/reel junkyard parts flipping exact parts what car '+make,
        'site:tiktok.com junkyard car parts reseller what to pull used OEM',
        'site:instagram.com/reel junkyard car parts eBay what sold used OEM',
        'junkyard car part reselling YouTube '+make+' '+category,
        'Net Profit Reselling OR Hustle With Hector OR Califlo Thrifts junkyard parts recent YouTube',
        'junkyard resale eBay overlooked parts '+category+' real sourcing video']
