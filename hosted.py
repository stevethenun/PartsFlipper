"""Multi-user HTTPS deployment; TLS is terminated by the hosting provider."""
import os, secrets, time, threading, json, html, hashlib, re, csv, io, copy
from collections import deque
from http.cookies import SimpleCookie, CookieError
from urllib.parse import urlparse, parse_qs
from http.server import ThreadingHTTPServer
import app
import donor

USERNAME = os.environ.get('FLIPPER_USERNAME', 'SteveTheNun')
PASSWORD = os.environ.get('FLIPPER_PASSWORD', '')
PUBLIC_URL = os.environ.get('RENDER_EXTERNAL_URL', os.environ.get('FLIPPER_PUBLIC_URL','')).rstrip('/')
TTL = 7 * 24 * 3600
SESSIONS = {}; ATTEMPTS = deque(); AUTH_LOCK = app.LOCK
COOKIE = '__Host-flipper_session'
LOGIN = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#101718"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><title>Parts Flipper | Sign in</title><style>*{box-sizing:border-box}body{margin:0;background:#101718;color:#e8edeb;font:16px/1.5 system-ui;min-height:100dvh;display:grid;place-items:center;padding:24px}main{width:min(100%,410px);background:#192325;border:1px solid #344543;border-radius:24px;padding:28px}img{width:64px;height:64px;border-radius:16px}h1{font-size:30px;margin:12px 0 0}p{color:#a4b4b0}label{display:block;margin:18px 0 6px}input,button{font:inherit;width:100%;padding:14px;border-radius:12px}input{background:#101718;color:#fff;border:1px solid #4c615a}button{background:#a5e6a2;color:#102219;border:0;font-weight:750;margin-top:24px}.err{color:#ffaba5}small{color:#a4b4b0}</style></head><body><main><img src="/apple-touch-icon.png" alt=""><h1>Parts Flipper</h1><p>Private sourcing dashboard · Twin Cities, Memphis &amp; Texarkana</p><form method="post" action="/login"><label for="u">Username</label><input id="u" name="username" autocomplete="username" autocapitalize="none" required maxlength="128"><label for="p">Password</label><input id="p" type="password" name="password" autocomplete="current-password" required maxlength="512"><div class="err" role="alert">{message}</div><button>Sign in</button></form><p><small>Find it. Pull it. Flip it.</small></p></main></body></html>'''

# Keep the existing owner state untouched. Friend profiles live on the same persistent disk.
ACCOUNTS_FILE = app.DATA/'accounts.json'
ACCOUNTS = app.load(ACCOUNTS_FILE) if ACCOUNTS_FILE.exists() else {}
OWNER = USERNAME.casefold()
GLOBAL_KEYS = {'monitor','interval_hours','comps_feed'}

def save_accounts():
 tmp=ACCOUNTS_FILE.with_suffix('.tmp')
 tmp.write_text(json.dumps(ACCOUNTS,indent=2),encoding='utf-8'); os.chmod(tmp,0o600); tmp.replace(ACCOUNTS_FILE)

def password_hash(password,salt=None):
 salt=salt or secrets.token_hex(16)
 return salt, hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()

def new_profile():
 return {'settings':app.region_settings({**app.DEFAULTS,'origin':'','monitor':False,'comps_feed':''},False),'picks':{},'ledger':[],'comps':[]}

# Existing accounts retain all saved data. Existing friends choose their local yards.
for _account in ACCOUNTS.values():
 _account['profile']['settings']=app.region_settings(_account['profile']['settings'],False)

def subscriptions():
 return app.subscribed_yards()
app.SUBSCRIPTIONS=subscriptions

