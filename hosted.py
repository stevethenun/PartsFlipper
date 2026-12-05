"""Single-owner HTTPS deployment; TLS is terminated by the hosting provider."""
import os, secrets, time, threading, json, html
from collections import deque
from http.cookies import SimpleCookie, CookieError
from urllib.parse import urlparse, parse_qs
from http.server import ThreadingHTTPServer
import app

USERNAME = os.environ.get('FLIPPER_USERNAME', 'SteveTheNun')
PASSWORD = os.environ.get('FLIPPER_PASSWORD', '')
PUBLIC_URL = os.environ.get('RENDER_EXTERNAL_URL', os.environ.get('FLIPPER_PUBLIC_URL','')).rstrip('/')
TTL = 7 * 24 * 3600
SESSIONS = {}; ATTEMPTS = deque(); AUTH_LOCK = threading.Lock()
COOKIE = '__Host-flipper_session'
LOGIN = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#101718"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><title>Parts Flipper | Sign in</title><style>*{box-sizing:border-box}body{margin:0;background:#101718;color:#e8edeb;font:16px/1.5 system-ui;min-height:100dvh;display:grid;place-items:center;padding:24px}main{width:min(100%,410px);background:#192325;border:1px solid #344543;border-radius:24px;padding:28px}img{width:64px;height:64px;border-radius:16px}h1{font-size:30px;margin:12px 0 0}p{color:#a4b4b0}label{display:block;margin:18px 0 6px}input,button{font:inherit;width:100%;padding:14px;border-radius:12px}input{background:#101718;color:#fff;border:1px solid #4c615a}button{background:#a5e6a2;color:#102219;border:0;font-weight:750;margin-top:24px}.err{color:#ffaba5}small{color:#a4b4b0}</style></head><body><main><img src="/apple-touch-icon.png" alt=""><h1>Parts Flipper</h1><p>Private sourcing dashboard · Twin Cities</p><form method="post" action="/login"><label for="u">Username</label><input id="u" name="username" autocomplete="username" autocapitalize="none" required maxlength="128"><label for="p">Password</label><input id="p" type="password" name="password" autocomplete="current-password" required maxlength="512"><div class="err" role="alert">{message}</div><button>Sign in</button></form><p><small>Find it. Pull it. Flip it.</small></p></main></body></html>'''

def login_page(message=''):
 return LOGIN.replace('{message}',html.escape(message))

class Hosted(app.Handler):
 def end_headers(self):
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Referrer-Policy','no-referrer')
  self.send_header('Permissions-Policy','camera=(), microphone=(), geolocation=()')
  self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
  self.send_header('Strict-Transport-Security','max-age=31536000')
  super().end_headers()
 def token(self):
  try:
   c=SimpleCookie(); c.load(self.headers.get('Cookie','')); return c[COOKIE].value if COOKIE in c else ''
  except CookieError: return ''
 def authenticated(self):
  with AUTH_LOCK: return bool(self.token() and SESSIONS.get(self.token(),0)>time.time())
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
  if path=='/health': return self.send({'ok':True})
  if path in ('/manifest.webmanifest','/icon-192.png','/icon-512.png','/apple-touch-icon.png'): return super().do_GET()
  if path=='/login':
   if self.authenticated(): return self.redirect('/')
   return self.send(login_page(),'text/html; charset=utf-8')
  if not self.authenticated():
   if path.startswith('/api/'): return self.send({'error':'Sign in required'},code=401)
   return self.redirect('/login')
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
   match_u=secrets.compare_digest(u.encode(),USERNAME.encode()); match_p=secrets.compare_digest(p.encode(),PASSWORD.encode())
   if not (PASSWORD and match_u and match_p): return self.send(login_page('Incorrect username or password.'),'text/html; charset=utf-8',401)
   token=secrets.token_urlsafe(32)
   with AUTH_LOCK:
    for k in list(SESSIONS):
     if SESSIONS[k]<time.time(): SESSIONS.pop(k,None)
    SESSIONS.pop(self.token(),None); SESSIONS[token]=time.time()+TTL
   return self.redirect('/',self.cookie(token,TTL))
  if not self.authenticated(): return self.send({'error':'Sign in required'},code=401)
  if path=='/logout':
   with AUTH_LOCK: SESSIONS.pop(self.token(),None)
   return self.redirect('/login',self.cookie('',0))
  return super().do_POST()

def main():
 if len(PASSWORD)<12: raise SystemExit('Set FLIPPER_PASSWORD to a unique password at least 12 characters long.')
 if not PUBLIC_URL.startswith('https://'): raise SystemExit('Set RENDER_EXTERNAL_URL or FLIPPER_PUBLIC_URL to the public HTTPS origin.')
 app.save(); threading.Thread(target=app.scheduler,daemon=True).start()
 server=ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','10000'))),Hosted)
 print('Parts Flipper cloud service listening',flush=True); server.serve_forever()

if __name__=='__main__': main()
