import os, sqlite3, secrets, hashlib, hmac, time, re, html, smtplib, ssl
from email.message import EmailMessage
from urllib.parse import parse_qs
from contextlib import contextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
PROD = os.getenv('APP_ENV') == 'production' or os.getenv('VERCEL') == '1'
DB = os.getenv('DATABASE_PATH', 'auth.db')
BASE = os.getenv('BASE_URL', 'http://localhost:8000').rstrip('/')
import psycopg
from psycopg.rows import dict_row
import json
from urllib.request import Request as MailRequest, urlopen
PG=os.getenv('DATABASE_URL')
API=os.getenv('RESEND_API_KEY')
TEST_EMAIL=os.getenv('RESET_TEST_EMAIL','').strip().lower()
if PROD and 'resend.dev' in os.getenv('EMAIL_FROM','') and not TEST_EMAIL:
    raise RuntimeError('Test sender requires RESET_TEST_EMAIL')
if PROD and (not BASE.startswith('https://') or not PG or not API or not os.getenv('EMAIL_FROM')):
    raise RuntimeError('Set HTTPS BASE_URL, DATABASE_URL, RESEND_API_KEY and EMAIL_FROM')

class Database:
    def __init__(self, connection):
        self.connection=connection
    def execute(self, sql, params=()):
        if PG:
            sql=sql.replace('?', '%s')
        return self.connection.execute(sql, params)
    def executescript(self, schema):
        if PG:
            schema=schema.replace('id INTEGER PRIMARY KEY','id SERIAL PRIMARY KEY')
        for statement in schema.split(';'):
            if statement.strip():
                self.execute(statement)

from psycopg_pool import ConnectionPool
from starlette.concurrency import run_in_threadpool

if PG:
    options=dict(sslmode='verify-full',sslrootcert=ssl.get_default_verify_paths().cafile or 'system') if PROD else {}
    pool=ConnectionPool(PG, min_size=1, max_size=5, timeout=12, open=True,
                        kwargs=dict(connect_timeout=10,row_factory=dict_row,**options),
                        check=ConnectionPool.check_connection)

@contextmanager
def connection():
    if PG:
        with pool.connection() as conn:
            yield Database(conn)
        return
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        with c: yield Database(c)
    finally: c.close()
from threading import Lock

_schema_lock = Lock()
_schema_ready = False

def ensure_schema():
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        with connection() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS resets(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY,count INTEGER NOT NULL,expires INTEGER NOT NULL);''')
        _schema_ready = True

@contextmanager
def db():
    ensure_schema()
    with connection() as c:
        yield c

@app.exception_handler(psycopg.OperationalError)
async def unavailable(request, exc):
    return HTMLResponse('<h1>Database temporarily unavailable</h1><p>Please try again in a few seconds.</p><a href="/login">Return to login</a>', status_code=503, headers={'Retry-After':'5','Cache-Control':'no-store'})

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(p):
    salt=secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def verify(p, stored):
    salt, expected=stored.split(':')
    return hmac.compare_digest(expected,hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex())
DUMMY=password_hash('not-a-real-password')
def cookie(response,key,value,age):
    response.set_cookie(key,value,max_age=age,httponly=True,secure=PROD,samesite='lax',path='/')
def user(request):
    if not request.cookies.get("session"):
        return None
    with db() as c:
        return c.execute('SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id WHERE token=? AND expires>?',(digest(request.cookies.get('session','')),time.time())).fetchone()
def page(request,title,body,status=200):
    csrf=request.cookies.get('csrf') or secrets.token_urlsafe(32)
    body=body.replace('@@CSRF@@',html.escape(csrf,quote=True))
    response=HTMLResponse(f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} | AuthSpace</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#eef2ff;font:16px system-ui;color:#172554;min-height:100vh;display:grid;place-items:center;padding:24px}}main{{background:white;padding:36px;border-radius:22px;width:min(100%,440px);box-shadow:0 20px 60px #17255418}}small{{color:#6366f1;font-weight:bold;letter-spacing:2px}}h1{{margin:12px 0}}label{{display:block;margin-top:16px}}input,button{{width:100%;padding:13px;border-radius:9px;border:1px solid #cbd5e1;margin-top:6px;font:inherit}}button{{background:#4338ca;color:white;border:0;margin-top:24px;cursor:pointer}}a{{color:#4338ca}}.error{{color:#b91c1c}}p{{line-height:1.5}}</style><main><small>AUTHSPACE / SECURE ACCESS</small><h1>{title}</h1>{body}</main></html>''',status_code=status)
    cookie(response,'csrf',csrf,86400)
    return response

