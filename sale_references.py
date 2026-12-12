"""Canonicalize user-pasted US eBay listing references; never fetch listings."""
import re
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOSTS = frozenset({'ebay.com', 'www.ebay.com', 'm.ebay.com', 'mobile.ebay.com'})
SHORT_HOST = 'ebay.us'
SHORT_PATH = re.compile(r'/m/[A-Za-z0-9]{3,32}/?')
ITEM_ID = re.compile(r'[0-9]{9,15}')
ITEM_PATH = re.compile(r'/itm/(?:[^/]+/)?([0-9]{9,15})/?')
REDIRECTS = frozenset({301, 302, 303, 307, 308})
BUSY = threading.BoundedSemaphore(4)
DIRECT_HELP = 'Paste an eBay listing link, an ebay.us share link, or the eBay item number.'
SHARE_HELP = 'This share link could not be resolved safely. Open it in eBay and paste the item number or the full US listing link.'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A Location header is data only. Never allow urllib to follow it.
        return None

def _link(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value)>2048 or '\\' in value or any(ord(ch)<33 or ord(ch)==127 for ch in value):
        return None
    if re.match(r'(?i)(?:www\.|m\.|mobile\.)?ebay\.com/', value) or re.match(r'(?i)ebay\.us/', value):
        value='https://'+value
    try:
        u=urlsplit(value)
    except ValueError:
        return None
    if u.scheme not in {'http','https'} or u.netloc.lower() not in HOSTS | {SHORT_HOST}:
        return None
    return u

def item_id(value):
    if isinstance(value,str) and ITEM_ID.fullmatch(value.strip()):
        return value.strip()
    u=_link(value)
    match=ITEM_PATH.fullmatch(u.path) if u and u.netloc.lower() in HOSTS else None
    return match[1] if match else None

def short_url(value):
    u=_link(value)
    if not u or u.netloc.lower()!=SHORT_HOST or not SHORT_PATH.fullmatch(u.path):
        return None
    # Pass only the share code, never caller-supplied tracking, query, credentials or fragments.
    return 'https://ebay.us'+u.path.rstrip('/')

def _location(url):
    req=Request(url,method='HEAD',headers={'User-Agent':'PartsFlipper/1.0 (user supplied eBay share reference)'})
    try:
        with build_opener(NoRedirect()).open(req,timeout=2.5):
            return None
    except HTTPError as exc:
        try:
            header=exc.headers.get_all('Location',[])
            return header[0] if exc.code in REDIRECTS and len(header)==1 else None
        finally:
            exc.close()
    except (OSError,URLError,ValueError):
        return None

def resolve_short(value):
    initial=short_url(value)
    if not initial:
        raise ValueError(DIRECT_HELP)
    if not BUSY.acquire(blocking=False):
        raise ValueError('Share-link lookup is busy. Paste the item number or try again.')
    try:
        url=initial
        # One share-chain redirect at most. No other hosts are contacted, even ebay.com.
        for _ in range(2):
            header=_location(url)
            if not isinstance(header,str) or len(header)>2048 or any(ord(ch)<33 or ord(ch)==127 for ch in header):
                break
            try:
                destination=urljoin(url,header)
            except ValueError:
                break
            # Only a user-pasted HTTP reference is upgraded; reject HTTP redirects.
            if not destination.lower().startswith('https://'):
                break
            direct=item_id(destination)
            if direct:
                return direct
            next_url=short_url(destination)
            if not next_url or next_url in (url,initial):
                break
            url=next_url
    finally:
        BUSY.release()
    raise ValueError(SHARE_HELP)

def canonical(id):
    return 'https://www.ebay.com/itm/'+id
