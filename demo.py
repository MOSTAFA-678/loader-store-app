"""Loader Store - demo data (stdlib only). Called once by server.init(); safe to re-run (skips what already exists)."""
import random,datetime,base64,math
VEH=[('Caterpillar','CAT 950GC',2016,2024),('Caterpillar','CAT 966H',2010,2022),('Caterpillar','CAT 966L',2018,2025),('Caterpillar','CAT 980M',2015,2025),
('Komatsu','WA320',2012,2024),('Komatsu','WA380',2015,2025),('Komatsu','WA470',2014,2025),('Volvo','L90H',2013,2024),('Volvo','L120F',2011,2022),('Volvo','L150G',2014,2024),
('SDLG','LG936L',2014,2025),('SDLG','LG938L',2015,2025),('SDLG','LG958L',2013,2025),('LiuGong','CLG835H',2014,2025),('LiuGong','CLG856H',2012,2025),('Hyundai','HL760-9',2012,2022)]
TAG={'Caterpillar':'كات','Komatsu':'كوماتسو','Volvo':'فولفو','SDLG':'إس دي إل جي','LiuGong':'ليوجونج','Hyundai':'هيونداي'}
CATS={'فلاتر':('FL',1100,[('فلتر زيت محرك',90,260,1),('فلتر هواء رئيسي',180,420,1),('فلتر هواء ثانوي',110,260,1),('فلتر وقود',120,300,1),('فلتر هيدروليك',200,520,1),('فلتر قير',260,620,1),('فلتر مياه تبريد',80,200,1),('فلتر كابينة',60,140,0)]),
'هيدروليك':('HY',2100,[('بستم رفع',2400,4200,1),('بستم دركسيون',1800,3200,1),('طلمبة هيدروليك',3800,6500,1),('خرطوم هيدروليك ضغط عالي',180,420,0),('بلف تحكم رئيسي',3500,7200,1),('طقم جوانات بستم',90,260,1),('سلندر ميل',2600,4600,1),('مبرد زيت هيدروليك',1500,3100,1)]),
'محركات':('ENG',7100,[('طقم شنبر وبستم',2800,5200,1),('طقم جوانات محرك',600,1500,1),('طلمبة مياه',900,2100,1),('مروحة تبريد',450,1100,1),('سير مروحة ودينامو',70,190,0),('طلمبة وقود',1100,2600,1),('تيربو شاحن',4200,9000,1),('رأس سلندر',3600,7800,1)]),
'فرامل':('TR',3100,[('تيل فرامل',550,1300,1),('ديسك فرامل',420,980,1),('اسطوانة فرامل',380,900,1),('طقم دبرياج',1900,3800,1),('طلمبة فرامل',700,1700,1)]),
'جرافة':('GET',5100,[('سنان جاروف',140,320,1),('قاعدة سنان',180,380,1),('سكينة جرافة',1200,2600,1),('بنز وبوسطة جاروف',250,520,1),('جلبة جاروف',90,220,0),('مسامير سكينة',40,120,0)]),
'كهرباء':('EL',4100,[('مارش 24 فولت',2600,4800,1),('دينامو شحن',2100,4200,1),('حساس حرارة',90,260,0),('لمبة ليد أمامية',120,320,0),('طقم فيوزات وريليهات',70,210,0),('بطارية 12 فولت 200 أمبير',2400,3900,0)]),
'تبريد':('RAD',9100,[('رادياتير مياه',2100,4600,1),('مبرد زيت قير',1700,3300,1),('ترموستات',90,260,1),('طقم خراطيم رادياتير',160,420,0),('غطاء رادياتير',40,120,0)])}
FIRST='أحمد محمد محمود مصطفى علي حسن حسين إبراهيم عمر خالد يوسف سيد عبدالله طارق ياسر وليد هاني كريم عماد صبحي رضا'.split()
LAST='السيد عبدالرحمن فتحي جمعة شحاتة الجمال منصور عطية زكي النجار مرسي حجازي سلامة الشرقاوي عبدالعال'.split()
COMP=['مقاولات','شركة','مؤسسة','ورشة','محاجر','معدات','مصنع']
COMP2=['النيل','الأهرام','العمران','الصحراء','الدلتا','سيناء','الفتح','النصر','الأمل','التعمير','الصعيد','البحر الأحمر','المقاولون الجدد','الشروق','المستقبل','الوادي','الريادة','السلام','الكوثر','المنصورة']
def gear(a,n=8):
    t=''.join(f"<rect x='72' y='20' width='16' height='20' rx='3' fill='#333' transform='rotate({k*360//n} 80 80)'/>" for k in range(n))
    return t+f"<circle cx='80' cy='80' r='42' fill='{a}' stroke='#333' stroke-width='4'/><circle cx='80' cy='80' r='14' fill='#fff' stroke='#333' stroke-width='4'/>"
