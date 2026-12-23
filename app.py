"""Karigar Pragati: server-side loyalty portal. Run python app.py after setup."""
import os, re, csv, io, sqlite3, secrets, hashlib, hmac, time, getpass, sys, asyncio, threading, webbrowser, ipaddress
from pathlib import Path
from contextlib import contextmanager, asynccontextmanager
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, quote
import notifications
import store_data
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('KARIGAR_DB',str(ROOT/'data'/'karigar.sqlite3')))
ADMIN_PHONE='7004837998'; ADMIN_NAME='Jeet Kumar'
SECURE=os.environ.get('KARIGAR_SECURE_COOKIE')=='1'
RULES={'plumbing':('Plumbing fittings','₹1,000',1000,10),'electrical':('Electrical wires & switches','₹1,000',1000,8),'paint':('Paint, putty & waterproofing','₹1,000',1000,12),'cement':('Cement','10 bags',10,5),'tmt':('TMT steel','1 tonne',1,15),'tiles':('Tiles & flooring chemicals','₹1,000',1000,10)}
GIFTS=[('bronze','Bronze',500,'Professional toolkit + digital member ID','🧰'),('silver','Silver',1500,'Premium hand-tool set + priority site delivery','🎁'),('gold','Gold',3500,'Smartphone or power tool kit + contractors meet invitation','🏆')]
TRADES=['Electrician','Plumber & Fitter','Mason / Civil Worker','Painter','General Contractor','Mechanic','Other']
SETUP_KEY=None
ADMIN_RESET_MODE=False
CATALOGUE=ROOT/'Karigar_Product_Points.csv'
TEMPLATE=Environment(loader=FileSystemLoader(ROOT/'templates'),autoescape=select_autoescape(['html']))

def now(): return int(time.time())
def date(t): return time.strftime('%d %b %Y %H:%M',time.localtime(t))
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(p):
    salt=secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()
def check_password(p,h):
    if not h or len(p)>128: return False
    salt,expected=h.split(':'); actual=hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()
    return hmac.compare_digest(actual,expected)
def valid_password(p): return 8<=len(p)<=128
def phone_ok(p): return bool(re.fullmatch(r'[6-9][0-9]{9}',p))
def wa(phone,msg): return 'https://wa.me/91'+phone+'?text='+quote(msg,safe='')
def tier(n): return 'Gold' if n>=3500 else 'Silver' if n>=1500 else 'Bronze' if n>=500 else 'Starter'
@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=15000')
    try:
        yield c; c.commit()
    except BaseException:
        c.rollback(); raise
    finally: c.close()

