import os, sqlite3, json, secrets, hashlib, hmac, csv, io
from pathlib import Path
from decimal import Decimal, InvalidOperation
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
BASE=Path(__file__).parent; DB=os.getenv('SMC_DB',str(BASE/'smc.sqlite3')); ADMIN=os.getenv('SMC_ADMIN_KEY',''); SECRET=os.getenv('SMC_SESSION_SECRET',''); app=FastAPI(docs_url=None,redoc_url=None)
def conn():
 c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def digest(v): return hashlib.sha256(v.encode()).hexdigest()
def init():
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS locations(id INTEGER PRIMARY KEY,name TEXT NOT NULL,pin TEXT NOT NULL); CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT,price INTEGER,pair INTEGER,cost INTEGER); CREATE TABLE IF NOT EXISTS prices(loc INTEGER REFERENCES locations(id),product INTEGER REFERENCES products(id),price INTEGER,pair INTEGER,PRIMARY KEY(loc,product)); CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY,loc INTEGER REFERENCES locations(id),product INTEGER REFERENCES products(id),kind TEXT,qty INTEGER,amount INTEGER DEFAULT 0,payment TEXT,note TEXT,cost INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS receipts(loc INTEGER REFERENCES locations(id),method TEXT,amount INTEGER,PRIMARY KEY(loc,method));''')
  for i,(name,price) in enumerate(json.loads((BASE/'products.json').read_text())): c.execute('INSERT OR IGNORE INTO products VALUES(?,?,?,?,NULL)',(i,name,price*100,5000 if name=='Piece Cake' else None))
  for i,n in enumerate(['Location A','Location B','Location C'],1): c.execute('INSERT OR IGNORE INTO locations VALUES(?,?,?)',(i,n,digest(secrets.token_urlsafe(24))))
init()
def fail(s): raise HTTPException(400,s)
def money(v):
 try:
  d=Decimal(str(v)); assert d.is_finite() and 0<=d<=10000000 and d*100==int(d*100); return int(d*100)
 except: fail('Invalid amount (maximum two decimal places)')
def integer(v):
 if type(v)!=int or not 0<v<=100000: fail('Invalid quantity')
 return v
def token(role): return role+'.'+hmac.new(SECRET.encode(),role.encode(),hashlib.sha256).hexdigest()
def auth(r):
 if not ADMIN or len(SECRET)<32: raise HTTPException(503,'Server needs administrator key and session secret')
 t=r.headers.get('Authorization','').removeprefix('Bearer '); role=t.split('.')[0]
 if not hmac.compare_digest(t,token(role)) or not(role=='admin' or role.startswith('stall-') and role[6:].isdigit()): raise HTTPException(401,'Sign in first')
 return role
def allow(role,l):
 if role!='admin' and role!=f'stall-{l}': raise HTTPException(403,'Wrong location')
def stock(c,l,p): return c.execute('SELECT COALESCE(SUM(qty),0) FROM ledger WHERE loc=? AND product=?',(l,p)).fetchone()[0]
@app.get('/')
def home(): return HTMLResponse((BASE/'index.html').read_text())
@app.get('/api/locations')
def locations():
 with conn() as c: return [dict(r) for r in c.execute('SELECT id,name FROM locations')]
@app.post('/api/login')
async def login(r:Request):
 if not ADMIN or len(SECRET)<32: raise HTTPException(503,'Configure server credentials first')
 d=await r.json(); key=str(d.get('key','')); l=d.get('loc')
 if l=='admin' and hmac.compare_digest(key,ADMIN): return {'token':token('admin')}
 with conn() as c: row=c.execute('SELECT pin FROM locations WHERE id=?',(l,)).fetchone()
 if row and hmac.compare_digest(row['pin'],digest(key)): return {'token':token(f'stall-{l}')}
 raise HTTPException(401,'Incorrect access key')
@app.get('/api/state')
def state(r:Request):
 role=auth(r)
 with conn() as c:
  locs=[dict(x) for x in c.execute('SELECT id,name FROM locations') if role=='admin' or role==f"stall-{x['id']}"]
  ids=[x['id'] for x in locs]; marks=','.join('?'*len(ids)); result={'role':role,'locations':locs,'products':[dict(x) for x in c.execute('SELECT * FROM products')], 'prices':[dict(x) for x in c.execute(f'SELECT * FROM prices WHERE loc IN ({marks})',ids)],'ledger':[dict(x) for x in c.execute(f'SELECT * FROM ledger WHERE loc IN ({marks}) ORDER BY id DESC',ids)],'receipts':[dict(x) for x in c.execute(f'SELECT * FROM receipts WHERE loc IN ({marks})',ids)]}; return result
@app.post('/api/action')
async def action(r:Request):
 role=auth(r); d=await r.json(); a=d.get('action'); l=d.get('loc'); p=d.get('product'); note=str(d.get('note',''))[:500]
 with conn() as c:
  c.execute('BEGIN IMMEDIATE')
  if a=='location':
   if role!='admin': raise HTTPException(403,'Admin only')
   name=str(d.get('name','')).strip(); key=str(d.get('key',''))
   if not name or len(key)<8: fail('Name and access key of at least 8 characters required')
   if l: c.execute('UPDATE locations SET name=?,pin=? WHERE id=?',(name,digest(key),l))
   else: c.execute('INSERT INTO locations(name,pin) VALUES(?,?)',(name,digest(key)))
   return {'ok':True}
  allow(role,l)
  if not c.execute('SELECT 1 FROM locations WHERE id=?',(l,)).fetchone(): fail('Invalid stall')
  if a=='receipts':
   for m in ['Cash','UPI']: c.execute('INSERT OR REPLACE INTO receipts VALUES(?,?,?)',(l,m,money(d[m])))
   return {'ok':True}
  prod=c.execute('SELECT * FROM products WHERE id=?',(p,)).fetchone()
  if not prod: fail('Invalid product')
  if a=='price':
   if role!='admin': raise HTTPException(403,'Admin only')
   c.execute('INSERT OR REPLACE INTO prices VALUES(?,?,?,?)',(l,p,money(d['price']),money(d['pair']) if d.get('pair') not in ('',None) else None)); c.execute('UPDATE products SET cost=? WHERE id=?',(money(d['cost']) if d.get('cost') not in ('',None) else None,p)); return {'ok':True}
  q=integer(d.get('qty')); kind=a; amount=0; pay=None; delta=-q
  if a=='sale':
   pay=d.get('payment');
   if pay not in ['Cash','UPI','Pending','Complimentary']: fail('Invalid payment')
   amount=money(d.get('amount'))
   if pay=='Complimentary':
    if not note.strip(): fail('Enter reason for complimentary cake')
    kind='free'; amount=0
   elif amount==0: fail('Use complimentary for free cakes')
  elif a in ['receive','return','damage','transfer']:
   if role!='admin': raise HTTPException(403,'Stock allocation requires admin')
   if a=='receive': delta=q
   if a=='transfer':
    dest=d.get('dest');
    if dest==l or not c.execute('SELECT 1 FROM locations WHERE id=?',(dest,)).fetchone(): fail('Invalid destination')
  else: fail('Unknown action')
  if stock(c,l,p)+delta<0: fail('Insufficient stock; refresh and retry')
  c.execute('INSERT INTO ledger(loc,product,kind,qty,amount,payment,note,cost) VALUES(?,?,?,?,?,?,?,?)',(l,p,kind,delta,amount,pay,note,prod['cost']))
  if a=='transfer': c.execute('INSERT INTO ledger(loc,product,kind,qty,note) VALUES(?,?,?,?,?)',(dest,p,'transfer-in',q,f'From stall {l}: {note}'))
  return {'ok':True}