def merged_state(user):
 if user==OWNER: return {**app.STATE,'settings':app.region_settings(app.STATE['settings'])}
 profile=ACCOUNTS[user]['profile']; shared=app.STATE
 settings={**profile['settings'],'monitor':shared['settings']['monitor'],'interval_hours':shared['settings']['interval_hours'],'comps_feed':''}
 # Private comps can augment or replace shared listing evidence for this user only.
 def key(r): return (r['rule_id'],r['url'].split('?')[0].rstrip('/')) if r['url'] else (r['rule_id'],r['sold_date'],r['price'],r['notes'])
 comps={key(r):r for r in shared['comps']}
 comps.update({key(r):r for r in profile['comps']})
 return {**shared,'settings':settings,'picks':profile['picks'],'yard_checks':profile.get('yard_checks',{}),'ledger':profile['ledger'],'comps':list(comps.values()),'phone_market':profile.get('phone_market',{}),'phone_market_links':profile.get('phone_market_links',{}),'phone_fit':profile.get('phone_fit',{}),'phone_estimates':profile.get('phone_estimates',{}),'log':[]}

def revoke(user):
 for token,session in list(SESSIONS.items()):
  if session[0]==user: SESSIONS.pop(token,None)

def account_html(user,message='',issued=''):
 e=html.escape
 form=lambda action,body: '<form method="post" action="/account"><input type="hidden" name="action" value="'+action+'">'+body+'</form>'
 content='<p><a href="/">← Dashboard</a></p><h1>Account settings</h1><p>Signed in as '+e(USERNAME if user==OWNER else ACCOUNTS[user]['name'])+'</p><p role="status">'+e(message)+'</p>'
 if issued: content+='<p>One-time display: copy this password and share privately.</p><input readonly value="'+e(issued,quote=True)+'" onclick="this.select()">'
 if user==OWNER:
  content+='<h2>Invite a friend</h2>'+form('create','<label>Username<input name="username" required maxlength="32" pattern="[A-Za-z0-9_.-]{3,32}"></label><button>Create account &amp; generate password</button>')+'<h2>Friends</h2>'
  for k,a in sorted(ACCOUNTS.items()):
   hidden='<input type="hidden" name="username" value="'+e(k,quote=True)+'">'
   content+='<section><strong>'+e(a['name'])+'</strong> · '+('Disabled' if a['disabled'] else 'Active')+form('reset',hidden+'<button>Reset password</button>')+form('toggle',hidden+'<button>'+('Enable account' if a['disabled'] else 'Disable account')+'</button>')+'</section>'
  content+='<p>Owner password is managed in Render environment variables. Friend accounts and their data persist across deployments.</p>'
 else:
  content+='<h2>Change password</h2>'+form('change','<label>Current password<input type="password" name="current" autocomplete="current-password" required maxlength="512"></label><label>New password (12+ characters)<input type="password" name="new" autocomplete="new-password" minlength="12" maxlength="512" required></label><button>Change password</button>')
 return '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Parts Flipper accounts</title><style>*{box-sizing:border-box}body{background:#101718;color:#e8edeb;font:16px/1.5 system-ui;max-width:600px;padding:20px;margin:auto}a{color:#a5e6a2}section{border:1px solid #344543;padding:16px;border-radius:12px;margin:12px 0}input,button{font:inherit;width:100%;padding:12px;border-radius:10px;margin:8px 0}input{background:#192325;color:white;border:1px solid #52665e}button{background:#a5e6a2;color:#102219;border:0;font-weight:700}</style></head><body>'+content+'</body></html>'

def login_page(message=''):
 return LOGIN.replace('{message}',html.escape(message))

