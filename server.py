#!/usr/bin/env python3
"""Loader Store - web server (Python stdlib only) + SQLite. Run: python server.py"""
import json,sqlite3,hashlib,secrets,os,re,sys,math,datetime,mimetypes,shutil,socket,time,threading,string,pathlib
import licensing as lic
from urllib.parse import urlparse,parse_qs
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
FROZEN=getattr(sys,'frozen',False);B=os.path.dirname(os.path.abspath(__file__));STAT=os.path.join(getattr(sys,'_MEIPASS',B),'static')
DBP=os.environ.get('LS_DB') or (os.path.join(os.environ.get('APPDATA',B),'LoaderStore','loader.db') if FROZEN else os.path.join(B,'data','loader.db'))
ENT={'products':['code','n','c','q','min','cost','price','barcode'],'suppliers':['name','phone','addr','note'],'customers':['name','phone','bal'],
'purchases':['no','sup','date','total','st'],'payments':['no','party','type','amt','date'],'expenses':['item','cat','amt','date']}
NUM={'q','min','cost','price','bal','total','amt'}
EMP={'products':'r','customers':'rw','invoices':'rw','product_images':'r','categories':'r','vehicles':'r','product_vehicles':'r','alerts':'r','fitment':'r'}
ROLES=['موظف مبيعات','أمين مخزن','محاسب']
UNDOABLE={'products','suppliers','customers','expenses','categories'}
LABEL={'products':'صنف','suppliers':'مورد','customers':'عميل','expenses':'مصروف','purchases':'فاتورة شراء','payments':'دفعة','categories':'تصنيف'}
FIELD={'code':'الكود','n':'الاسم','c':'التصنيف','q':'الكمية','min':'الحد الأدنى','cost':'التكلفة','price':'السعر','barcode':'الباركود','name':'الاسم','phone':'الهاتف','addr':'العنوان','note':'ملاحظات','bal':'الرصيد','item':'البند','cat':'النوع','amt':'المبلغ','date':'التاريخ'}
PHONE_RE=re.compile(r'^[0-9+\s-]{7,20}$')
SESSION_SEC=int(float(os.environ.get('LS_SESSION_HOURS','8'))*3600);LONG_SEC=30*86400;MAXFAIL=5;WINDOW=600;FAILS={}
def throttle(*keys):
    now=time.time()
    for k in keys:
        n,t=FAILS.get(k,(0,0))
        if now-t>WINDOW: FAILS.pop(k,None)
        elif n>=(MAXFAIL if '@' in k else MAXFAIL*4): raise ApiErr(429,'محاولات دخول غلط كتير. استنى 10 دقايق وجرّب تاني')
def failed(*keys):
    now=time.time()
    for k in keys:
        n,t=FAILS.get(k,(0,now));FAILS[k]=(n+1,t)
class ApiErr(Exception):
    def __init__(s,code,msg): s.code,s.msg=code,msg
def db():
    c=sqlite3.connect(DBP,timeout=20.0);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL;');return c
def hp(p,s=None):
    s=s or secrets.token_hex(8);return s+'$'+hashlib.pbkdf2_hmac('sha256',p.encode(),s.encode(),150000).hex()
def chk(p,h): return secrets.compare_digest(hp(p,h.split('$')[0]),h)
def norm(t):
    t=re.sub('[\u064B-\u0652\u0640]','',str(t or ''))
    for a,b in (('أ','ا'),('إ','ا'),('آ','ا'),('ة','ه'),('ى','ي'),('ؤ','و'),('ئ','ي')): t=t.replace(a,b)
    return t.lower().strip()
def safe_int(v):
    try: f=float(v)
    except (TypeError,ValueError): return 0
    if f!=f or f in (math.inf,-math.inf): return 0
    return int(f) if f==int(f) else 0
def fv(v): return int(v) if isinstance(v,float) and v==int(v) else v
def rowd(c,e,i):
    r=c.execute(f'select * from {e} where id=?',(i,)).fetchone();return dict(r) if r else None
def years_ok(yf,yt):
    yf=safe_int(yf) or None;yt=safe_int(yt) or None
    for y in (yf,yt):
        if y is not None and not 1950<=y<=2100: raise ApiErr(400,'السنة لازم تكون بين 1950 و2100')
    if yf and yt and yf>yt: raise ApiErr(400,'سنة البداية أكبر من سنة النهاية')
    return yf,yt
def validate_product(c,b,pid=None):
    if b.get('min') in (None,''): b['min']=0
    code=str(b.get('code','')).strip();name=str(b.get('n','')).strip();cat=str(b.get('c','')).strip()
    b['code']=code;b['n']=name;b['c']=cat
    if not code or not name: raise ApiErr(400,'الكود والاسم مطلوبان')
    try: q,mn,cost,price=[float(b[k]) for k in ('q','min','cost','price')]
    except Exception: raise ApiErr(400,'الكمية والحد الأدنى والأسعار لازم تكون أرقام')
    if min(q,mn,cost,price)<0: raise ApiErr(400,'مينفعش قيمة سالبة')
    if q!=int(q) or mn!=int(mn): raise ApiErr(400,'الكمية والحد الأدنى لازم يكونوا أعداد صحيحة')
    if cat and not c.execute('select 1 from categories where name=?',(cat,)).fetchone(): raise ApiErr(400,'التصنيف مش موجود. أضفه الأول')
    bc=str(b.get('barcode') or '').strip();b['barcode']=bc
    if bc and not bc_ok(bc): raise ApiErr(400,'الباركود لازم يكون حروف إنجليزي وأرقام (حتى 40 حرف)')
    if dup_barcode(c,bc,pid): raise ApiErr(409,'الباركود ده مستخدم لقطعة تانية')
    if c.execute('select 1 from products where lower(code)=lower(?) and id is not ? and is_active=1',(code,pid)).fetchone(): raise ApiErr(409,'الكود ده مستخدم قبل كده')
def validate_party(e,b):
    if e in('customers','suppliers'):
        if not str(b.get('name','')).strip(): raise ApiErr(400,'الاسم مطلوب')
        ph=str(b.get('phone','')).strip()
        if ph and not PHONE_RE.match(ph): raise ApiErr(400,'رقم الهاتف غير صحيح')
        b['name']=str(b['name']).strip();b['phone']=ph
DATE_RE=re.compile(r'^\d{4}-\d{2}-\d{2}$')
def ean13(i):
    d=('200'+str(int(i)).zfill(9))[:12];t=sum(int(x)*(3 if k%2 else 1) for k,x in enumerate(d));return d+str((10-t%10)%10)
def fill_barcodes(c):
    for r in c.execute("select id from products where barcode is null or trim(barcode)=''").fetchall():
        c.execute('update products set barcode=? where id=?',(ean13(r['id']),r['id']))
def bc_ok(bc): return 0<len(bc)<=40 and re.match(r'^[\x21-\x7e]+$',bc) is not None
def dup_barcode(c,bc,pid):
    return bool(bc) and c.execute('select 1 from products where barcode=? and id is not ? and is_active=1',(bc,pid)).fetchone() is not None
def today(): return datetime.date.today().isoformat()
def need_date(v,name):
    v=str(v or '')
    if not DATE_RE.match(v):
        raise ApiErr(400,f'تاريخ {name} غير صحيح (الصيغة 2026-01-31)')
    try: datetime.date.fromisoformat(v)
    except ValueError: raise ApiErr(400,f'تاريخ {name} غير صحيح')
    return v
def invoice_rows(c,frm,to):
    out=[]
    for r in c.execute("""select i.id,i.no,i.cust,i.date,i.total,coalesce(i.disc,0) disc,coalesce(i.status,'active') status,coalesce(i.user_name,'') user_name,
      coalesce((select sum(q*price) from invoice_items where inv_id=i.id),0) sub,coalesce((select sum(q*coalesce(cost,0)) from invoice_items where inv_id=i.id),0) cost
      from invoices i where i.date>=? and i.date<=? order by i.date,i.id""",(frm,to)):
        d=dict(r);d['net']=d['sub']-d['disc'];d['tax']=round(d['total']-d['net'],2);d['profit']=round(d['net']-d['cost'],2);out.append(d)
    return out