def disc(a):
    h=''.join(f"<circle cx='{80+26*math.cos(k*math.pi/3):.1f}' cy='{80+26*math.sin(k*math.pi/3):.1f}' r='6' fill='#fff' stroke='#333' stroke-width='2'/>" for k in range(6))
    return f"<circle cx='80' cy='80' r='54' fill='{a}' stroke='#333' stroke-width='4'/><circle cx='80' cy='80' r='38' fill='none' stroke='#333' stroke-width='2'/>{h}<circle cx='80' cy='80' r='10' fill='#333'/>"
ICON={'فلاتر':lambda a:f"<rect x='56' y='24' width='48' height='12' rx='3' fill='#333'/><rect x='48' y='34' width='64' height='92' rx='10' fill='{a}' stroke='#333' stroke-width='3'/><path d='M60 46v68M72 46v68M84 46v68M96 46v68' stroke='#fff' stroke-width='3' opacity='.6'/>",
'هيدروليك':lambda a:f"<rect x='22' y='58' width='78' height='44' rx='6' fill='{a}' stroke='#333' stroke-width='3'/><rect x='100' y='72' width='42' height='16' fill='#bbb' stroke='#333' stroke-width='3'/><circle cx='22' cy='80' r='10' fill='none' stroke='#333' stroke-width='4'/><circle cx='142' cy='80' r='8' fill='none' stroke='#333' stroke-width='4'/>",
'محركات':gear,'فرامل':disc,
'جرافة':lambda a:f"<rect x='44' y='118' width='72' height='14' rx='3' fill='#333'/><polygon points='54,118 106,118 94,62 80,26 66,62' fill='{a}' stroke='#333' stroke-width='3'/>",
'كهرباء':lambda a:f"<polygon points='92,18 50,88 76,88 64,138 112,66 86,66' fill='{a}' stroke='#333' stroke-width='3'/>",
'تبريد':lambda a:"<rect x='30' y='36' width='100' height='88' rx='6' fill='%s' stroke='#333' stroke-width='3'/>"%a+''.join(f"<path d='M{x} 40v80' stroke='#fff' stroke-width='3' opacity='.6'/>" for x in range(42,130,10))+"<rect x='22' y='60' width='10' height='40' fill='#333'/><rect x='128' y='60' width='10' height='40' fill='#333'/>"}
def svg(cat,code):
    hue=sum(map(ord,code))*37%360;a=f'hsl({hue},70%,52%)';bg=f'hsl({hue},55%,92%)'
    s=f"<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160' viewBox='0 0 160 160'><rect width='160' height='160' fill='{bg}'/>{ICON.get(cat,gear)(a)}<text x='80' y='154' font-size='11' text-anchor='middle' fill='#444' font-family='monospace'>{code}</text></svg>"
    return 'data:image/svg+xml;base64,'+base64.b64encode(s.encode()).decode()