def init_db():
    with db() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member', trade TEXT NOT NULL DEFAULT '', area TEXT NOT NULL DEFAULT '', referral TEXT UNIQUE, referred_by INTEGER REFERENCES users(id), status TEXT NOT NULL DEFAULT 'pending', points INTEGER NOT NULL DEFAULT 0 CHECK(points>=0), earned INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, csrf TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), delta INTEGER NOT NULL, note TEXT NOT NULL, invoice TEXT UNIQUE, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS claims(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), gift TEXT NOT NULL, cost INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS resets(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL DEFAULT 'requested', token TEXT UNIQUE, expires INTEGER, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS limits(key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, admin_id INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, brand TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, details TEXT NOT NULL, price REAL, reference_points INTEGER, review TEXT NOT NULL, source TEXT NOT NULL, pages TEXT NOT NULL, UNIQUE(brand,code));
        CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), product_id INTEGER REFERENCES products(id), category TEXT NOT NULL, quantity TEXT NOT NULL, unit TEXT NOT NULL, net_paise INTEGER, invoice TEXT UNIQUE NOT NULL, points INTEGER NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS whatsapp_outbox(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), event TEXT NOT NULL, member TEXT NOT NULL, mobile TEXT NOT NULL, details TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', provider_status TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, updated INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_products_brand_code ON products(brand,code);
        CREATE INDEX IF NOT EXISTS idx_outbox_status ON whatsapp_outbox(status,id);
        ''')
        store_data.seed(c)
        if 'consent_at' not in {r['name'] for r in c.execute('PRAGMA table_info(users)')}:
            c.execute('ALTER TABLE users ADD COLUMN consent_at INTEGER')
        # A process could stop during the provider request; don't silently send a duplicate.
        c.execute("UPDATE whatsapp_outbox SET status='unknown',provider_status='Interrupted before result was recorded; verify before retry.' WHERE status='processing'")
        if CATALOGUE.exists():
            with CATALOGUE.open(encoding='utf-8-sig',newline='') as f:
                rows=[]
                for r in csv.DictReader(f):
                    code=r['Item code'].strip()
                    if not code: continue
                    price=r['Catalogue unit price INR (reference)']
                    pts=r['Indicative points for one item at listed price']
                    rows.append((r['Brand'],code,r['Product name / extracted label'],r['Series / category'],r['Size / details'],float(price) if price else None,int(pts) if pts else None,r['Price review status'],r['Source PDF'],r['PDF page(s)']))
                c.executemany('INSERT OR IGNORE INTO products(brand,code,name,category,details,price,reference_points,review,source,pages) VALUES(?,?,?,?,?,?,?,?,?,?)',rows)
        else:
            raise RuntimeError('Missing Karigar_Product_Points.csv. Extract the complete ZIP into one folder.')

def setup_admin(reset=False):
    init_db()
    with db() as c: existing=c.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if existing and not reset: print('Admin already configured.'); return
    print('Configure administrator:',ADMIN_NAME,ADMIN_PHONE)
    p=getpass.getpass('Admin password (minimum 8 characters): ')
    if not valid_password(p) or p!=getpass.getpass('Confirm password: '): raise SystemExit('Invalid or mismatched password. Run again.')
    with db() as c:
        if existing:
            c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(p),existing['id'])); c.execute('DELETE FROM sessions WHERE user_id=?',(existing['id'],))
        else: c.execute("INSERT INTO users(name,phone,password,role,status,created) VALUES(?,?,?,'admin','active',?)",(ADMIN_NAME,ADMIN_PHONE,password_hash(p),now()))
    print('Admin password saved securely.')

def admin_exists():
    with db() as c: return bool(c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone())

def local_client(req):
    try: return req.client is not None and ipaddress.ip_address(req.client.host).is_loopback
    except ValueError: return False

async def setup_page(req):
    global SETUP_KEY
    key=req.query_params.get('key','') if req.method=='GET' else req.state.form.get('setup_key','')
    if (admin_exists() != ADMIN_RESET_MODE) or not SETUP_KEY or not local_client(req) or not hmac.compare_digest(key.encode(),SETUP_KEY.encode()):
        return error(req,'Initial setup is available only through the private link printed by the local launcher, and only before an administrator exists.',403)
    if req.method=='GET': return page(req,'setup',setup_key=key,reset_mode=ADMIN_RESET_MODE)
    f=req.state.form; p=f.get('password','')
    if not valid_password(p) or p!=f.get('confirm'): return page(req,'setup',setup_key=key,reset_mode=ADMIN_RESET_MODE,notice='Use matching passwords with at least 8 characters.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute("SELECT id FROM users WHERE role='admin'").fetchone()
        if ADMIN_RESET_MODE and existing:
            c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(p),existing['id']))
            c.execute('DELETE FROM sessions WHERE user_id=?',(existing['id'],))
            c.execute('DELETE FROM limits WHERE key LIKE ?',('login-phone:'+ADMIN_PHONE,))
            c.execute('INSERT INTO audit(admin_id,action,created) VALUES(?,?,?)',(existing['id'],'Administrator password reset from private local setup',now()))
        elif not ADMIN_RESET_MODE and not existing:
            c.execute("INSERT INTO users(name,phone,password,role,status,created) VALUES(?,?,?,'admin','active',?)",(ADMIN_NAME,ADMIN_PHONE,password_hash(p),now()))
        else: return error(req,'Setup no longer available.',409)
    SETUP_KEY=None
    return redirect('/auth/admin-login')

def new_session(c,uid=None):
    token=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(digest(token),uid,secrets.token_urlsafe(24),now()+86400)); return token

def session_cookie(response,token):
    response.set_cookie('kp_session',token,max_age=86400,httponly=True,samesite='lax',secure=SECURE,path='/'); return response

def page(req,view,**kw):
    kw.setdefault('wa_auto',notifications.configured())
    with db() as c: cart_count=c.execute('SELECT COUNT(*) FROM shop_cart WHERE session_token=?',(req.state.session['token'],)).fetchone()[0]
    kw.setdefault('cart_count',cart_count)
    kw.setdefault('shop_ref',shop_reference)
    kw.setdefault('shop_help',wa(ADMIN_PHONE,'Hello Shivansh Trades, I would like to enquire about hardware products.'))
    text=TEMPLATE.get_template('site.html').render(view=view,user=req.state.user,csrf=req.state.session['csrf'],rules=RULES,gifts=GIFTS,trades=TRADES,admin_phone=ADMIN_PHONE,admin_name=ADMIN_NAME,help_link=wa(ADMIN_PHONE,'Hello, I need help with Karigar Pragati.'),tier=tier,date=date,clock=now(),**kw)
    return HTMLResponse(text)
def redirect(path): return RedirectResponse(path,status_code=303)
def error(req,message,status=400):
    r=page(req,'message',title='Please check',message=message); r.status_code=status; return r

def user_is(req,role): return req.state.user is not None and req.state.user['role']==role

def rate(c,key,maximum=8,seconds=900):
    c.execute('DELETE FROM limits WHERE expires<=?',(now(),)); r=c.execute('SELECT count FROM limits WHERE key=?',(key,)).fetchone()
    if r and r['count']>=maximum: return False
    c.execute('INSERT INTO limits VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1',(key,now()+seconds)); return True

def credit(c,uid,delta,note,invoice=None):
    c.execute('INSERT INTO ledger(user_id,delta,note,invoice,created) VALUES(?,?,?,?,?)',(uid,delta,note,invoice,now())); c.execute('UPDATE users SET points=points+?,earned=earned+? WHERE id=?',(delta,max(delta,0) if not note.startswith('Refund:') else 0,uid))
def audit(c,req,action): c.execute('INSERT INTO audit(admin_id,action,created) VALUES(?,?,?)',(req.state.user['id'],action,now()))
def registration_details(u,ref=''):
    return f"Name: {u['name']} | Trade: {u['trade']} | Area: {u['area']} | Referral used: {ref or 'None'} | Member referral code: {u['referral']} | Status: {u['status']}"
def registration_link(u,ref=''):
    return wa(ADMIN_PHONE,f"New Karigar Pragati registration\nMember ID: KP-{u['id']:05d}\nMobile: {u['phone']}\n"+registration_details(u,ref).replace(' | ','\n'))
def notify(c,uid,event,details):
    u=c.execute("SELECT id,name,phone,consent_at FROM users WHERE id=? AND role='member'",(uid,)).fetchone()
    if not u: return
    t=now()
    # Legacy members must renew consent for automatic notifications about transactions.
    status='queued' if u['consent_at'] else 'consent_required'
    c.execute('INSERT INTO whatsapp_outbox(user_id,event,member,mobile,details,status,created,updated) VALUES(?,?,?,?,?,?,?,?)',(uid,event,f"KP-{uid:05d} · {u['name']}",u['phone'],details,status,t,t))

def message_link(r):
    return wa(ADMIN_PHONE,f"Karigar Pragati | {r['event']}\nMember: {r['member']}\nMobile: {r['mobile']}\n{r['details']}\nRecord #{r['id']}")

def deliver_one():
    if not notifications.configured(): return False
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); row=c.execute("SELECT * FROM whatsapp_outbox WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not row: return False
        c.execute("UPDATE whatsapp_outbox SET status='processing',updated=? WHERE id=?",(now(),row['id']))
    status,detail=notifications.send(row['event'],row['member'],row['mobile'],row['details'])
    with db() as c: c.execute("UPDATE whatsapp_outbox SET status=?,provider_status=?,updated=? WHERE id=? AND status='processing'",(status,detail,now(),row['id']))
    return True

async def worker(stop):
    while not stop.is_set():
        try: sent=await asyncio.to_thread(deliver_one)
        except Exception: sent=False
        try: await asyncio.wait_for(stop.wait(),timeout=1 if sent else 4)
        except asyncio.TimeoutError: pass

@asynccontextmanager
async def lifespan(app):
    init_db()
    stop=asyncio.Event(); task=asyncio.create_task(worker(stop)) if notifications.configured() else None
    try: yield
    finally:
        stop.set()
        if task: await task

async def home(req):
    with db() as c: product_count=c.execute('SELECT COUNT(*) FROM products').fetchone()[0]
    return page(req,'home',product_count=product_count)

async def registered(req):
    if not user_is(req,'member'): return redirect('/auth/login')
    u=req.state.user
    with db() as c: parent=c.execute('SELECT referral FROM users WHERE id=?',(u['referred_by'],)).fetchone()
    return page(req,'registered',member=u,share=registration_link(u,parent['referral'] if parent else ''),wa_auto=notifications.configured())

async def catalog(req):
    q=req.query_params.get('q','').strip()[:100]; brand=req.query_params.get('brand','')[:60]
    try: number=max(1,int(req.query_params.get('page','1')))
    except ValueError: number=1
    args=[]; where=['1=1']
    if brand: where.append('brand=?');args.append(brand)
    for term in q.split()[:8]:
        where.append("(code LIKE ? OR name LIKE ? OR category LIKE ? OR details LIKE ? OR brand LIKE ?)")
        args.extend(['%'+term+'%']*5)
    clause=' AND '.join(where)
    with db() as c:
        brands=[r['brand'] for r in c.execute('SELECT DISTINCT brand FROM products ORDER BY brand')]
        count=c.execute('SELECT COUNT(*) FROM products WHERE '+clause,args).fetchone()[0]
        pages=max(1,(count+49)//50);number=min(number,pages)
        rows=c.execute('SELECT * FROM products WHERE '+clause+' ORDER BY brand,code LIMIT 50 OFFSET ?',args+[(number-1)*50]).fetchall()
    def link(page_no):return '/catalog?'+urlencode({'q':q,'brand':brand,'page':page_no})
    return page(req,'catalog',products=rows,brands=brands,brand=brand,q=q,count=count,number=number,pages=pages,prev=link(max(1,number-1)),next=link(min(pages,number+1)))

async def catalog_purchase(req):
    if not user_is(req,'admin'): return redirect('/auth/admin-login')
    with db() as c: product=c.execute('SELECT * FROM products WHERE id=?',(req.path_params['product_id'],)).fetchone()
    if not product: return error(req,'Product not found.',404)
    return page(req,'catalog-purchase',product=product)

async def outbox(req):
    if not user_is(req,'admin'): return redirect('/auth/admin-login')
    try: pn=max(1,int(req.query_params.get('page','1')))
    except ValueError: pn=1
    with db() as c:
        counts={r['status']:r['n'] for r in c.execute('SELECT status,count(*) n FROM whatsapp_outbox GROUP BY status')}
        pages=max(1,(sum(counts.values())+39)//40);pn=min(pn,pages)
        rows=c.execute('SELECT * FROM whatsapp_outbox ORDER BY id DESC LIMIT 40 OFFSET ?',((pn-1)*40,)).fetchall()
    return page(req,'outbox',rows=rows,counts=counts,wa_auto=notifications.configured(),message_link=message_link,pn=pn,pages=pages)

async def renew_consent(req):
    if not user_is(req,'member') or req.state.form.get('consent')!='yes': return error(req,'Member consent required.',403)
    with db() as c:
        c.execute('UPDATE users SET consent_at=? WHERE id=?',(now(),req.state.user['id']))
        # Do not retroactively send old events; consent applies to future events.
        notify(c,req.state.user['id'],'Consent updated','Member agreed to shop WhatsApp notifications for future registration, purchases, rewards and account requests.')
    return redirect('/member')

def register_user(c,f):
    name=f.get('name','').strip(); p=f.get('phone','').strip(); pw=f.get('password',''); trade=f.get('trade',''); area=f.get('area','').strip(); ref=f.get('referral','').strip().upper()
    if not (1<=len(name)<=80 and phone_ok(p) and p!=ADMIN_PHONE and trade in TRADES and 1<=len(area)<=100 and valid_password(pw) and pw==f.get('confirm') and f.get('consent')=='yes' and len(ref)<=30):
        raise ValueError('Check all fields, consent and matching passwords (8–128 characters).')
    if c.execute('SELECT 1 FROM users WHERE phone=?',(p,)).fetchone(): raise ValueError('Mobile already registered. Please log in or use Forgot password.')
    parent=c.execute("SELECT id FROM users WHERE referral=? AND status='active' AND role='member'",(ref,)).fetchone() if ref else None
    if ref and not parent: raise ValueError('Referral code is not valid. Remove it or enter an active member code.')
    t=now(); uid=c.execute("INSERT INTO users(name,phone,password,trade,area,referral,referred_by,created,consent_at) VALUES(?,?,?,?,?,?,?,?,?)",(name,p,password_hash(pw),trade,area,'KP'+secrets.token_hex(5).upper(),parent['id'] if parent else None,t,t)).lastrowid
    u=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
    notify(c,uid,'New registration',registration_details(u,ref))
    return uid

async def auth(req):
    kind=req.path_params['kind']; f=req.state.form
    if kind not in ('login','admin-login','register','forgot','reset'): return error(req,'Page not found.',404)
    if req.method=='GET': return page(req,kind)
    p=f.get('phone','').strip(); pw=f.get('password',''); ip=req.client.host if req.client else 'unknown'
    if kind in ('login','admin-login'):
        role='admin' if kind=='admin-login' else 'member'
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not rate(c,'login-ip:'+ip,30) or not rate(c,'login-phone:'+p): return error(req,'Too many attempts. Try again in 15 minutes.',429)
            u=c.execute('SELECT * FROM users WHERE phone=? AND role=?',(p,role)).fetchone()
            if not u or not check_password(pw,u['password']) or u['status']=='blocked': return error(req,'Invalid credentials or account unavailable.',401)
            token=new_session(c,u['id']); move_cart(c,req.state.session['token'],token)
        return session_cookie(redirect('/admin' if role=='admin' else '/member'),token)
    if kind=='register':
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not rate(c,'register:'+ip,15,3600): return error(req,'Too many registrations. Try again later.',429)
            try: uid=register_user(c,f)
            except ValueError as e: return error(req,str(e))
            token=new_session(c,uid); move_cart(c,req.state.session['token'],token)
        return session_cookie(redirect('/member/registered'),token)
    if kind=='forgot':
        if not phone_ok(p): return error(req,'Enter a valid 10-digit mobile number.')
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not rate(c,'forgot:'+ip,15) or not rate(c,'forgot-phone:'+p,4): return error(req,'Too many requests. Try again later.',429)
            u=c.execute("SELECT id FROM users WHERE phone=? AND role='member' AND status!='blocked'",(p,)).fetchone()
            if u and not c.execute("SELECT 1 FROM resets WHERE user_id=? AND (status='requested' OR (status='issued' AND expires>?))",(u['id'],now())).fetchone():
                c.execute('INSERT INTO resets(user_id,created) VALUES(?,?)',(u['id'],now())); notify(c,u['id'],'Password reset requested','Verify member identity in person or via verified mobile. No password or reset code included.')
        return page(req,'forgot-sent',share=wa(ADMIN_PHONE,'Hello, I requested a Karigar Pragati password reset for '+p+'. Please verify my identity.'))
    code=f.get('code','').strip()
    if not phone_ok(p) or not re.fullmatch('[A-Za-z0-9_-]{20,80}',code) or not valid_password(pw) or pw!=f.get('confirm'): return error(req,'Check mobile, reset code and matching new passwords.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not rate(c,'reset:'+ip,15) or not rate(c,'reset-phone:'+p,8): return error(req,'Too many attempts.',429)
        r=c.execute("SELECT r.id,r.user_id FROM resets r JOIN users u ON r.user_id=u.id WHERE u.phone=? AND u.status!='blocked' AND r.token=? AND r.status='issued' AND r.expires>?",(p,digest(code),now())).fetchone()
        if not r: return error(req,'Invalid or expired code. Request a new reset.')
        c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(pw),r['user_id'])); c.execute("UPDATE resets SET status='used',token=NULL WHERE user_id=? AND status IN ('issued','requested')",(r['user_id'],)); c.execute('DELETE FROM sessions WHERE user_id=?',(r['user_id'],)); notify(c,r['user_id'],'Password reset completed','Member password changed. Prior sessions revoked.')
    return page(req,'message',title='Password reset complete',message='Your new password is ready. Sign in again.')

async def member(req):
    if not user_is(req,'member'): return redirect('/auth/login')
    u=req.state.user
    with db() as c:
        ledger=c.execute('SELECT * FROM ledger WHERE user_id=? ORDER BY id DESC',(u['id'],)).fetchall(); claims=c.execute('SELECT * FROM claims WHERE user_id=? ORDER BY id DESC',(u['id'],)).fetchall(); parent=c.execute('SELECT referral FROM users WHERE id=?',(u['referred_by'],)).fetchone()
    return page(req,'member',ledger=ledger,claims=claims,share=registration_link(u,parent['referral'] if parent else ''),next_level=next((g for g in GIFTS if g[2]>u['earned']),None))

async def claim(req):
    if not user_is(req,'member'): return error(req,'Member login required.',403)
    g=next((g for g in GIFTS if g[0]==req.state.form.get('gift')),None)
    if not g: return error(req,'Invalid gift.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); u=c.execute('SELECT * FROM users WHERE id=?',(req.state.user['id'],)).fetchone()
        if u['status']!='active' or u['points']<g[2]: return error(req,'Account approval or more points required.')
        if c.execute("SELECT 1 FROM claims WHERE user_id=? AND gift=? AND status IN ('pending','approved')",(u['id'],g[0])).fetchone(): return error(req,'This gift already has a claim in progress.')
        credit(c,u['id'],-g[2],'Gift reserved: '+g[1]); cid=c.execute('INSERT INTO claims(user_id,gift,cost,created) VALUES(?,?,?,?)',(u['id'],g[0],g[2],now())).lastrowid; notify(c,u['id'],'Gift requested',f'Claim #{cid} | {g[1]}: {g[3]} | {g[2]} points reserved | Pending approval')
    return redirect('/member')

async def admin(req):
    if not user_is(req,'admin'): return redirect('/auth/admin-login')
    q=req.query_params.get('q','')[:80]
    with db() as c:
        members=c.execute("SELECT * FROM users WHERE role='member' AND (name LIKE ? OR phone LIKE ?) ORDER BY id DESC",('%'+q+'%','%'+q+'%')).fetchall()
        counts=c.execute("SELECT COUNT(*) total,COALESCE(SUM(points),0) balance,COALESCE(SUM(status='pending'),0) pending FROM users WHERE role='member'").fetchone()
        claims=c.execute('SELECT cl.*,u.name,u.phone FROM claims cl JOIN users u ON u.id=cl.user_id ORDER BY cl.id DESC').fetchall()
        resets=c.execute("SELECT r.*,u.name,u.phone FROM resets r JOIN users u ON u.id=r.user_id WHERE r.status IN ('requested','issued') AND u.status!='blocked' ORDER BY r.id DESC").fetchall()
        history=c.execute('SELECT l.*,u.name FROM ledger l JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 100').fetchall(); logs=c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 30').fetchall()
    return page(req,'admin',members=members,counts=counts,claims=claims,resets=resets,history=history,logs=logs,q=q,gift_names={g[0]:g[1] for g in GIFTS})

async def admin_action(req):
    if not user_is(req,'admin'): return error(req,'Admin login required.',403)
    f=req.state.form; action=req.path_params['action']; result=None
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if action=='register-member':
                uid=register_user(c,f); audit(c,req,f'Registered member {uid} at shop')
            elif action=='outbox':
                oid=int(f.get('id','')); mode=f.get('mode'); n=c.execute('SELECT * FROM whatsapp_outbox WHERE id=?',(oid,)).fetchone()
                if not n: return error(req,'Notification not found.')
                if n['status'] in ('processing','consent_required','accepted','manual_recorded'): return error(req,'This notification cannot be changed.')
                if mode=='manual' and f.get('verified')=='yes' and not (n['status']=='queued' and notifications.configured()):
                    c.execute("UPDATE whatsapp_outbox SET status='manual_recorded',provider_status='Staff confirmed manual send; delivery unverified',updated=? WHERE id=?",(now(),oid))
                elif mode=='retry' and f.get('verified')=='yes' and n['status'] in ('failed','unknown') and notifications.configured():
                    c.execute("UPDATE whatsapp_outbox SET status='queued',provider_status='',updated=? WHERE id=?",(now(),oid))
                else: return error(req,'Confirm action and verify previous delivery before retry.')
                audit(c,req,f'Notification {oid}: {mode}'); result=redirect('/admin/whatsapp')
            elif action=='member-status':
                uid=int(f.get('id','')); target=f.get('status'); u=c.execute("SELECT * FROM users WHERE id=? AND role='member'",(uid,)).fetchone()
                if not u or target not in ('active','blocked'): return error(req,'Invalid member/status.')
                if target=='active' and u['status']=='pending' and u['referred_by']:
                    parent=c.execute('SELECT * FROM users WHERE id=?',(u['referred_by'],)).fetchone()
                    if parent and parent['status']=='active':
                        credit(c,uid,25,'Verified referral welcome bonus'); credit(c,parent['id'],50,'Verified referral bonus: KP-%05d'%uid); notify(c,uid,'Referral bonus','25 verified welcome points credited.'); notify(c,parent['id'],'Referral bonus',f'50 points credited for verified member KP-{uid:05d}.')
                c.execute('UPDATE users SET status=? WHERE id=?',(target,uid))
                if target=='blocked': c.execute('DELETE FROM sessions WHERE user_id=?',(uid,)); c.execute("UPDATE resets SET status='cancelled',token=NULL WHERE user_id=? AND status IN ('requested','issued')",(uid,))
                audit(c,req,f'Member {uid}: {target}'); notify(c,uid,'Membership status',f'Membership changed to {target}.')
            elif action in ('purchase','catalog-purchase'):
                phone=f.get('phone','').strip(); invoice=f.get('invoice','').strip().upper(); product=None
                if not 1<=len(invoice)<=60: return error(req,'Unique invoice/line reference required.')
                value=Decimal(f.get('amount',''))
                if not value.is_finite() or not 0<value<=100000000 or value.as_tuple().exponent<-2: return error(req,'Invalid purchase amount or quantity.')
                if action=='catalog-purchase':
                    product=c.execute('SELECT * FROM products WHERE id=?',(int(f.get('product_id','')),)).fetchone(); qty=int(f.get('qty',''))
                    if not product or not 1<=qty<=100000: return error(req,'Select a real catalogue code and positive quantity.')
                    points=int(value//100); quantity=str(qty); unit='pieces'; net=int(value*100); category='catalogue'
                    note=f"{product['brand']} · {product['code']} · {product['name']} · {qty} pcs · net ₹{value:.2f}"
                else:
                    category=f.get('category'); rule=RULES.get(category)
                    if not rule or (category=='cement' and value!=value.to_integral_value()): return error(req,'Invalid category or cement quantity.')
                    points=int(value//rule[2])*rule[3]; quantity=str(value); unit='bags' if category=='cement' else 'tonnes' if category=='tmt' else 'INR'; net=None if unit!='INR' else int(value*100)
                    note=f'{rule[0]} · {value} {unit}'
                u=c.execute("SELECT id FROM users WHERE phone=? AND role='member' AND status='active'",(phone,)).fetchone()
                if not u or points<=0: return error(req,'Active member and a qualifying purchase required.')
                if c.execute('SELECT 1 FROM ledger WHERE invoice=?',(invoice,)).fetchone(): return error(req,'Invoice/line reference already credited.')
                credit(c,u['id'],points,note,invoice)
                c.execute('INSERT INTO purchases(user_id,product_id,category,quantity,unit,net_paise,invoice,points,created) VALUES(?,?,?,?,?,?,?,?,?)',(u['id'],product['id'] if product else None,category,quantity,unit,net,invoice,points,now()))
                balance=c.execute('SELECT points FROM users WHERE id=?',(u['id'],)).fetchone()[0]
                audit(c,req,f'Invoice {invoice}: +{points} points to member {u["id"]}')
                notify(c,u['id'],'Purchase credited',f'Invoice {invoice} | {note} | Points +{points} | Available balance {balance}')
            elif action=='claim':
                cid=int(f.get('id','')); target=f.get('status'); cl=c.execute('SELECT * FROM claims WHERE id=?',(cid,)).fetchone()
                if not cl or (cl['status'],target) not in [('pending','approved'),('pending','rejected'),('approved','fulfilled'),('approved','rejected')]: return error(req,'Invalid claim transition.')
                c.execute('UPDATE claims SET status=? WHERE id=?',(target,cid))
                if target=='rejected': credit(c,cl['user_id'],cl['cost'],'Refund: rejected gift #'+str(cid))
                audit(c,req,f'Gift claim {cid}: {target}'); notify(c,cl['user_id'],'Gift status updated',f'Claim #{cid} | {cl["gift"].capitalize()} | {cl["cost"]} points | Status: {target}')
            elif action=='reset':
                rid=int(f.get('id','')); r=c.execute("SELECT r.*,u.phone,u.name FROM resets r JOIN users u ON u.id=r.user_id WHERE r.id=? AND r.status IN ('requested','issued') AND u.status!='blocked'",(rid,)).fetchone()
                if not r or f.get('verified')!='yes': return error(req,'Verify the member identity before issuing a code.')
                code=secrets.token_urlsafe(24); c.execute("UPDATE resets SET status='cancelled',token=NULL WHERE user_id=? AND id!=? AND status IN ('requested','issued')",(r['user_id'],rid)); c.execute("UPDATE resets SET status='issued',token=?,expires=? WHERE id=?",(digest(code),now()+900,rid)); audit(c,req,f'Issued password reset for member {r["user_id"]}')
                result=page(req,'issued',code=code,member=r,share=wa(r['phone'],f'Karigar Pragati password reset code: {code}\nValid for 15 minutes, one use only. Open the website > Forgot password > Enter reset code. Do not share this code.'))
            elif action=='password':
                u=c.execute('SELECT * FROM users WHERE id=?',(req.state.user['id'],)).fetchone(); new=f.get('new','')
                if not rate(c,'admin-change:'+str(u['id']),5) or not check_password(f.get('old',''),u['password']) or not valid_password(new) or new!=f.get('confirm'): return error(req,'Current password incorrect, new passwords invalid or too many attempts.')
                c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(new),u['id'])); c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],)); audit(c,req,'Admin changed password'); result=redirect('/auth/admin-login')
            else: return error(req,'Unknown action.',404)
    except (ValueError,InvalidOperation,OverflowError,sqlite3.IntegrityError) as e: return error(req,str(e) if isinstance(e,ValueError) else 'Invalid input or duplicate record.')
    return result or redirect('/admin')

async def logout(req):
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(req.state.session['token'],))
    r=redirect('/'); r.delete_cookie('kp_session',path='/'); return r

async def export(req):
    if not user_is(req,'admin'): return error(req,'Admin login required.',403)
    with db() as c: rows=c.execute("SELECT id,name,phone,trade,area,status,points,earned,referral FROM users WHERE role='member' ORDER BY id").fetchall()
    out=io.StringIO(); writer=csv.writer(out); writer.writerow(['ID','Name','Mobile','Trade','Area','Status','Available points','Lifetime points','Referral'])
    for r in rows: writer.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in r])
    return Response('\ufeff'+out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=members.csv'})

SHOP_STATES={'requested':'Request received','quoted':'Quote ready','confirmed':'Confirmed by shop','fulfilled':'Completed','canceled':'Canceled'}
SHOP_TRANSITIONS={'requested':('quoted','canceled'),'quoted':('quoted','confirmed','canceled'),'confirmed':('fulfilled','canceled'),'fulfilled':(),'canceled':()}

def shop_reference(oid): return f'ST-{oid:06d}'

def shop_item(c,kind,item_id):
    if kind=='general':
        row=c.execute("SELECT id,name,'' AS brand,'' AS code,unit,category FROM shop_general WHERE id=?",(item_id,)).fetchone()
    elif kind=='catalog':
        row=c.execute("SELECT id,name,brand,code,'piece' AS unit,category FROM products WHERE id=?",(item_id,)).fetchone()
    else: return None
    return dict(row) if row else None

def cart_rows(c,token):
    result=[]
    for row in c.execute('SELECT kind,item_id,qty FROM shop_cart WHERE session_token=? ORDER BY kind,item_id',(token,)):
        item=shop_item(c,row['kind'],row['item_id'])
        if item: result.append(dict(item,kind=row['kind'],qty=row['qty']))
    return result

def move_cart(c,old,new):
    c.execute('UPDATE shop_cart SET session_token=? WHERE session_token=?',(digest(new),old))
    c.execute('DELETE FROM sessions WHERE token=?',(old,))

async def store_home(req):
    with db() as c:
        count=c.execute('SELECT COUNT(*) FROM products').fetchone()[0]
        general_count=c.execute('SELECT COUNT(*) FROM shop_general').fetchone()[0]
    return page(req,'store',categories=store_data.CATEGORIES,product_count=count,general_count=general_count)

async def shop(req):
    category=req.query_params.get('category','')
    q=req.query_params.get('q','').strip()[:100]
    cats={r[0]:r for r in store_data.CATEGORIES}
    if category and category not in cats: return error(req,'Category not found.',404)
    with db() as c:
        rows=c.execute('SELECT * FROM shop_general WHERE (?="" OR category=?) AND (?="" OR name LIKE ?) ORDER BY category,id',(category,category,q,'%'+q+'%')).fetchall()
    return page(req,'shop',categories=store_data.CATEGORIES,category=category,selected=cats.get(category),items=rows,q=q,category_names={k:v[1] for k,v in cats.items()})

async def basket(req):
    with db() as c: rows=cart_rows(c,req.state.session['token'])
    return page(req,'basket',items=rows)

async def basket_change(req):
    f=req.state.form; kind=f.get('kind',''); op=req.path_params['op']; token=req.state.session['token']
    try: item_id=int(f.get('item_id','')); qty=int(f.get('qty','1'))
    except ValueError: return error(req,'Enter a valid whole quantity.')
    if kind not in ('general','catalog') or op not in ('add','update','remove') or not 1<=qty<=10000: return error(req,'Invalid item or quantity (1–10,000).')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not shop_item(c,kind,item_id): return error(req,'Product not found.',404)
        row=c.execute('SELECT qty FROM shop_cart WHERE session_token=? AND kind=? AND item_id=?',(token,kind,item_id)).fetchone()
        if op=='remove': c.execute('DELETE FROM shop_cart WHERE session_token=? AND kind=? AND item_id=?',(token,kind,item_id))
        else:
            total=qty+(row['qty'] if op=='add' and row else 0)
            if total>10000: return error(req,'Maximum quantity per item is 10,000.')
            if not row and c.execute('SELECT COUNT(*) FROM shop_cart WHERE session_token=?',(token,)).fetchone()[0]>=20: return error(req,'Maximum 20 different items per request.')
            c.execute('INSERT INTO shop_cart VALUES(?,?,?,?) ON CONFLICT(session_token,kind,item_id) DO UPDATE SET qty=excluded.qty',(token,kind,item_id,total))
    return redirect('/basket')

def order_message(c,order):
    lines=c.execute('SELECT * FROM shop_order_lines WHERE order_id=? ORDER BY id',(order['id'],)).fetchall()
    parts=[f"{i['qty']} {i['unit']} · {i['brand']} {i['name']} {i['code']}".strip() for i in lines]
    return f"Shivansh Trades {shop_reference(order['id'])}\nName: {order['name']}\nMobile: {order['phone']}\nSite/area: {order['address']}\n"+'\n'.join(parts)+f"\nNotes: {order['note'] or 'None'}"

async def checkout(req):
    token=req.state.session['token']; u=req.state.user
    member_user=u if u and u['role']=='member' else None
    if req.method=='GET':
        with db() as c: items=cart_rows(c,token)
        if not items:return redirect('/basket')
        return page(req,'checkout',items=items,member_user=member_user)
    f=req.state.form
    name=member_user['name'] if member_user else f.get('name','').strip()
    phone=member_user['phone'] if member_user else f.get('phone','').strip()
    address=f.get('address','').strip(); note=f.get('note','').strip()
    if not (1<=len(name)<=80 and phone_ok(phone) and 3<=len(address)<=250 and len(note)<=500 and f.get('consent')=='yes'):
        return error(req,'Enter name, valid mobile, site address, and WhatsApp consent. Keep notes within 500 characters.')
    tracking=secrets.token_urlsafe(24); t=now()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        items=cart_rows(c,token)
        if not items: return redirect('/basket')
        if not rate(c,'shop-order:'+ (req.client.host if req.client else 'unknown'),25,3600) or not rate(c,'shop-order-phone:'+phone,8,3600):
            return error(req,'Too many requests. Try again later.',429)
        oid=c.execute("INSERT INTO shop_orders(tracking_hash,user_id,name,phone,address,note,consent_at,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",(digest(tracking),member_user['id'] if member_user else None,name,phone,address,note,t,t,t)).lastrowid
        c.executemany('INSERT INTO shop_order_lines(order_id,kind,item_id,name,brand,code,unit,qty) VALUES(?,?,?,?,?,?,?,?)',[(oid,i['kind'],i['id'],i['name'],i['brand'],i['code'],i['unit'],i['qty']) for i in items])
        order=c.execute('SELECT * FROM shop_orders WHERE id=?',(oid,)).fetchone()
        msg=order_message(c,order)
        c.execute('INSERT INTO whatsapp_outbox(user_id,event,member,mobile,details,status,created,updated) VALUES(?,?,?,?,?,"queued",?,?)',(order['user_id'],'New shop quote request',shop_reference(oid)+' · '+name,phone,msg,t,t))
        c.execute('DELETE FROM shop_cart WHERE session_token=?',(token,))
    return page(req,'order-received',order=order,tracking=tracking,share=wa(ADMIN_PHONE,msg))

async def track_order(req):
    if req.method=='GET':return page(req,'order-track')
    f=req.state.form; phone=f.get('phone','').strip(); code=f.get('code','').strip()
    if not phone_ok(phone) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',code):return error(req,'Enter the mobile number and private tracking code from your receipt.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not rate(c,'order-track:'+ (req.client.host if req.client else 'unknown'),25,900): return error(req,'Too many attempts. Try again later.',429)
        order=c.execute('SELECT * FROM shop_orders WHERE tracking_hash=? AND phone=?',(digest(code),phone)).fetchone()
        if not order:return error(req,'No request matches these details.',404)
        lines=c.execute('SELECT * FROM shop_order_lines WHERE order_id=? ORDER BY id',(order['id'],)).fetchall()
    return page(req,'order-detail',order=order,lines=lines,states=SHOP_STATES,is_admin=False)

async def my_orders(req):
    if not user_is(req,'member'): return redirect('/auth/login')
    with db() as c: orders=c.execute('SELECT * FROM shop_orders WHERE user_id=? ORDER BY id DESC LIMIT 200',(req.state.user['id'],)).fetchall()
    return page(req,'orders',orders=orders,states=SHOP_STATES,is_admin=False,q='',status_filter='',page_no=1,has_next=False)

async def admin_orders(req):
    if not user_is(req,'admin'): return redirect('/auth/admin-login')
    q=req.query_params.get('q','').strip()[:80]; status_filter=req.query_params.get('status','')
    if status_filter not in SHOP_STATES:status_filter=''
    try: page_no=max(1,min(100000,int(req.query_params.get('page','1'))))
    except ValueError:page_no=1
    term='%'+q+'%'
    with db() as c: rows=c.execute('SELECT * FROM shop_orders WHERE (?="" OR status=?) AND (?="" OR name LIKE ? OR phone LIKE ? OR printf("ST-%06d",id) LIKE ?) ORDER BY id DESC LIMIT 51 OFFSET ?',(status_filter,status_filter,q,term,term,term,(page_no-1)*50)).fetchall()
    return page(req,'orders',orders=rows[:50],states=SHOP_STATES,is_admin=True,q=q,status_filter=status_filter,page_no=page_no,has_next=len(rows)>50,prev='/admin/orders?'+urlencode({'q':q,'status':status_filter,'page':max(1,page_no-1)}),next='/admin/orders?'+urlencode({'q':q,'status':status_filter,'page':page_no+1}))

async def order_detail(req):
    oid=req.path_params['oid']; is_admin=req.url.path.startswith('/admin/')
    u=req.state.user
    if not u or (is_admin and u['role']!='admin') or (not is_admin and u['role']!='member'):
        return error(req,'Sign in to view your order.',403)
    with db() as c:
        order=c.execute('SELECT * FROM shop_orders WHERE id=?',(oid,)).fetchone()
        if not order or (not is_admin and order['user_id']!=u['id']):return error(req,'Order not found.',404)
        if req.method=='POST':
            if not is_admin:return error(req,'Admin access required.',403)
            c.execute('BEGIN IMMEDIATE')
            order=c.execute('SELECT * FROM shop_orders WHERE id=?',(oid,)).fetchone()
            f=req.state.form; new=f.get('status',''); note=f.get('admin_note','').strip()
            if new not in SHOP_TRANSITIONS[order['status']] or len(note)>1000:return error(req,'Invalid status transition or note.')
            total=order['quote_paise']
            if new=='quoted':
                try:
                    amount=Decimal(f.get('amount',''))
                    if not amount.is_finite() or not Decimal('0.01')<=amount<=Decimal('100000000') or amount!=amount.quantize(Decimal('.01')):raise ValueError()
                    total=int(amount*100)
                except (ValueError,InvalidOperation):return error(req,'Enter a valid quote total with up to two decimal places.')
            c.execute('UPDATE shop_orders SET status=?,quote_paise=?,admin_note=?,updated=? WHERE id=?',(new,total,note,now(),oid))
            audit(c,req,shop_reference(oid)+' updated: '+new)
            return redirect('/admin/orders/'+str(oid))
        lines=c.execute('SELECT * FROM shop_order_lines WHERE order_id=? ORDER BY id',(oid,)).fetchall()
        contact=wa(order['phone'],f"Hello {order['name']}, update from Shivansh Trades for {shop_reference(oid)}: {SHOP_STATES[order['status']]}."+(f" Quote total: ₹{order['quote_paise']/100:,.2f}." if order['quote_paise'] is not None else '')+(f" {order['admin_note']}" if order['admin_note'] else ''))
    return page(req,'order-detail',order=order,lines=lines,states=SHOP_STATES,is_admin=is_admin,transition_choices=SHOP_TRANSITIONS[order['status']],customer_contact=contact)

app=Starlette(lifespan=lifespan,routes=[Route('/',store_home),Route('/karigar',home),Route('/shop',shop),Route('/basket',basket),Route('/basket/{op}',basket_change,methods=['POST']),Route('/checkout',checkout,methods=['GET','POST']),Route('/orders/track',track_order,methods=['GET','POST']),Route('/member/orders',my_orders),Route('/member/orders/{oid:int}',order_detail),Route('/admin/orders',admin_orders),Route('/admin/orders/{oid:int}',order_detail,methods=['GET','POST']),Route('/setup',setup_page,methods=['GET','POST']),Route('/auth/{kind}',auth,methods=['GET','POST']),Route('/catalog',catalog),Route('/member',member),Route('/member/registered',registered),Route('/member/consent',renew_consent,methods=['POST']),Route('/member/claim',claim,methods=['POST']),Route('/admin',admin),Route('/admin/export',export),Route('/admin/whatsapp',outbox),Route('/admin/catalog/{product_id:int}',catalog_purchase),Route('/admin/{action}',admin_action,methods=['POST']),Route('/logout',logout,methods=['POST']),Mount('/static',app=StaticFiles(directory=ROOT/'static'))])

async def security(req:Request,call_next):
    if req.url.path.startswith('/static/'): return await call_next(req)
    raw=req.cookies.get('kp_session',''); fresh=None
    with db() as c:
        s=c.execute('SELECT * FROM sessions WHERE token=? AND expires>?',(digest(raw),now())).fetchone() if raw and len(raw)<100 else None
        if not s:
            c.execute('DELETE FROM sessions WHERE expires<=?',(now(),)); fresh=new_session(c); s=c.execute('SELECT * FROM sessions WHERE token=?',(digest(fresh),)).fetchone()
        u=c.execute('SELECT * FROM users WHERE id=?',(s['user_id'],)).fetchone() if s['user_id'] else None
        req.state.user=u if u and u['status']!='blocked' else None; req.state.session=s; req.state.form={}
    response=None
    if req.method=='POST':
        try:
            # Bound normal form bodies even when a client omits Content-Length.
            if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'): raise ValueError('Unsupported content type.')
            size=int(req.headers.get('content-length','0'))
            if size>32768: raise ValueError('Request too large.')
            chunks=[]; total=0
            async for chunk in req.stream():
                total+=len(chunk)
                if total>32768: raise ValueError('Request too large.')
                chunks.append(chunk)
            from urllib.parse import parse_qsl
            req.state.form=dict(parse_qsl(b''.join(chunks).decode('utf-8'),keep_blank_values=True,max_num_fields=30))
        except Exception: response=error(req,'Invalid or oversized form. Reload the page.',400)
        if response is None and not hmac.compare_digest(req.state.form.get('csrf','').encode(),s['csrf'].encode()):
            response=page(req,'message',title='Session refreshed',message='This form is no longer current. Open the login or registration page again; no changes were submitted.'); response.status_code=403
    if response is None: response=await call_next(req)
    if fresh and 'set-cookie' not in response.headers: session_cookie(response,fresh)
    response.headers['Cache-Control']='no-store'; response.headers['X-Content-Type-Options']='nosniff'; response.headers['X-Frame-Options']='DENY'; response.headers['Referrer-Policy']='no-referrer'; response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    return response

app.add_middleware(BaseHTTPMiddleware, dispatch=security)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1] in ('setup','reset-admin'):
        setup_admin(sys.argv[1]=='reset-admin')
    else:
        import uvicorn
        init_db(); host=os.environ.get('KARIGAR_HOST','127.0.0.1'); port=int(os.environ.get('KARIGAR_PORT','8000'))
        base=f"http://127.0.0.1:{port}"
        ADMIN_RESET_MODE=len(sys.argv)>1 and sys.argv[1]=='reset-admin-web'
        if ADMIN_RESET_MODE and not admin_exists(): raise SystemExit('No administrator yet. Run START_KARIGAR first.')
        if not admin_exists() or ADMIN_RESET_MODE:
            if host not in ('127.0.0.1','localhost','::1'):
                raise SystemExit('Set up the administrator on 127.0.0.1 first (or run python app.py setup).')
            SETUP_KEY=secrets.token_urlsafe(32)
            url=base+'/setup?key='+SETUP_KEY
            print('PRIVATE LOCAL ADMIN '+('RESET' if ADMIN_RESET_MODE else 'SETUP')+' — open this link to set your password:',url,flush=True)
        else:
            url=base
            print('Shivansh Trades is ready:',base,flush=True)
        if os.environ.get('KARIGAR_OPEN_BROWSER')=='1':
            threading.Timer(1.5,lambda:webbrowser.open(url)).start()
        uvicorn.run(app,host=host,port=port,proxy_headers=False)