def sales_report(c,frm,to,mgr=True):
    frm,to=need_date(frm,'البداية'),need_date(to,'النهاية')
    a,b=datetime.date.fromisoformat(frm),datetime.date.fromisoformat(to)
    if b<a: raise ApiErr(400,'تاريخ النهاية قبل البداية')
    if (b-a).days>400: raise ApiErr(400,'المدى أكبر من 400 يوم')
    rows=invoice_rows(c,frm,to);live=[r for r in rows if r['status']!='cancelled']
    def agg(L):
        return {'count':len(L),'gross':sum(r['total'] for r in L),'net':sum(r['net'] for r in L),'tax':round(sum(r['tax'] for r in L),2),'disc':sum(r['disc'] for r in L),'cost':round(sum(r['cost'] for r in L),2),'profit':round(sum(r['profit'] for r in L),2)}
    days={}
    for k in range((b-a).days+1): days[(a+datetime.timedelta(days=k)).isoformat()]=[]
    for r in live: days[r['date']].append(r)
    by_day=[dict(date=d,**agg(L)) for d,L in days.items()]
    emp={}
    for r in live: emp.setdefault(r['user_name'] or '—',[]).append(r)
    by_emp=[dict(name=n,**agg(L)) for n,L in sorted(emp.items(),key=lambda x:-sum(r['total'] for r in x[1]))]
    return {'from':frm,'to':to,'invoices':rows[::-1],'totals':agg(live),'by_day':by_day,'by_employee':by_emp,'cancelled':len(rows)-len(live)}
def analysis(c,days=90):
    since=(datetime.date.today()-datetime.timedelta(days=days)).isoformat()
    sold={}
    for r in c.execute("""select coalesce(ii.product_id,(select id from products where n=ii.n limit 1)) pid,ii.n n,sum(ii.q*ii.price) rev,sum(ii.q) q from invoice_items ii join invoices i on i.id=ii.inv_id
      where i.date>=? and coalesce(i.status,'active')!='cancelled' group by 1,ii.n""",(since,)):
        sold[r['pid']]=sold.get(r['pid'],0)+r['rev'];sold.setdefault(('n',r['pid']),r['n'])
    items=sorted([(pid,rev) for pid,rev in sold.items() if not isinstance(pid,tuple)],key=lambda x:-x[1]);tot=sum(x[1] for x in items) or 1;cum=0;top=[];cnt={'A':0,'B':0,'C':0}
    names={r['id']:r['n'] for r in c.execute('select id,n from products')}
    for pid,rev in items:
        cum+=rev;cls='A' if cum-rev<tot*.8 else 'B' if cum-rev<tot*.95 else 'C';cnt[cls]+=1
        if len(top)<15: top.append({'n':names.get(pid) or sold.get(('n',pid)) or str(pid),'revenue':round(rev,2),'share':round(rev/tot*100,1),'cls':cls})
    dead=[dict(r) for r in c.execute("select id,n,q,round(q*cost,2) value from products where is_active=1 and q>0 order by value desc")]
    dead=[d for d in dead if d['id'] not in sold][:20]
    return {'period_days':days,'counts':cnt,'top':top,'dead':dead,'dead_value':round(sum(d['value'] for d in dead),2),'revenue':round(tot if items else 0,2)}
def backup_dir(): return os.path.join(os.path.dirname(DBP),'backups')
BK_RE=re.compile(r'^loader-(auto|manual|prerestore|prereset)-\d{8}-\d{6}\.db$')
def make_backup(tag='manual'):
    d=backup_dir();os.makedirs(d,exist_ok=True);name=f"loader-{tag}-{datetime.datetime.now():%Y%m%d-%H%M%S}.db";path=os.path.join(d,name)
    if os.path.exists(path): time.sleep(1.1);name=f"loader-{tag}-{datetime.datetime.now():%Y%m%d-%H%M%S}.db";path=os.path.join(d,name)
    src=sqlite3.connect(DBP);dst=sqlite3.connect(path)
    try: src.backup(dst)
    finally: dst.close();src.close()
    prune_backups();return name