def seed(c,add_vehicle):
    R=random.Random(2026);today=datetime.date.today();ds=lambda d:(today-datetime.timedelta(days=d)).isoformat()
    vid={(mk,md):add_vehicle(c,mk,md) for mk,md,_,_ in VEH};rng={(mk,md):(a,b) for mk,md,a,b in VEH};makes=sorted({v[0] for v in VEH})
    for cat in CATS: c.execute('insert or ignore into categories(name) select ? where not exists(select 1 from categories where name=? collate nocase)',(cat,cat))
    # ---- customers & suppliers
    have={r[0] for r in c.execute('select name from customers')};ph={r[0] for r in c.execute('select phone from customers')};cust=[]
    while len(cust)<55:
        nm=f'{R.choice(FIRST)} {R.choice(LAST)}' if R.random()<.55 else f'{R.choice(COMP)} {R.choice(COMP2)}'
        p='01'+R.choice('0125')+''.join(R.choice('0123456789') for _ in range(8))
        if nm in have or p in ph: continue
        have.add(nm);ph.add(p);cust.append((nm,p,R.choice([0,0,0,0,350,800,1200,2600,5400])))
    c.executemany('insert into customers(name,phone,bal) values(?,?,?)',cust)
    sups=[('الأمل لقطع الغيار','01011110001','العاشر من رمضان','شحن سريع'),('مؤسسة النصر للمعدات','01022220002','الإسكندرية','أسعار جملة'),('الدلتا للهيدروليك','01033330003','طنطا','متخصصين هيدروليك'),('شركة الصعيد للفلاتر','01044440004','أسيوط','فلاتر أصلية'),('الشروق للكهرباء','01055550005','القاهرة - العبور','ضمان سنة')]
    for s in sups:
        if not c.execute('select 1 from suppliers where name=?',(s[0],)).fetchone(): c.execute('insert into suppliers(name,phone,addr,note) values(?,?,?,?)',s)
    # ---- products (planned first so the stock levels and the sales history agree)
    plan=[];used={r[0] for r in c.execute('select lower(code) from products')}|set();names={r[0] for r in c.execute('select n from products where is_active=1')};seq={k:v[1] for k,v in CATS.items()}
    def nextcode(cat):
        while True:
            seq[cat]+=1;cd=f'{CATS[cat][0]}-{seq[cat]}'
            if cd.lower() not in used: used.add(cd.lower());return cd
    for cat,(pfx,_,parts) in CATS.items():
        for nm,lo,hi,spec in parts:
            tgt=R.sample(makes,2) if spec else [None]
            for mk in tgt:
                name=f'{nm} {TAG[mk]}' if mk else nm
                if name in names: continue
                names.add(name);cost=int(R.uniform(lo,hi)/5)*5 or lo;price=int(cost*R.uniform(1.22,1.5)/5)*5+5
                if mk: fits=[(vid[(m,md)],max(a,min(b,R.randint(a,a+4))),None if R.random()<.5 else b) for m,md,a,b in VEH if m==mk]
                else: fits=[(vid[(m,md)],None,None) for m,md,a,b in VEH if m in R.sample(makes,3)]
                plan.append({'code':nextcode(cat),'n':name,'c':cat,'cost':cost,'price':price,'fits':fits,'sold':0,'mn':R.randint(2,12)})
    R.shuffle(plan);heavy=plan[:8];low=plan[8:14];ids=list(range(len(plan)))
    inv=[]
    for _ in range(46):
        d=int((R.random()**1.6)*28);lines={};k=R.randint(1,4)
        for _ in range(k):
            p=R.choice(heavy) if R.random()<.38 else R.choice(plan);lines[p['code']]=(p,lines.get(p['code'],(p,0))[1]+(R.randint(1,3) if p['price']>1500 else R.randint(2,8)))
        for p,q in lines.values(): p['sold']+=q
        inv.append((d,list(lines.values()),R.choice([0,0,0,50,100,150,200]) ,R.choice(cust)[0] if R.random()>.15 else 'عميل نقدي'))
    for i,p in enumerate(plan):
        p['mn']=1 if p in heavy else p['mn']
        t=R.randint(2,3) if p in heavy else (R.choice([0,0,1])*p['mn'] if p in low and i%2 else R.randint(0,p['mn']) if p in low else p['mn']+R.randint(3,40))
        p['q']=t
    for p in plan:
        pid=c.execute('insert into products(code,n,c,q,"min",cost,price) values(?,?,?,?,?,?,?)',(p['code'],p['n'],p['c'],p['q'],p['mn'],p['cost'],p['price'])).lastrowid;p['id']=pid
        c.executemany('insert or ignore into product_vehicles values(?,?,?,?)',[(pid,v,a,b) for v,a,b in p['fits']])
    # ---- invoices (stock above is the final level after these sales, so they are only recorded)
    for d,lines,disc,cu in sorted(inv,key=lambda x:-x[0]):
        sub=sum(q*p['price'] for p,q in lines);disc=min(disc,sub);total=sub-disc+round((sub-disc)*.14)
        i=c.execute("insert into invoices(no,cust,date,total,disc) values('',?,?,?,?)",(cu,ds(d),total,disc)).lastrowid
        c.execute('update invoices set no=? where id=?',('SI-%04d'%i,i))
        c.executemany('insert into invoice_items(inv_id,n,q,price) values(?,?,?,?)',[(i,p['n'],q,p['price']) for p,q in lines])
    # ---- fitments for older parts that have none, then images for every part
    old=c.execute('select id,n from products where is_active=1 and id not in(select product_id from product_vehicles)').fetchall()
    for r in old:
        mk=next((k for k,t in TAG.items() if t in r['n']),None) or R.choice(makes)
        c.executemany('insert or ignore into product_vehicles values(?,?,?,?)',[(r['id'],vid[(m,md)],None,None) for m,md,_,_ in VEH if m==mk][:3])
    for r in c.execute('select id,code,c from products where is_active=1 and id not in(select product_id from product_images)').fetchall():
        c.execute('insert into product_images(product_id,thumb,feat) values(?,?,?)',(r['id'],svg(r['c'],r['code']),'[]'))
    # ---- some purchases, payments, expenses so reports are not empty
    names=[s[0] for s in sups]+['شركة التوريدات العامة','مؤسسة قطع الغيار']
    for k in range(6): c.execute('insert into purchases(no,sup,date,total,st) values(?,?,?,?,?)',(f'PO-{102+k}',R.choice(names),ds(R.randint(1,28)),R.randrange(4000,60000,500),R.choice(['تم الاستلام','تم الاستلام','قيد الانتظار'])))
    for k in range(10): c.execute('insert into payments(no,party,type,amt,date) values(?,?,?,?,?)',(f'PAY-{201+k}',R.choice(cust)[0] if k%2==0 else R.choice(names),'قبض' if k%2==0 else 'صرف',R.randrange(500,15000,250),ds(R.randint(0,25))))
    for it,ct in [('كهرباء المحل','ثابتة'),('إنترنت وتليفون','ثابتة'),('مرتبات','ثابتة'),('نقل بضاعة','متغيرة'),('صيانة رافعة','متغيرة'),('بنزين وسولار','متغيرة'),('أدوات مكتبية','متغيرة'),('دعاية وإعلان','متغيرة')]:
        c.execute('insert into expenses(item,cat,amt,date) values(?,?,?,?)',(it,ct,R.randrange(300,9000,50),ds(R.randint(0,28))))