class Hosted(app.Handler):
 def end_headers(self):
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Referrer-Policy','same-origin')
  self.send_header('Permissions-Policy','camera=(), microphone=(), geolocation=()')
  self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://i.ebayimg.com; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
  self.send_header('Strict-Transport-Security','max-age=31536000')
  super().end_headers()
 def token(self):
  try:
   c=SimpleCookie(); c.load(self.headers.get('Cookie','')); return c[COOKIE].value if COOKIE in c else ''
  except CookieError: return ''
 def user(self):
  with AUTH_LOCK:
   session=SESSIONS.get(self.token())
   if not session or session[1]<=time.time(): return None
   user=session[0]
   return user if user==OWNER or (user in ACCOUNTS and not ACCOUNTS[user]['disabled']) else None
 def authenticated(self): return self.user() is not None
 def redirect(self,url,cookie=None):
  self.send_response(303); self.send_header('Location',url); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length','0')
  if cookie: self.send_header('Set-Cookie',cookie)
  self.end_headers()
 def cookie(self,token,age): return f'{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={age}'
 def permitted_origin(self):
  # No cross-origin mutations, even when authenticated.
  origin=self.headers.get('Origin','')
  if PUBLIC_URL: return origin==PUBLIC_URL
  return origin=='https://'+self.headers.get('Host','')
 def do_GET(self):
  path=urlparse(self.path).path
  if path=='/health': return self.send({'ok':True,'version':os.environ.get('RENDER_GIT_COMMIT','')[:7]})
  if path in ('/manifest.webmanifest','/icon-192.png','/icon-512.png','/apple-touch-icon.png'): return super().do_GET()
  if path=='/login':
   if self.authenticated(): return self.redirect('/')
   return self.send(login_page(),'text/html; charset=utf-8')
  if not self.authenticated():
   if path.startswith('/api/'): return self.send({'error':'Sign in required'},code=401)
   return self.redirect('/login')
  if path=='/api/vehicle-research':
   with AUTH_LOCK:
    user=self.user()
    if user is None: return self.send({'error':'Sign in required'},code=401)
    state=merged_state(user)
   return self.serve_vehicle_research(state)
  if path=='/api/vehicle-parts':
   query=parse_qs(urlparse(self.path).query)
   with AUTH_LOCK:
    user=self.user()
    if user is None: return self.send({'error':'Sign in required'},code=401)
    state=merged_state(user)
   try: return self.send(app.vehicle_detail(state,query.get('yard',[''])[0],query.get('id',[''])[0]))
   except ValueError as e: return self.send({'error':str(e)},code=400)
   except LookupError as e: return self.send({'error':str(e)},code=404)
  if path=='/api/donor':
   query=parse_qs(urlparse(self.path).query)
   vin=query.get('vin',[''])[0].strip().upper()
   yard=query.get('yard',[''])[0].strip()
   anchor=query.get('part',[''])[0]
   try:
    with AUTH_LOCK:
     user=self.user()
     if user is None: return self.send({'error':'Sign in required'},code=401)
     snapshot=donor.snapshot(merged_state(user),vin,yard)
    # Don't hold the authentication or inventory lock during the bounded VIN lookup.
    return self.send(donor.report(snapshot,anchor))
   except ValueError as e: return self.send({'error':str(e)},code=400)
   except LookupError as e: return self.send({'error':str(e)},code=404)
  if path=='/api/directory':
   try:
    state=parse_qs(urlparse(self.path).query).get('state',[''])[0].upper()
    rows=app.directory(state)
    return self.send({'yards':rows})
   except Exception as e: return self.send({'error':str(e)},code=400)
  with AUTH_LOCK:
   user=self.user()
   if user is None: return self.redirect('/login')
   if path=='/account': return self.send(account_html(user),'text/html; charset=utf-8')
   if path=='/api/sweep': return self.send(app.sweep_view(merged_state(user)))
   if path in ('/api/state','/api/export'):
    data=app.view(merged_state(user)); data['account']={'username':USERNAME if user==OWNER else ACCOUNTS[user]['name'],'owner':user==OWNER}
    return self.send(data,filename='flipper-snapshot.json' if path=='/api/export' else None)
  return super().do_GET()
 def do_POST(self):
  path=urlparse(self.path).path
  if not self.permitted_origin(): return self.send({'error':'Origin check failed'},code=403)
  if path=='/login':
   if not self.headers.get('Content-Type','').startswith('application/x-www-form-urlencoded'): return self.send({'error':'Form required'},code=415)
   try: n=int(self.headers.get('Content-Length','0'))
   except ValueError: n=0
   if not 0<n<=8192: return self.send({'error':'Invalid form size'},code=400)
   with AUTH_LOCK:
    stamp=time.time()
    while ATTEMPTS and ATTEMPTS[0]<stamp-60: ATTEMPTS.popleft()
    if len(ATTEMPTS)>=10: return self.send(login_page('Too many attempts. Try again in one minute.'),'text/html; charset=utf-8',429)
    ATTEMPTS.append(stamp)
   try: f=parse_qs(self.rfile.read(n).decode('utf-8')); u=f.get('username',[''])[0]; p=f.get('password',[''])[0]
   except (UnicodeError,ValueError): return self.send(login_page('Invalid sign-in.'),'text/html; charset=utf-8',400)
   user=u.strip().casefold()
   with AUTH_LOCK:
    a=ACCOUNTS.get(user)
    if user==OWNER: valid=bool(PASSWORD and secrets.compare_digest(p.encode(),PASSWORD.encode()))
    else:
     _,hashed=password_hash(p,a['salt'] if a else '0'*32)
     valid=bool(a and not a['disabled'] and secrets.compare_digest(hashed,a['hash']))
    if not valid: return self.send(login_page('Incorrect username or password.'),'text/html; charset=utf-8',401)
    token=secrets.token_urlsafe(32)
    for k in list(SESSIONS):
     if SESSIONS[k][1]<time.time(): SESSIONS.pop(k,None)
    SESSIONS.pop(self.token(),None); SESSIONS[token]=(user,time.time()+TTL)
   return self.redirect('/',self.cookie(token,TTL))
  if not self.authenticated(): return self.send({'error':'Sign in required'},code=401)
  if path=='/api/vehicle-sales': return self.vehicle_sales_post()
  if path=='/api/vehicle-estimate': return self.vehicle_sales_post(app.phone_estimates)
  if path=='/logout':
   with AUTH_LOCK: SESSIONS.pop(self.token(),None)
   return self.redirect('/login',self.cookie('',0))
  with AUTH_LOCK:
   user=self.user()
   if user is None: return self.send({'error':'Sign in required'},code=401)
   if path=='/account': return self.account_post(user)
   if path=='/api/region': return self.region_post(user)
   if user==OWNER: return super().do_POST()
   if path=='/api/refresh': return self.send({'error':'The owner controls the shared scanner.'},code=403)
   return self.friend_post(user,path)
 def vehicle_sales_post(self,module=None):
  module=module or app.phone_sales
  try:
   if not self.headers.get('Content-Type','').startswith('application/json'): raise ValueError('JSON required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=16384: raise ValueError('Invalid body size')
   payload=json.loads(self.rfile.read(n))
   with AUTH_LOCK:
    user=self.user()
    if user is None: return self.send({'error':'Sign in required'},code=401)
    state=merged_state(user)
   # The optional eBay share redirect is bounded and never runs under AUTH_LOCK.
   payload=app.phone_sales.prepare_shares(state,payload,app)
   with AUTH_LOCK:
    if self.user()!=user: return self.send({'error':'Sign in required'},code=401)
    if user==OWNER:
     count=app.store_owner_phone_sales(payload,module)
    else:
     old=ACCOUNTS[user]['profile']; profile=copy.deepcopy(old)
     count=module.save(profile,merged_state(user),payload,app)
     ACCOUNTS[user]['profile']=profile
     try: save_accounts()
     except OSError:
      ACCOUNTS[user]['profile']=old
      raise
   return self.send({'ok':True,'count':count})
  except (ValueError,TypeError,KeyError,AttributeError) as e: return self.send({'error':str(e)},code=400)
  except OSError: return self.send({'error':'Sold prices could not be saved. Try again.'},code=503)
 def region_post(self,user):
  try:
   if not self.headers.get('Content-Type','').startswith('application/json'): raise ValueError('JSON required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=100000: raise ValueError('Invalid body size')
   p=json.loads(self.rfile.read(n)); profile=app.STATE if user==OWNER else ACCOUNTS[user]['profile']; current=app.region_settings(profile['settings'],user==OWNER)
   if 'add' in p: raise ValueError('Choose one of the listed trip cities; their yards are preconfigured.')
   profile['settings']=app.update_region(current,p)
   if user==OWNER: app.save()
   else: save_accounts()
   return self.send({'ok':True})
  except (ValueError,KeyError,TypeError,AttributeError) as e: return self.send({'error':str(e)},code=400)
 def account_post(self,user):
  try:
   if not self.headers.get('Content-Type','').startswith('application/x-www-form-urlencoded'): raise ValueError('Form required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=8192: raise ValueError('Invalid form size')
   f={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode()).items()}; action=f.get('action'); k=f.get('username','').strip().casefold(); issued=''
   if user==OWNER and action in ('create','reset','toggle'):
    if action=='create':
     name=f.get('username','').strip()
     if not re.fullmatch(r'[A-Za-z0-9_.-]{3,32}',name) or k==OWNER or k in ACCOUNTS: raise ValueError('Choose a unique username, 3–32 letters, digits, dots, underscores or hyphens.')
     if len(ACCOUNTS)>=100: raise ValueError('Account limit reached')
     issued=secrets.token_urlsafe(18); salt,h=password_hash(issued); ACCOUNTS[k]={'name':name,'salt':salt,'hash':h,'disabled':False,'profile':new_profile()}
    elif k not in ACCOUNTS: raise ValueError('Unknown friend')
    elif action=='reset':
     issued=secrets.token_urlsafe(18); ACCOUNTS[k]['salt'],ACCOUNTS[k]['hash']=password_hash(issued); revoke(k)
    else: ACCOUNTS[k]['disabled']=not ACCOUNTS[k]['disabled']; revoke(k)
   elif user!=OWNER and action=='change':
    a=ACCOUNTS[user]; new=f.get('new',''); _,old=password_hash(f.get('current',''),a['salt'])
    if not secrets.compare_digest(old,a['hash']): raise ValueError('Current password is incorrect')
    if not 12<=len(new)<=512: raise ValueError('New password must be 12–512 characters')
    a['salt'],a['hash']=password_hash(new); revoke(user); save_accounts(); return self.redirect('/login',self.cookie('',0))
   else: return self.send({'error':'Not allowed'},code=403)
   save_accounts(); return self.send(account_html(user,'Saved.',issued),'text/html; charset=utf-8')
  except (ValueError,KeyError,UnicodeError) as e: return self.send(account_html(user,str(e)),'text/html; charset=utf-8',400)
 def friend_post(self,user,path):
  try:
   if not self.headers.get('Content-Type','').startswith('application/json'): raise ValueError('JSON required')
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=3_000_000: raise ValueError('Invalid body size')
   p=json.loads(self.rfile.read(n)); profile=copy.deepcopy(ACCOUNTS[user]['profile'])
   if path=='/api/settings':
    if GLOBAL_KEYS.intersection(p): return self.send({'error':'Shared scanner settings are owner-only'},code=403)
    profile['settings']=app.validated_settings(p,profile['settings'])
   elif path=='/api/yard-check':
    app.record_yard_check(profile,merged_state(user),p)
   elif path=='/api/pick':
    if p['status'] not in ('','found','purchased','skip'): raise ValueError('Unknown status')
    state=merged_state(user)
    if not app.valid_pick_id(state,p['id']): raise ValueError('Unknown opportunity')
    profile['picks'][p['id']]=p['status']
   elif path=='/api/ledger':
    row={'date':app.iso_date(p['date']),'part':str(p['part'])[:300]}
    for k in ('cost','sale','shipping','fees','other'): row[k]=app.valid_number(p.get(k,0),0,100000)
    row['profit']=round(row['sale']-row['cost']-row['shipping']-row['fees']-row['other'],2); profile['ledger'].append(row)
   elif path=='/api/comps':
    if 'csv' in p:
     reader=csv.DictReader(io.StringIO(p['csv'].lstrip('\ufeff')))
     if not {'rule_id','sold_date','price','status','url'}<=set(reader.fieldnames or []): raise ValueError('Required columns: rule_id,sold_date,price,status,url')
     rows=[app.normalize_comp(r) for r in reader]
    else: rows=[app.normalize_comp(p)]
    if not rows: raise ValueError('Empty import')
    key=lambda r:(r['rule_id'],r['url'].split('?')[0].rstrip('/')) if r['url'] else (r['rule_id'],r['sold_date'],r['price'],r['notes'])
    comps={key(r):r for r in profile['comps']}; comps.update({key(r):r for r in rows}); profile['comps']=list(comps.values())
   else: return self.send({'error':'Not found'},code=404)
   old_profile=ACCOUNTS[user]['profile']
   ACCOUNTS[user]['profile']=profile
   try: save_accounts()
   except OSError:
    ACCOUNTS[user]['profile']=old_profile
    return self.send({'error':'Could not save. Please try again.'},code=500)
   return self.send({'ok':True})
  except (ValueError,KeyError,TypeError,AttributeError) as e: return self.send({'error':str(e)},code=400)

def apply_owner_memphis_origin():
 # Owner-only departure preset; never expose the configured address in source code or friend profiles.
 origin=os.environ.get('FLIPPER_MEMPHIS_ORIGIN','').strip()
 zip_code=os.environ.get('FLIPPER_MEMPHIS_ZIP','').strip()
 if not origin: return
 if zip_code and not re.fullmatch(r'\d{5}',zip_code): raise ValueError('Invalid Memphis departure ZIP')
 marker=hashlib.sha256((origin+'|'+zip_code).encode()).hexdigest()
 with app.LOCK:
  if app.STATE.get('memphis_origin_preset')==marker: return
  current=app.region_settings(app.STATE['settings'])
  original_city=current['trip_city']
  memphis=app.choose_city(current,'memphis')
  if memphis['origin']!=origin:
   options=copy.deepcopy(memphis.get('yard_options',{}))
   for y in app.MEMPHIS_YARDS:
    if y in options:
     options[y]['verified']=False
     options[y]['miles']=None
   memphis['yard_options']=options
  memphis['origin']=origin
  memphis['home_zip']=zip_code
  app.STATE['settings']=app.choose_city(memphis,original_city)
  app.STATE['memphis_origin_preset']=marker
  app.save()

def initial_refresh_then_scheduler():
 # One requested rollout refresh; no recurring setting is changed.
 try:
  if PUBLIC_URL=='https://parts-flipper.onrender.com':
   app.refresh(release_key='2026-12-06-day-plan-inventory')
   app.refresh(only_yards=list(app.TEXARKANA_YARDS),release_key='2026-12-10-texarkana')
   app.refresh(only_yards=list(app.LEGACY_YARDS),release_key='2026-12-11-full-twin-cities-trip')
 except Exception:
  print('Day Plan initial refresh could not finish',flush=True)
 app.scheduler()

def main():
 if len(PASSWORD)<12: raise SystemExit('Set FLIPPER_PASSWORD to a unique password at least 12 characters long.')
 if not PUBLIC_URL.startswith('https://'): raise SystemExit('Set RENDER_EXTERNAL_URL or FLIPPER_PUBLIC_URL to the public HTTPS origin.')
 apply_owner_memphis_origin()
 app.save(); threading.Thread(target=initial_refresh_then_scheduler,daemon=True).start()
 server=ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','10000'))),Hosted)
 print('Parts Flipper cloud service listening',flush=True); server.serve_forever()

if __name__=='__main__': main()