def form(fields,button): return '<form method="post"><input type="hidden" name="csrf" value="@@CSRF@@">'+fields+f'<button>{button}</button></form>'
EMAIL='<label>Email<input name="email" type="email" required maxlength="254" autocomplete="email"></label>'
PASS='<label>Password<input name="password" type="password" required maxlength="128" autocomplete="current-password"></label>'
NEW=PASS.replace('current-password','new-password')+'<label>Confirm password<input name="confirm" type="password" required maxlength="128" autocomplete="new-password"></label>'
LINKS='<p><a href="/login">Login</a> · <a href="/signup">Create account</a> · <a href="/forgot">Forgot password?</a></p>'
def screen(r,path,error='',status=200):
    title,fields,button={'signup':('Create account',EMAIL+NEW,'Sign up'),'login':('Welcome back',EMAIL+PASS,'Log in'),'forgot':('Reset password',EMAIL,'Send reset link'),'reset':('Choose a new password',NEW,'Update password')}[path]
    if path=='forgot' and TEST_EMAIL:
        fields='<p>Test mode. Only the site owner can receive a reset email.</p>'+fields
    return page(r,title,(f'<p class="error" role="alert">{html.escape(error)}</p>' if error else '')+form(fields,button)+LINKS,status)
def redirect(path): return RedirectResponse(path,status_code=303)
@app.middleware('http')
async def security(request,call_next):
    response=await call_next(request)
    for k,v in {'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}.items(): response.headers[k]=v
    if PROD: response.headers['Strict-Transport-Security']='max-age=31536000'
    return response
@app.get('/health')
async def health():
    # Render checks process liveness even while PostgreSQL is waking up.
    return {'status':'ok'}

@app.get('/ready')
def ready():
    with db() as c: c.execute('SELECT 1')
    return {'status':'ok'}
@app.get('/')
def home(r:Request): return redirect('/dashboard' if r.cookies.get('session') else '/login')
@app.get('/dashboard')
def dashboard(r:Request):
    u=user(r)
    if not u: return redirect('/login')
    return page(r,'Your dashboard','<p>Signed in as <strong>'+html.escape(u['email'])+'</strong>.</p><form method="post" action="/logout"><input type="hidden" name="csrf" value="@@CSRF@@"><button>Log out</button></form>')
@app.get('/{path}')
def get_form(r:Request,path:str):
    if path not in ('signup','login','forgot','reset'): return page(r,'Not found',LINKS,404)
    return screen(r,path)
def send_reset(email,token):
    link=BASE+'/reset?token='+token
    if API:
        payload={'from':os.environ['EMAIL_FROM'],'to':[email],
                 'subject':'Reset your AuthSpace password',
                 'text':'Use this link within 30 minutes: '+link}
        req=MailRequest('https://api.resend.com/emails',data=json.dumps(payload).encode(),
                        headers={'Authorization':'Bearer '+API,'Content-Type':'application/json','User-Agent':'AuthSpace/1.0'})
        with urlopen(req,timeout=10) as response:
            response.read()
        return
    if not os.getenv('SMTP_HOST'):
        print('LOCAL DEVELOPMENT reset link:',link,flush=True); return
    msg=EmailMessage(); msg['From']=os.environ['SMTP_FROM']; msg['To']=email; msg['Subject']='Reset your AuthSpace password'; msg.set_content('This link expires in 30 minutes: '+link)
    with smtplib.SMTP(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','587')),timeout=10) as s:
        s.starttls(context=ssl.create_default_context())
        if os.getenv('SMTP_USER'): s.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
        s.send_message(msg)
@app.post('/{path}')
async def submit(r:Request,path:str):
    if path not in ('signup','login','forgot','reset','logout'): return page(r,'Not found',LINKS,404)
    raw=b''
    async for chunk in r.stream():
        raw+=chunk
        if len(raw)>8192: return page(r,'Request too large',LINKS,413)
    try: data={k:v[0] for k,v in parse_qs(raw.decode(),max_num_fields=10).items()}
    except (ValueError,UnicodeError): return page(r,'Invalid request',LINKS,400)
    csrf=r.cookies.get('csrf','')
    if not csrf or not hmac.compare_digest(csrf.encode(),data.get('csrf','').encode()): return page(r,'Invalid form session','<p>Reload the form and try again.</p>'+LINKS,403)
    return await run_in_threadpool(process_form,r,path,data)

def process_form(r,path,data):
    now=int(time.time()); email=data.get('email','').strip().lower(); p=data.get('password','')
    if path=='logout':
        with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(digest(r.cookies.get('session','')),))
        response=redirect('/login'); response.delete_cookie('session',secure=PROD,httponly=True,samesite='lax'); return response
    with db() as c:
        c.execute('DELETE FROM attempts WHERE expires<=?',(now,))
        key=path+':'+(r.client.host if r.client else 'unknown')
        c.execute('INSERT INTO attempts VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=attempts.count+1',(key,now+900))
        if c.execute('SELECT count FROM attempts WHERE key=?',(key,)).fetchone()["count"]>15: return screen(r,path,'Too many attempts. Try again in 15 minutes.',429)
    if path in ('signup','login','forgot') and (len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email)): return screen(r,path,'Enter a valid email.',400)
    if path in ('signup','reset') and (not 12<=len(p)<=128 or p!=data.get('confirm')): return screen(r,path,'Use 12–128 characters and matching passwords.',400)
    if path=='signup':
        try:
            with db() as c: c.execute('INSERT INTO users(email,password) VALUES(?,?)',(email,password_hash(p)))
        except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation): return screen(r,path,'Unable to create account. Try login or another email.',400)
        return redirect('/login')
    if path=='login':
        with db() as c:
            u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
            if len(p)>128 or not verify(p,u['password'] if u else DUMMY) or not u: return screen(r,path,'Invalid email or password.',401)
            token=secrets.token_urlsafe(32)
            c.execute('DELETE FROM sessions WHERE expires<=? OR token=?',(now,digest(r.cookies.get('session',''))))
            c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),u['id'],now+86400))
        response=redirect('/dashboard'); cookie(response,'session',token,86400); return response
    if path=='forgot':
        if TEST_EMAIL and email!=TEST_EMAIL:
            return screen(r,path,'Email delivery is limited to the site owner.',403)
        with db() as c:
            u=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()
            if u:
                token=secrets.token_urlsafe(32); c.execute('DELETE FROM resets WHERE user_id=? OR expires<=?',(u['id'],now)); c.execute('INSERT INTO resets VALUES(?,?,?)',(digest(token),u['id'],now+1800))
        if u:
            try: send_reset(email,token)
            except (OSError,smtplib.SMTPException) as exc:
                print('Reset delivery failed',getattr(exc,'code',type(exc).__name__),flush=True)
                if TEST_EMAIL:
                    return screen(r,path,'Could not send the email. Please try again later.',503)
        return page(r,'Check your email','<p>If the account exists, a reset link will be sent.</p>'+LINKS)
    with db() as c:
        if not PG: c.execute('BEGIN IMMEDIATE')
        row=c.execute('DELETE FROM resets WHERE token=? AND expires>? RETURNING user_id',(digest(r.query_params.get('token','')),now)).fetchone()
        if not row: return screen(r,path,'Invalid or expired reset link.',400)
        uid=row['user_id']; c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(p),uid)); c.execute('DELETE FROM resets WHERE user_id=?',(uid,)); c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
    return redirect('/login')