def list_backups():
    d=backup_dir()
    if not os.path.isdir(d): return []
    out=[]
    for f in sorted(os.listdir(d),reverse=True):
        if BK_RE.match(f): st=os.stat(os.path.join(d,f));out.append({'name':f,'size':st.st_size,'ts':datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S'),'kind':f.split('-')[1]})
    return out
def prune_backups(keep=14):
    d=backup_dir()
    for kind,k in (('auto',keep),('manual',keep),('prerestore',5),('prereset',5)):
        fs=sorted([f for f in os.listdir(d) if f.startswith(f'loader-{kind}-')],reverse=True)
        for f in fs[k:]:
            try: os.remove(os.path.join(d,f))
            except OSError: pass
def restore_backup(name):
    if not BK_RE.match(name): raise ApiErr(400,'اسم النسخة غير صحيح')
    path=os.path.join(backup_dir(),name)
    if not os.path.isfile(path): raise ApiErr(404,'النسخة مش موجودة')
    t=sqlite3.connect(path)
    try:
        ok=t.execute("select count(*) from sqlite_master where name in('products','invoices','users')").fetchone()[0]==3
        if ok: ok=t.execute('pragma integrity_check').fetchone()[0]=='ok'
    except sqlite3.DatabaseError: ok=False
    if not ok: t.close();raise ApiErr(400,'ملف النسخة تالف أو مش تبع البرنامج')
    make_backup('prerestore');dst=sqlite3.connect(DBP,timeout=20)
    try: t.backup(dst)
    finally: dst.close();t.close()
    init()
_BK={'on':False}
def start_backups(interval=900):
    if _BK['on'] or os.environ.get('LS_BACKUP','1')=='0': return
    _BK['on']=True
    def loop():
        while True:
            try:
                tag=f"loader-auto-{datetime.date.today():%Y%m%d}"
                if not any(f.startswith(tag) for f in os.listdir(backup_dir())) if os.path.isdir(backup_dir()) else True: make_backup('auto')
            except Exception: pass
            time.sleep(interval)
    threading.Thread(target=loop,daemon=True).start()
def log_act(c,u,action,e,i,old=None,new=None,summary=None,undone=0):
    if summary is None:
        r=new or old or {};nm=r.get('n') or r.get('name') or r.get('item') or r.get('no') or str(i)
        summary=f"{ {'create':'أضاف','update':'عدّل','delete':'حذف'}[action] } {LABEL.get(e,e)} «{nm}»"
        if action=='update' and old and new:
            d=[f"{FIELD.get(k,k)}: {fv(old[k])} ← {fv(new[k])}" for k in ENT.get(e,[]) if old.get(k)!=new.get(k)]
            if d: summary+=' ('+'، '.join(d)+')'
    c.execute('insert into activity_log(ts,user_id,user_name,action,entity,entity_id,summary,old_json,new_json,undone) values(?,?,?,?,?,?,?,?,?,?)',
        (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),u['id'],u['name'],action,e,i,summary,json.dumps(old,ensure_ascii=False) if old else None,json.dumps(new,ensure_ascii=False) if new else None,undone))
def undo(c,u,aid):
    a=c.execute('select * from activity_log where id=?',(aid,)).fetchone()
    if not a or a['undone']: raise ApiErr(404,'العملية دي مش موجودة أو اتراجع عنها قبل كده')
    e,i,act=a['entity'],a['entity_id'],a['action']
    if e not in UNDOABLE or act not in('create','update','delete'): raise ApiErr(400,'العملية دي مش قابلة للتراجع')
    if c.execute('select 1 from activity_log where entity=? and entity_id=? and id>? and undone=0',(e,i,aid)).fetchone(): raise ApiErr(409,'اتعمل تعديل أحدث على نفس العنصر، تراجع عنه الأول')
    old=json.loads(a['old_json']) if a['old_json'] else None;cur=rowd(c,e,i)
    if act=='create':
        if not cur: raise ApiErr(409,'العنصر مش موجود')
        if e=='products': c.execute('update products set is_active=0 where id=?',(i,))
        else: c.execute(f'delete from {e} where id=?',(i,))
        before,after=cur,None
    elif act=='update':
        if e=='products' and c.execute('select 1 from products where lower(code)=lower(?) and id!=? and is_active=1',(old['code'],i)).fetchone(): raise ApiErr(409,'الكود القديم اتستخدم لقطعة تانية')
        if e=='products' and dup_barcode(c,old.get('barcode'),i): raise ApiErr(409,'الباركود القديم اتستخدم لقطعة تانية')
        cols=ENT[e];c.execute(f'update {e} set '+','.join(f'"{k}"=?' for k in cols)+' where id=?',[old.get(k,(cur or {}).get(k)) for k in cols]+[i]);before,after=cur,old
    else:
        if e=='products':
            if c.execute('select 1 from products where lower(code)=lower(?) and id!=? and is_active=1',(old['code'],i)).fetchone(): raise ApiErr(409,'الكود ده اتستخدم لقطعة تانية')
            if dup_barcode(c,old.get('barcode'),i): raise ApiErr(409,'الباركود ده اتستخدم لقطعة تانية')
            c.execute('update products set is_active=1 where id=?',(i,))
        else:
            if cur: raise ApiErr(409,'العنصر موجود بالفعل')
            ks=list(old.keys());c.execute(f'insert into {e}('+','.join('"'+k+'"' for k in ks)+') values('+','.join('?'*len(ks))+')',[old[k] for k in ks])
        before,after=None,rowd(c,e,i)
    c.execute('update activity_log set undone=1 where id=?',(aid,))
    log_act(c,u,'undo',e,i,before,after,summary='تراجع عن: '+a['summary'],undone=1)
def alerts(c):
    since=(datetime.date.today()-datetime.timedelta(days=30)).isoformat()
    sold={r['n']:r['s'] for r in c.execute('select ii.n n,sum(ii.q) s from invoice_items ii join invoices i on i.id=ii.inv_id where i.date>=? group by ii.n',(since,))}
    out=[]
    for p in c.execute('select * from products where is_active=1'):
        q,mn=p['q'],p['min'];rate=(sold.get(p['n']) or 0)/30.0;days=q/rate if rate>0 else None
        lvl='out' if q<=0 else 'low' if q<=mn else 'soon' if days is not None and days<=7 else None
        if lvl: out.append({'id':p['id'],'code':p['code'],'n':p['n'],'c':p['c'],'q':q,'min':mn,'rate':round(rate,2),'days_left':None if days is None else round(days,1),'level':lvl,'suggest':max(1,math.ceil(rate*14+mn-q))})
    order={'out':0,'low':1,'soon':2};out.sort(key=lambda a:(order[a['level']],a['days_left'] if a['days_left'] is not None else 1e9));return out
def invoice_detail(c,i):
    r=c.execute('select * from invoices where id=?',(i,)).fetchone()
    if not r: raise ApiErr(404,'الفاتورة غير موجودة')
    items=[dict(x) for x in c.execute('select n,q,price from invoice_items where inv_id=? order by id',(i,))]
    sub=sum(x['q']*x['price'] for x in items);disc=r['disc'] or 0;ph=c.execute('select phone from customers where name=? limit 1',(r['cust'],)).fetchone()
    return {'id':r['id'],'no':r['no'],'cust':r['cust'],'date':r['date'],'status':r['status'] or 'active','user_name':r['user_name'] or '','items':items,'subtotal':sub,'disc':disc,'tax':round(r['total']-(sub-disc),2),'total':r['total'],'phone':ph['phone'] if ph else ''}
def fitment(c,mk,md,yr):
    sql='''select p.id,p.code,p.n,p.c,p.q,p.min,p.price,pv.year_from,pv.year_to from product_vehicles pv join vehicles v on v.id=pv.vehicle_id join products p on p.id=pv.product_id
    where p.is_active=1 and v.make=? and v.model=?'''
    a=[mk,md]
    if yr: sql+=' and (pv.year_from is null or pv.year_from<=?) and (pv.year_to is null or pv.year_to>=?)';a+=[yr,yr]
    return [{**dict(r),'low':r['q']<=r['min']} for r in c.execute(sql+' order by p.c,p.n',a)]
def meta_get(c,k):
    r=c.execute('select v from meta where k=?',(k,)).fetchone();return r['v'] if r else None
def meta_set(c,k,v): c.execute('insert into meta(k,v) values(?,?) on conflict(k) do update set v=excluded.v',(k,str(v)))
def parse_years(y):
    m=re.match(r'^\s*(\d{4})\s*[-–]\s*(\d{4})\s*$',str(y or ''))
    if m: return int(m[1]),int(m[2])
    m=re.match(r'^\s*(\d{4})\s*$',str(y or ''))
    return (int(m[1]),int(m[1])) if m else (None,None)
def split_models(model):
    ps=[x.strip() for x in str(model or '').split('/') if x.strip()]
    if not ps: return []
    pre=ps[0].rsplit(' ',1)[0] if ' ' in ps[0] else ''
    return [ps[0]]+[(pre+' '+x if pre and ' ' not in x else x) for x in ps[1:]]
def add_vehicle(c,mk,md):
    r=c.execute('select id from vehicles where make=? and model=?',(mk,md)).fetchone()
    return r['id'] if r else c.execute('insert into vehicles(make,model) values(?,?)',(mk,md)).lastrowid
def migrate_legacy(c):
    cols=[r[1] for r in c.execute('pragma table_info(activity_log)')]
    if cols and 'summary' not in cols: c.execute('alter table activity_log rename to activity_log_legacy')
    if c.execute("select 1 from sqlite_master where type='table' and name='compatibility'").fetchone():
        return c.execute('select product_id,brand,model,years from compatibility').fetchall()
    return []
def addcol(c,t,col,decl):
    if col not in {r[1] for r in c.execute(f'pragma table_info({t})')}: c.execute(f'alter table {t} add column "{col}" {decl}')
def init():
    os.makedirs(os.path.dirname(DBP),exist_ok=True)
    if os.path.exists(DBP) and os.path.getsize(DBP)>0:
        try:
            t=sqlite3.connect(DBP);has=t.execute("select 1 from sqlite_master where name='meta'").fetchone();s3=t.execute("select 1 from meta where k='schema3'").fetchone() if has else None;t.close()
            if not has or not s3: shutil.copy2(DBP,DBP+'.bak-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
        except Exception: pass
    c=db()
    for t,cols in ENT.items():
        c.execute(f'create table if not exists {t}(id integer primary key autoincrement,'+','.join(f'"{k}" '+('real' if k in NUM else 'text') for k in cols)+')')
    for t,cols in ENT.items():
        for k in cols: addcol(c,t,k,'real' if k in NUM else 'text')
    legacy=migrate_legacy(c)
    c.executescript('''create table if not exists invoices(id integer primary key autoincrement,no text,cust text,date text,total real,disc real);
    create table if not exists invoice_items(id integer primary key autoincrement,inv_id integer references invoices(id),n text,q integer,price real);
    create table if not exists users(id integer primary key autoincrement,name text,email text unique,phone text,pass text,role text,st text default '');
    create table if not exists sessions(token text primary key,uid integer);
    create table if not exists product_images(product_id integer primary key,thumb text,feat text);
    create table if not exists categories(id integer primary key autoincrement,name text not null unique collate nocase);
    create table if not exists vehicles(id integer primary key autoincrement,make text not null,model text not null,unique(make,model));
    create table if not exists product_vehicles(product_id integer not null,vehicle_id integer not null,year_from integer,year_to integer,primary key(product_id,vehicle_id));
    create table if not exists activity_log(id integer primary key autoincrement,ts text,user_id integer,user_name text,action text,entity text,entity_id integer,summary text,old_json text,new_json text,undone integer not null default 0);
    create table if not exists meta(k text primary key,v text);''')
    try: c.execute('alter table products add column is_active integer not null default 1')
    except sqlite3.OperationalError: pass
    c.execute('drop index if exists idx_products_code')
    try: c.execute('create unique index if not exists idx_products_code_active on products(lower(code)) where is_active=1')
    except sqlite3.IntegrityError: pass
    try: c.execute('alter table sessions add column ts integer not null default 0')
    except sqlite3.OperationalError: pass
    c.execute('update sessions set ts=? where ts=0',(int(time.time()),))
    c.execute('create table if not exists purchase_items(id integer primary key autoincrement,purchase_id integer,product_id integer,n text,q integer,cost real)')
    for t,col,decl in (('invoices','status',"text default 'active'"),('invoices','user_id','integer'),('invoices','user_name','text'),('invoices','cancelled_at','text'),('invoices','cancelled_by','text'),('invoice_items','product_id','integer'),('invoice_items','cost','real'),('purchases','stock_applied','integer default 0'),('purchases','received_at','text'),('users','must_change','integer default 0'),('sessions','rem','integer default 0')): addcol(c,t,col,decl)
    c.execute('update invoice_items set product_id=(select id from products where n=invoice_items.n order by is_active desc,id limit 1) where product_id is null')
    c.execute('update invoice_items set cost=coalesce((select cost from products where id=invoice_items.product_id),0) where cost is null')
    c.executescript("create trigger if not exists trg_stock_nonneg before update of q on products when new.q<0 begin select raise(abort,'negative stock'); end;")
    if not c.execute('select 1 from users').fetchone():
        for n,e,r in (('مدير النظام','admin@loader.com','مدير'),('سارة - موظفة','staff@loader.com','موظف مبيعات')):
            c.execute('insert into users(name,email,pass,role,must_change) values(?,?,?,?,1)',(n,e,hp('123456'),r))
        for r in [('FL-1001','فلتر زيت المحرك','فلاتر',12,5,300,450),('HY-2002','سلك هيدروليك','هيدروليك',5,5,220,320),('TR-3003','تيل فرامل','فرامل',9,10,520,680),('AC-4004','مبرد زيت','تبريد',15,10,180,250),('BK-5005','بلف هيدروليك','هيدروليك',6,5,620,750),('BK-6006','جلبة جاروف','جاروف',20,5,120,180),('ENG-7007','طقم شنبر محرك','محركات',4,2,1500,2200),('PUMP-8008','طلمبة هيدروليك كات','هيدروليك',2,3,4500,6800),('RAD-9009','رادياتير مياه كبير','تبريد',3,2,2800,3900),('PIN-1010','بنز طلمبة هيدروليك','هيدروليك',15,5,450,700)]:
            c.execute('insert into products(code,n,c,q,"min",cost,price) values(?,?,?,?,?,?,?)',r)
        for r in [('شركة التوريدات العامة','01012345678','القاهرة - مدينة نصر','جودة عالية'),('مؤسسة قطع الغيار','01098765432','الجيزة - حدائق الأهرام','أسعار مناسبة'),('شركة المعدات الثقيلة','01122334455','السويس','مواعيد ممتازة')]:
            c.execute('insert into suppliers(name,phone,addr,note) values(?,?,?,?)',r)
        for r in [('مصطفى (العميل المميز)','01000000000',0),('شركة النيل','01111111111',0),('أحمد محمد','01222222222',1500),('مؤسسة الصحراء','01033333333',0),('علي خالد','01555555555',800),('محمود جمعة','01066666666',0),('مؤسسة الأهرام للمقاولات','01011223344',2500),('مقاولات العمران','01299887766',0),('شركة المقاولون العرب','01144556677',4200)]:
            c.execute('insert into customers(name,phone,bal) values(?,?,?)',r)
        c.execute("insert into purchases(no,sup,date,total,st) values('PO-101','شركة التوريدات العامة','2026-10-09',21000,'تم الاستلام')")
        c.execute("insert into expenses(item,cat,amt,date) values('إيجار المحل','ثابتة',6000,'2026-10-01')")
    if not meta_get(c,'pw_migrated'):   # ترحيل مرة واحدة: أي حساب لسه على 123456 يطلب تغيير كلمة المرور
        for u in c.execute('select id,pass from users where coalesce(must_change,0)=0').fetchall():
            try:
                if chk('123456',u['pass'] or ''): c.execute('update users set must_change=1 where id=?',(u['id'],))
            except Exception: pass
        meta_set(c,'pw_migrated','1')
    c.execute("insert or ignore into categories(name) select distinct c from products where c is not null and trim(c)<>''")
    if legacy and not meta_get(c,'compat_migrated'):
        for pid,br,md,yrs in legacy:
            p=c.execute('select id from products where id=?',(int(pid or 0),)).fetchone()
            if not p: continue
            yf,yt=parse_years(yrs)
            for m in split_models(md): c.execute('insert or ignore into product_vehicles(product_id,vehicle_id,year_from,year_to) values(?,?,?,?)',(p['id'],add_vehicle(c,str(br).strip(),m),yf,yt))
        meta_set(c,'compat_migrated','1')
    if legacy: c.execute('alter table compatibility rename to compatibility_legacy')
    if not meta_get(c,'demo_seeded') and os.environ.get('LS_DEMO','1')!='0':
        try:
            import demo;demo.seed(c,add_vehicle);meta_set(c,'demo_seeded','1')
            c.execute("update invoices set user_name=case when id%3=0 then 'مدير النظام' else 'سارة - موظفة' end where user_name is null")
        except ImportError: pass
    c.execute('update invoice_items set product_id=(select id from products where n=invoice_items.n order by is_active desc,id limit 1) where product_id is null')
    c.execute('update invoice_items set cost=coalesce((select cost from products where id=invoice_items.product_id),0) where cost is null')
    fill_barcodes(c)
    try: c.execute("create unique index if not exists idx_products_barcode on products(barcode) where is_active=1 and barcode is not null and barcode<>''")
    except sqlite3.IntegrityError: pass
    meta_set(c,'schema3','1')
    c.commit();c.close()
def lic_path(): return os.path.join(os.path.dirname(DBP),'license.key')
def lic_state_path(): return os.path.join(os.path.dirname(DBP),'license.state')
def admin_needs_password_setup():
    """True while the admin account still uses the default password or must change it (بيمنع نشر البرنامج أونلاين)."""
    if not os.path.exists(DBP): return True
    try:
        try: c=sqlite3.connect(pathlib.Path(os.path.abspath(DBP)).as_uri()+'?mode=ro',uri=True,timeout=5)
        except Exception: c=sqlite3.connect(DBP,timeout=5)   # قراءة عادية لو القراءة-فقط مش متاحة
        try:
            try: rows=c.execute("select pass,must_change from users where role='مدير'").fetchall()
            except sqlite3.OperationalError: rows=[(r[0],0) for r in c.execute("select pass from users where role='مدير'").fetchall()]
        finally: c.close()
    except Exception: return True
    if not rows: return True
    for pw,mc in rows:
        if mc: return True
        try:
            if chk('123456',pw or ''): return True
        except Exception: return True
    return False
def lic_status():
    if os.environ.get('LS_LICENSE')=='off' and not FROZEN: return {'ok':True,'name':'نسخة تطوير','expires':None,'days_left':None,'reason':'','machine_id':lic.machine_id(),'dev':True}
    lic.STATE_PATH=lic_state_path()
    try: key=open(lic_path(),encoding='utf-8').read()
    except OSError: key=''
    st=lic.check_key(key) if key.strip() else {'ok':False,'reason':'البرنامج محتاج تفعيل','name':'','expires':None,'days_left':None}
    st['machine_id']=lic.machine_id();return st
def lan_ip():
    try:
        s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(('8.8.8.8',80));ip=s.getsockname()[0];s.close();return ip
    except Exception: return '127.0.0.1'
def receive_purchase(c,u,pid):
    r=c.execute('select * from purchases where id=?',(pid,)).fetchone()
    if not r: raise ApiErr(404,'الفاتورة مش موجودة')
    if r['st']=='ملغي': raise ApiErr(409,'الفاتورة دي ملغاة')
    if r['st']=='تم الاستلام' and (r['stock_applied'] or 0): raise ApiErr(409,'الفاتورة اتستلمت قبل كده')
    items=c.execute('select * from purchase_items where purchase_id=?',(pid,)).fetchall()
    for it in items:
        p=c.execute('select q,cost from products where id=?',(it['product_id'],)).fetchone()
        if not p: continue
        nq=p['q']+it['q'];nc=round((p['q']*p['cost']+it['q']*it['cost'])/nq,2) if p['q']>0 else it['cost']
        c.execute('update products set q=?,cost=? where id=?',(nq,nc,it['product_id']))
    c.execute("update purchases set st='تم الاستلام',stock_applied=?,received_at=? where id=?",(1 if items else 0,datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),pid))
    log_act(c,u,'update','purchases',pid,summary=f"استلم فاتورة الشراء {r['no']}"+(' وزوّد المخزون' if items else ''),undone=1)
def cancel_purchase(c,u,pid):
    r=c.execute('select * from purchases where id=?',(pid,)).fetchone()
    if not r: raise ApiErr(404,'الفاتورة مش موجودة')
    if r['st']=='ملغي': raise ApiErr(409,'الفاتورة دي ملغاة قبل كده')
    if r['stock_applied']:
        items=c.execute('select * from purchase_items where purchase_id=?',(pid,)).fetchall()
        for it in items:
            p=c.execute('select q from products where id=?',(it['product_id'],)).fetchone()
            if p and p['q']<it['q']: raise ApiErr(409,f"مخزون «{it['n']}» أقل من الكمية المستلمة (اتباع منها)، ما ينفعش تلغي")
        for it in items: c.execute('update products set q=q-? where id=?',(it['q'],it['product_id']))
    c.execute("update purchases set st='ملغي',stock_applied=0 where id=?",(pid,))
    log_act(c,u,'update','purchases',pid,summary=f"ألغى فاتورة الشراء {r['no']}"+(' ورجّع المخزون' if r['stock_applied'] else ''),undone=1)
def create_purchase(c,u,b):
    sup=str(b.get('sup','')).strip()[:100]
    if not sup: raise ApiErr(400,'اختار المورد')
    date=need_date(b.get('date') or today(),'الفاتورة');items=b.get('items')
    if not isinstance(items,list) or not items: raise ApiErr(400,'أضف قطعة واحدة على الأقل')
    lines=[];total=0
    for it in items:
        if not isinstance(it,dict): raise ApiErr(400,'بيانات البنود غير صحيحة')
        p=c.execute('select id,n from products where id=? and is_active=1',(safe_int(it.get('product_id')),)).fetchone();q=safe_int(it.get('q'))
        try: cost=float(it.get('cost'))
        except (TypeError,ValueError): raise ApiErr(400,'سعر الوحدة لازم يكون رقم')
        if not p or q<1 or cost<0 or cost!=cost: raise ApiErr(400,'قطعة أو كمية أو سعر غير صحيح')
        lines.append((p['id'],p['n'],q,cost));total+=q*cost
    i=c.execute("insert into purchases(no,sup,date,total,st,stock_applied) values('',?,?,?,'قيد الانتظار',0)",(sup,date,round(total,2))).lastrowid;no='PB-%04d'%i
    c.execute('update purchases set no=? where id=?',(no,i))
    c.executemany('insert into purchase_items(purchase_id,product_id,n,q,cost) values(?,?,?,?,?)',[(i,)+l for l in lines])
    log_act(c,u,'create','purchases',i,summary=f"سجّل فاتورة شراء {no} من «{sup}» بقيمة {fv(round(total,2))} ج.م",undone=1)
    if b.get('receive'): receive_purchase(c,u,i)
    return i,no
def import_products(c,u,b):
    rows=b.get('rows');commit=bool(b.get('commit'));mk=b.get('create_categories',True)
    if not isinstance(rows,list) or not rows: raise ApiErr(400,'الملف فاضي')
    if len(rows)>5000: raise ApiErr(400,'الحد الأقصى 5000 صف في المرة')
    cats={r[0].lower():r[0] for r in c.execute('select name from categories')};codes={r[0].lower() for r in c.execute('select code from products where is_active=1')}
    bcs={r[0] for r in c.execute("select barcode from products where is_active=1 and barcode is not null and barcode<>''")}
    errs=[];ok=[];newcats={};seen=set();seenb=set()
    for n,r in enumerate(rows,1):
        try:
            if not isinstance(r,dict): raise ApiErr(400,'صف غير صحيح')
            code=str(r.get('code','')).strip();name=str(r.get('n','')).strip();cat=str(r.get('c','')).strip();bc=str(r.get('barcode') or '').strip()
            if not code or not name: raise ApiErr(400,'الكود أو الاسم ناقص')
            if code.lower() in codes or code.lower() in seen: raise ApiErr(409,'الكود مكرر')
            nums={}
            for k in ('q','min','cost','price'):
                v=r.get(k)
                if v in (None,'') and k=='min': v=0
                try: x=float(v)
                except (TypeError,ValueError): raise ApiErr(400,f'قيمة «{FIELD[k]}» مش رقم')
                if x<0 or x!=x or (k in('q','min') and x!=int(x)): raise ApiErr(400,f'قيمة «{FIELD[k]}» غير صحيحة')
                nums[k]=x
            if bc:
                if not bc_ok(bc): raise ApiErr(400,'الباركود غير صحيح')
                if bc in bcs or bc in seenb: raise ApiErr(409,'الباركود مكرر')
            if cat and cat.lower() not in cats and cat.lower() not in newcats:
                if not mk: raise ApiErr(400,'التصنيف مش موجود')
                newcats[cat.lower()]=cat
            ok.append(dict(code=code,n=name[:200],c=cats.get(cat.lower()) or newcats.get(cat.lower(),''),q=int(nums['q']),min=int(nums['min']),cost=nums['cost'],price=nums['price'],barcode=bc));seen.add(code.lower())
            if bc: seenb.add(bc)
        except ApiErr as e: errs.append({'row':n,'error':e.msg})
    res={'ok':True,'valid':len(ok),'errors':errs,'created':0,'new_categories':sorted(newcats.values())}
    if commit and ok:
        for cat in newcats.values(): c.execute('insert or ignore into categories(name) values(?)',(cat,))
        for r in ok:
            i=c.execute('insert into products(code,n,c,q,"min",cost,price,barcode) values(?,?,?,?,?,?,?,?)',(r['code'],r['n'],r['c'],r['q'],r['min'],r['cost'],r['price'],r['barcode'])).lastrowid
            if not r['barcode']: c.execute('update products set barcode=? where id=?',(ean13(i),i))
        log_act(c,u,'create','import',0,summary=f'استورد {len(ok)} صنف من ملف',undone=1);res['created']=len(ok)
    return res
class H(BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def out(s,code,obj,cookie=None):
        b=json.dumps(obj,ensure_ascii=False).encode();s.send_response(code);s.send_header('Content-Type','application/json; charset=utf-8');s.send_header('Content-Length',str(len(b)))
        if cookie: s.send_header('Set-Cookie',cookie)
        s.end_headers();s.wfile.write(b)
    def tok(s):
        for p in s.headers.get('Cookie','').split(';'):
            k,_,v=p.strip().partition('=')
            if k=='sid': return v
    def ip(s): return (s.headers.get('CF-Connecting-IP') or s.headers.get('X-Forwarded-For','').split(',')[0].strip() or s.client_address[0])
    def me(s,c):
        t=s.tok();now=int(time.time())
        u=c.execute("select u.* from sessions s join users u on u.id=s.uid where s.token=? and s.ts>?-(case when s.rem=1 then ? else ? end) and coalesce(u.st,'')!='disabled'",(t,now,LONG_SEC,SESSION_SEC)).fetchone() if t else None
        if u: c.execute('update sessions set ts=? where token=? and ts<?',(now,t,now-300));c.commit()
        return u
    def static(s):
        p=s.path.split('?')[0];p='/index.html' if p=='/' else p;f=os.path.normpath(os.path.join(STAT,p.lstrip('/')))
        if not f.startswith(STAT) or not os.path.isfile(f): s.send_response(404);s.end_headers();return
        b=open(f,'rb').read();s.send_response(200);s.send_header('Content-Type',(mimetypes.guess_type(f)[0] or 'text/plain')+'; charset=utf-8');s.send_header('Content-Length',str(len(b)));s.end_headers();s.wfile.write(b)
    def dispatch(s,m):
        if not s.path.startswith('/api/'): return s.static()
        n=int(s.headers.get('Content-Length') or 0)
        try: body=json.loads(s.rfile.read(n) or b'{}') if n else {}
        except Exception: return s.out(400,{'error':'بيانات غير صحيحة'})
        if not isinstance(body,dict): return s.out(400,{'error':'بيانات غير صحيحة'})
        c=db();s.qs={k:v[0] for k,v in parse_qs(urlparse(s.path).query).items()}
        try: s.route(c,m,s.path[5:].split('?')[0].strip('/').split('/'),body)
        except ApiErr as e: c.rollback();s.out(e.code,{'error':e.msg})
        except Exception:
            c.rollback()
            if os.environ.get('LS_DEBUG'): import traceback;traceback.print_exc()
            s.out(500,{'error':'خطأ في الخادم'})
        finally: c.close()
    def do_GET(s): s.dispatch('GET')
    def do_POST(s): s.dispatch('POST')
    def do_PUT(s): s.dispatch('PUT')
    def do_DELETE(s): s.dispatch('DELETE')
    def route(s,c,m,P,b):
        e=P[0]
        if e=='license':
            if m=='GET': return s.out(200,lic_status())
            if m=='POST':
                ks=('lic:'+s.ip(),);throttle(*ks);key=''.join(str(b.get('key','')).split());lic.STATE_PATH=lic_state_path();st=lic.check_key(key)
                if not st['ok']: failed(*ks);raise ApiErr(400,st['reason'])
                os.makedirs(os.path.dirname(lic_path()),exist_ok=True);open(lic_path(),'w',encoding='utf-8').write(key);return s.out(200,lic_status())
            raise ApiErr(405,'غير مسموح')
        if not lic_status()['ok']: raise ApiErr(402,'البرنامج محتاج تفعيل')
        if e=='login' and m=='POST':
            em=str(b.get('email','')).lower();ks=('e:'+em,'ip:'+s.ip());throttle(*ks)
            u=c.execute('select * from users where email=?',(em,)).fetchone()
            if not u or not chk(str(b.get('pass','')),u['pass']): failed(*ks);raise ApiErr(401,'البريد أو كلمة المرور غير صحيحة')
            if u['st']=='pending': raise ApiErr(403,'حسابك قيد موافقة المدير')
            if u['st']=='disabled': raise ApiErr(403,'الحساب ده موقوف. كلّم المدير')
            if (u['role']=='مدير')!=(b.get('role')=='manager'): raise ApiErr(403,'اختر نوع الدخول الصحيح (مدير / موظف)')
            FAILS.pop('e:'+em,None);t=secrets.token_hex(24);now=int(time.time());rem=1 if b.get('remember') else 0;c.execute('delete from sessions where ts<?',(now-LONG_SEC,));c.execute('insert into sessions(token,uid,ts,rem) values(?,?,?,?)',(t,u['id'],now,rem));c.commit()
            sec='; Secure' if s.headers.get('X-Forwarded-Proto','').lower()=='https' else ''
            return s.out(200,{'id':u['id'],'name':u['name'],'email':u['email'],'role':u['role'],'weak':str(b.get('pass',''))=='123456' or bool(u['must_change'])},f'sid={t}; HttpOnly; SameSite=Strict; Path=/; Max-Age={LONG_SEC if rem else SESSION_SEC}{sec}')
        if e=='register' and m=='POST':
            n,em,pw=str(b.get('name','')).strip(),str(b.get('email','')).strip().lower(),str(b.get('pass',''))
            if len(n)<3 or not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$',em) or len(pw)<6 or b.get('role') not in ROLES: raise ApiErr(400,'بيانات التسجيل غير صحيحة')
            if c.execute('select 1 from users where email=?',(em,)).fetchone(): raise ApiErr(409,'هذا البريد مسجل بالفعل')
            c.execute("insert into users(name,email,phone,pass,role,st) values(?,?,?,?,?,'pending')",(n,em,str(b.get('phone',''))[:20],hp(pw),b['role']));c.commit();return s.out(201,{'ok':True})
        if e=='forgot' and m=='POST':
            em=str(b.get('email','')).strip().lower();code=str(b.get('code','')).strip().upper();new=str(b.get('new',''))
            ks=('fg:'+em,'fgip:'+s.ip());throttle(*ks)
            u2=c.execute("select * from users where email=? and role='مدير'",(em,)).fetchone();h=meta_get(c,'recovery_hash')
            if not (u2 and h and code and chk(code,h)): failed(*ks);raise ApiErr(400,'البريد أو كود الاسترجاع غير صحيح')
            if len(new)<6 or new=='123456': raise ApiErr(400,'كلمة المرور الجديدة لازم تكون 6 أحرف على الأقل وغير الافتراضية')
            c.execute('update users set pass=?,must_change=0 where id=?',(hp(new),u2['id']));c.execute('delete from sessions where uid=?',(u2['id'],));c.execute("delete from meta where k='recovery_hash'")
            log_act(c,u2,'update','users',u2['id'],summary='استرجع حسابه بكود الاسترجاع وغيّر كلمة المرور',undone=1);c.commit();return s.out(200,{'ok':True})
        u=s.me(c)
        if e=='logout':
            c.execute('delete from sessions where uid=?',(u['id'],)) if u else 0;c.commit();return s.out(200,{'ok':True},'sid=; Max-Age=0; Path=/')
        if not u: raise ApiErr(401,'سجّل الدخول أولًا')
        if (u['must_change'] or 0) and e!='me' and not (e=='password' and m=='POST'):
            raise ApiErr(403,'لازم تغيّر كلمة المرور الافتراضية الأول (اضغط على اسمك فوق ← تغيير كلمة المرور)')
        mgr=u['role']=='مدير'
        if e=='me': return s.out(200,{'id':u['id'],'name':u['name'],'email':u['email'],'role':u['role']})
        if e=='password' and m=='POST':
            old,new=str(b.get('old','')),str(b.get('new',''))
            throttle('pw:'+str(u['id']))
            if not chk(old,u['pass']): failed('pw:'+str(u['id']));raise ApiErr(400,'كلمة المرور الحالية غير صحيحة')
            if len(new)<6: raise ApiErr(400,'كلمة المرور الجديدة لازم تكون 6 أحرف على الأقل')
            if new==old or new=='123456': raise ApiErr(400,'اختار كلمة مرور جديدة وأقوى من القديمة')
            c.execute('update users set pass=?,must_change=0 where id=?',(hp(new),u['id']));c.execute('delete from sessions where uid=? and token!=?',(u['id'],s.tok() or ''))
            log_act(c,u,'update','users',u['id'],summary='غيّر كلمة المرور الخاصة به',undone=1);c.commit();return s.out(200,{'ok':True})
        if e=='users':
            if not mgr: raise ApiErr(403,'غير مسموح')
            if m=='GET': return s.out(200,[dict(r) for r in c.execute('select id,name,email,role,st from users order by id')])
            if m=='POST' and len(P)==3 and P[2]=='approve':
                t=c.execute('select name from users where id=?',(P[1],)).fetchone();c.execute("update users set st='' where id=?",(P[1],))
                if t: log_act(c,u,'approve','users',int(P[1]),summary=f"وافق على حساب «{t['name']}»",undone=1)
                c.commit();return s.out(200,{'ok':True})
            if m=='POST' and len(P)==3 and P[2]=='reset_password':
                t=c.execute('select id,name from users where id=?',(P[1],)).fetchone()
                if not t: raise ApiErr(404,'المستخدم مش موجود')
                temp=''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(8))
                c.execute('update users set pass=?,must_change=1 where id=?',(hp(temp),t['id']));c.execute('delete from sessions where uid=?',(t['id'],))
                log_act(c,u,'update','users',t['id'],summary=f"صفّر كلمة مرور «{t['name']}»",undone=1);c.commit();return s.out(200,{'temp':temp})
            if m=='POST' and len(P)==3 and P[2]=='toggle':
                t=c.execute('select id,name,st from users where id=?',(P[1],)).fetchone()
                if not t: raise ApiErr(404,'المستخدم مش موجود')
                if t['id']==u['id']: raise ApiErr(400,'ما تقدرش توقف حسابك أنت')
                if t['st']=='pending': raise ApiErr(400,'الحساب لسه بانتظار الموافقة')
                ns='' if t['st']=='disabled' else 'disabled';c.execute('update users set st=? where id=?',(ns,t['id']))
                if ns: c.execute('delete from sessions where uid=?',(t['id'],))
                log_act(c,u,'update','users',t['id'],summary=('أوقف' if ns else 'فعّل')+f" حساب «{t['name']}»",undone=1);c.commit();return s.out(200,{'st':ns})
            raise ApiErr(404,'غير موجود')
        if not mgr:
            pm=EMP.get(e)
            if not pm or (m!='GET' and pm=='r'): raise ApiErr(403,'ليس لديك صلاحية')
        if e=='network_info':
            ip=lan_ip();port=os.environ.get('PORT',8000);return s.out(200,{'ip':ip,'port':port,'url':f'http://{ip}:{port}'})
        if e=='stats':
            d=max(1,min(safe_int(s.qs.get('days')) or 7,400));to=datetime.date.today();r=sales_report(c,(to-datetime.timedelta(days=d-1)).isoformat(),to.isoformat())
            return s.out(200,{'from':r['from'],'to':r['to'],'by_day':r['by_day'],'totals':r['totals']})
        if e=='reports' and len(P)==2 and P[1]=='sales': return s.out(200,sales_report(c,s.qs.get('from',''),s.qs.get('to','')))
        if e=='analysis': return s.out(200,analysis(c,max(7,min(safe_int(s.qs.get('days')) or 90,365))))
        if e=='backups':
            if m=='GET': return s.out(200,list_backups())
            if m=='POST' and len(P)==1:
                c.commit();n=make_backup('manual');log_act(c,u,'create','backups',0,summary=f'أخد نسخة احتياطية {n}',undone=1);c.commit();return s.out(201,{'name':n})
            if m=='POST' and len(P)==3 and P[2]=='restore':
                c.commit();restore_backup(P[1]);c2=db();log_act(c2,u,'update','backups',0,summary=f'استرجع النسخة {P[1]}',undone=1);c2.commit();c2.close();return s.out(200,{'ok':True})
            raise ApiErr(404,'غير موجود')
        if e=='recovery' and m=='POST':
            code='-'.join(''.join(secrets.choice('ABCDEFGHJKMNPQRSTUVWXYZ23456789') for _ in range(4)) for _ in range(3))
            meta_set(c,'recovery_hash',hp(code));log_act(c,u,'update','users',u['id'],summary='أنشأ كود استرجاع جديد للحساب',undone=1);c.commit();return s.out(200,{'code':code})
        if e=='reset_data' and m=='POST':
            if str(b.get('confirm',''))!='امسح': raise ApiErr(400,'اكتب كلمة التأكيد: امسح')
            c.commit();bk=make_backup('prereset')
            for t in ('invoice_items','invoices','purchase_items','purchases','payments','expenses','customers','suppliers','product_images','product_vehicles','products','activity_log'): c.execute(f'delete from {t}')
            meta_set(c,'demo_seeded','1');log_act(c,u,'update','reset',0,summary='مسح كل البيانات التجريبية وبدء بيانات حقيقية',undone=1);c.commit();return s.out(200,{'ok':True,'backup':bk})
        if e=='products' and len(P)==2 and P[1]=='import' and m=='POST':
            res=import_products(c,u,b);c.commit();return s.out(200,res)
        if e=='purchases':
            if m=='GET' and len(P)==1: return s.out(200,[dict(r) for r in c.execute('select p.*,(select count(*) from purchase_items where purchase_id=p.id) lines from purchases p order by p.id desc')])
            if m=='GET' and len(P)==2:
                r=rowd(c,'purchases',P[1])
                if not r: raise ApiErr(404,'الفاتورة مش موجودة')
                r['items']=[dict(x) for x in c.execute('select product_id,n,q,cost from purchase_items where purchase_id=?',(P[1],))];return s.out(200,r)
            if m=='POST' and len(P)==1: i,no=create_purchase(c,u,b);c.commit();return s.out(201,{'id':i,'no':no})
            if m=='POST' and len(P)==3 and P[2]=='receive': receive_purchase(c,u,int(P[1]));c.commit();return s.out(200,{'ok':True})
            if m=='POST' and len(P)==3 and P[2]=='cancel': cancel_purchase(c,u,int(P[1]));c.commit();return s.out(200,{'ok':True})
            if m in('PUT','DELETE') and len(P)==2:
                r=rowd(c,'purchases',P[1])
                if r and (c.execute('select 1 from purchase_items where purchase_id=?',(P[1],)).fetchone() or r.get('stock_applied')): raise ApiErr(409,'الفاتورة دي ليها بنود. استخدم زرار الإلغاء')
        if e=='alerts': return s.out(200,alerts(c))
        if e=='fitment':
            mk,md=s.qs.get('make','').strip(),s.qs.get('model','').strip()
            if not mk or not md: raise ApiErr(400,'اختار الماركة والموديل')
            return s.out(200,fitment(c,mk,md,safe_int(s.qs.get('year'))))
        if e=='activity':
            if m=='GET':
                rows=[dict(r) for r in c.execute('select id,ts,user_name,action,entity,entity_id,summary,undone from activity_log order by id desc limit 200')]
                for r in rows:
                    nu=r['entity'] in UNDOABLE and r['action'] in('create','update','delete')
                    r['can_undo']=bool(nu and not r['undone'] and not c.execute('select 1 from activity_log where entity=? and entity_id=? and id>? and undone=0',(r['entity'],r['entity_id'],r['id'])).fetchone())
                    r['undone']=bool(r['undone'] and nu)
                return s.out(200,rows)
            if m=='POST' and len(P)==3 and P[2]=='undo': undo(c,u,int(P[1]));c.commit();return s.out(200,{'ok':True})
            raise ApiErr(404,'غير موجود')
        if e=='product_images':
            if m=='GET': return s.out(200,[dict(r) for r in c.execute('select * from product_images')])
            if m=='PUT':
                th,ft=str(b.get('thumb',''))[:60000],str(b.get('feat',''))[:30000]
                if not th.startswith('data:image/') or not ft.startswith('['): raise ApiErr(400,'صورة غير صحيحة')
                c.execute('insert into product_images(product_id,thumb,feat) values(?,?,?) on conflict(product_id) do update set thumb=excluded.thumb,feat=excluded.feat',(P[1],th,ft));c.commit();return s.out(200,{'ok':True})
            if m=='DELETE': c.execute('delete from product_images where product_id=?',(P[1],));c.commit();return s.out(200,{'ok':True})
            raise ApiErr(405,'غير مسموح')
        if e=='categories':
            if m=='GET': return s.out(200,[dict(r) for r in c.execute('select * from categories order by name collate nocase')])
            if m=='POST':
                n=str(b.get('name','')).strip()[:60]
                if not n: raise ApiErr(400,'اكتب اسم التصنيف')
                try: i=c.execute('insert into categories(name) values(?)',(n,)).lastrowid
                except sqlite3.IntegrityError: raise ApiErr(409,'التصنيف ده موجود بالفعل')
                log_act(c,u,'create','categories',i,new=rowd(c,'categories',i));c.commit();return s.out(201,{'ok':True,'id':i})
            if m=='DELETE':
                r=rowd(c,'categories',P[1])
                if not r: raise ApiErr(404,'غير موجود')
                if c.execute('select 1 from products where c=? collate nocase and is_active=1',(r['name'],)).fetchone(): raise ApiErr(409,'فيه قطع تابعة للتصنيف ده، انقلها أو احذفها الأول')
                c.execute('delete from categories where id=?',(P[1],));log_act(c,u,'delete','categories',int(P[1]),old=r);c.commit();return s.out(200,{'ok':True})
            raise ApiErr(405,'غير مسموح')
        if e=='vehicles':
            if m=='GET': return s.out(200,[dict(r) for r in c.execute('select v.*,(select count(*) from product_vehicles pv where pv.vehicle_id=v.id) parts from vehicles v order by make,model')])
            if m=='POST':
                mk,md=str(b.get('make','')).strip()[:40],str(b.get('model','')).strip()[:40]
                if not mk or not md: raise ApiErr(400,'اكتب الماركة والموديل')
                try: i=c.execute('insert into vehicles(make,model) values(?,?)',(mk,md)).lastrowid
                except sqlite3.IntegrityError: raise ApiErr(409,'المركبة دي موجودة')
                c.commit();return s.out(201,{'ok':True,'id':i})
            if m=='DELETE': c.execute('delete from product_vehicles where vehicle_id=?',(P[1],));c.execute('delete from vehicles where id=?',(P[1],));c.commit();return s.out(200,{'ok':True})
            raise ApiErr(405,'غير مسموح')
        if e=='product_vehicles':
            if m=='GET': return s.out(200,[dict(r) for r in c.execute('select product_id,vehicle_id,year_from,year_to from product_vehicles')])
            if m=='PUT':
                p=rowd(c,'products',P[1])
                if not p or not p['is_active']: raise ApiErr(404,'القطعة غير موجودة')
                fits=b.get('fits')
                if fits is None: fits=[{'vehicle_id':x} for x in (b.get('vehicle_ids') or [])]
                if not isinstance(fits,list): raise ApiErr(400,'بيانات التوافق غير صحيحة')
                new={}
                for f in fits:
                    if not isinstance(f,dict): raise ApiErr(400,'بيانات التوافق غير صحيحة')
                    vid=safe_int(f.get('vehicle_id'))
                    if not c.execute('select 1 from vehicles where id=?',(vid,)).fetchone(): raise ApiErr(400,'مركبة غير موجودة')
                    new[vid]=years_ok(f.get('year_from'),f.get('year_to'))
                old={r[0]:(r[1],r[2]) for r in c.execute('select vehicle_id,year_from,year_to from product_vehicles where product_id=?',(p['id'],))}
                c.execute('delete from product_vehicles where product_id=?',(p['id'],))
                c.executemany('insert into product_vehicles values(?,?,?,?)',[(p['id'],v,a,z) for v,(a,z) in new.items()])
                if old!=new: log_act(c,u,'update','product_vehicles',p['id'],summary=f"حدّد توافق صنف «{p['n']}» مع {len(new)} مركبة",undone=1)
                c.commit();return s.out(200,{'ok':True})
            raise ApiErr(405,'غير مسموح')
        if e=='invoices':
            if m=='GET': return s.out(200,invoice_detail(c,P[1]) if len(P)==2 else [dict(r) for r in c.execute("select id,no,cust,date,total,coalesce(status,'active') status,coalesce(user_name,'') user_name from invoices order by id desc")])
            if m=='POST' and len(P)==3 and P[2]=='cancel':
                if not mgr: raise ApiErr(403,'المدير بس هو اللي يلغي الفواتير')
                r=c.execute('select * from invoices where id=?',(P[1],)).fetchone()
                if not r: raise ApiErr(404,'الفاتورة غير موجودة')
                if (r['status'] or 'active')=='cancelled': raise ApiErr(409,'الفاتورة دي ملغاة قبل كده')
                for it in c.execute('select product_id,q from invoice_items where inv_id=?',(r['id'],)).fetchall():
                    if it['product_id']: c.execute('update products set q=q+? where id=?',(it['q'],it['product_id']))
                c.execute("update invoices set status='cancelled',cancelled_at=?,cancelled_by=? where id=?",(datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),u['name'],r['id']))
                log_act(c,u,'update','invoices',r['id'],summary=f"ألغى الفاتورة {r['no']} ورجّع الكميات للمخزون",undone=1);c.commit();return s.out(200,{'ok':True})
            if m=='POST': return s.invoice(c,b,u)
            raise ApiErr(405,'غير مسموح')
        if e not in ENT: raise ApiErr(404,'غير موجود')
        cols=ENT[e]
        if m=='GET':
            if e!='products': return s.out(200,[dict(r) for r in c.execute(f'select * from {e} order by id')])
            rows=[dict(r) for r in c.execute('select * from products where is_active=1 order by n collate nocase')]
            words=norm(s.qs.get('q','')).split();cat=norm(s.qs.get('category',''))
            rows=[r for r in rows if all(w in norm(str(r['n'])+' '+str(r['code'])) for w in words) and (not cat or norm(r['c'])==cat)]
            bq=s.qs.get('barcode','').strip()
            if bq: rows=[r for r in rows if r.get('barcode')==bq or str(r['code']).lower()==bq.lower()]
            for r in rows:
                r['low']=r['q']<=r['min']
                if not mgr: r.pop('cost',None)
            return s.out(200,rows)
        if m in('POST','PUT'):
            if e=='products':
                if m=='PUT' and not rowd(c,'products',P[1]): raise ApiErr(404,'القطعة غير موجودة')
                validate_product(c,b,int(P[1]) if m=='PUT' else None)
                if m=='PUT' and not b['barcode']: b['barcode']=(rowd(c,'products',P[1]) or {}).get('barcode') or ean13(P[1])
            validate_party(e,b)
            try: v=[(float(b[k]) if k in NUM else str(b[k])[:200]) for k in cols]
            except Exception: raise ApiErr(400,'تأكد من تعبئة كل الحقول بشكل صحيح')
            q=','.join(f'"{k}"' for k in cols)
            if m=='POST':
                i=c.execute(f'insert into {e}({q}) values({",".join("?"*len(cols))})',v).lastrowid
                if e=='products' and not b['barcode']: c.execute('update products set barcode=? where id=?',(ean13(i),i))
                log_act(c,u,'create',e,i,new=rowd(c,e,i));c.commit();return s.out(200,{'ok':True,'id':i})
            old=rowd(c,e,P[1]);c.execute(f'update {e} set '+','.join(f'"{k}"=?' for k in cols)+' where id=?',v+[P[1]]);new=rowd(c,e,P[1])
            if old and old!=new: log_act(c,u,'update',e,int(P[1]),old,new)
            c.commit();return s.out(200,{'ok':True})
        if m=='DELETE':
            old=rowd(c,e,P[1])
            if e=='products': c.execute('update products set is_active=0 where id=?',(P[1],))
            else: c.execute(f'delete from {e} where id=?',(P[1],))
            if old: log_act(c,u,'delete',e,int(P[1]),old)
            c.commit();return s.out(200,{'ok':True})
    def invoice(s,c,b,u):
        items=b.get('items') or [];disc=0.0
        try: disc=max(0.0,float(b.get('disc') or 0))
        except (TypeError,ValueError): raise ApiErr(400,'الخصم لازم يكون رقم')
        if not items: raise ApiErr(400,'أضف صنفًا واحدًا على الأقل')
        c.execute('begin immediate');sub=0;rows=[];want={}
        for it in items:
            p=c.execute('select * from products where n=? and is_active=1',(it.get('n'),)).fetchone();q=safe_int(it.get('q'))
            if not p or q<1: raise ApiErr(400,'صنف غير صحيح')
            want[p['id']]=want.get(p['id'],0)+q
            if p['q']<want[p['id']]: raise ApiErr(400,f"المتاح من {p['n']} هو {int(p['q'])} فقط")
            sub+=q*p['price'];rows.append((p['id'],p['n'],q,p['price'],p['cost'] or 0))
        if disc>sub: raise ApiErr(400,'الخصم أكبر من إجمالي الفاتورة')
        total=sub-disc+round((sub-disc)*0.14);cust=str(b.get('cust','')).strip()[:100] or 'عميل نقدي'
        i=c.execute("insert into invoices(no,cust,date,total,disc,status,user_id,user_name) values('',?,?,?,?,'active',?,?)",(cust,datetime.date.today().isoformat(),total,disc,u['id'],u['name'])).lastrowid;no='SI-%04d'%i
        c.execute('update invoices set no=? where id=?',(no,i))
        for pid,n,q,pr,cst in rows:
            c.execute('insert into invoice_items(inv_id,n,q,price,product_id,cost) values(?,?,?,?,?,?)',(i,n,q,pr,pid,cst));c.execute('update products set q=q-? where id=?',(q,pid))
        log_act(c,u,'create','invoices',i,summary=f'سجّل فاتورة بيع {no} بقيمة {fv(total)} ج.م',undone=1)
        c.commit();s.out(201,{'id':i,'no':no,'total':total})
if __name__=='__main__':
    if '--check-publish' in sys.argv[1:]:
        if admin_needs_password_setup():
            print('لازم تحدد كلمة مرور للمدير الأول، قبل ما تفتح البرنامج على الإنترنت.')
            print('افتح البرنامج محليًا (run.bat)، سجّل دخول كمدير، وغيّر كلمة المرور من اسمك اللي فوق، وبعدين شغّل run-global-server.bat تاني.')
            sys.exit(1)
        sys.exit(0)
    init();start_backups();port=int(os.environ.get('PORT',8000));host=os.environ.get('LS_HOST','0.0.0.0')
    print(f'Loader Store running on http://{lan_ip() if host=="0.0.0.0" else host}:{port} (Ctrl+C to stop)')
    ThreadingHTTPServer((host,port),H).serve_forever()
