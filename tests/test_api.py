"""Loader Store API tests (stdlib only). Run from the project folder:  python -m unittest discover -s tests -v"""
import os,sys,json,time,sqlite3,tempfile,threading,unittest,http.client,urllib.parse,shutil
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..'))
os.environ['LS_BACKUP']='0';os.environ['LS_LICENSE']='off';os.environ['LS_DB']=os.path.join(tempfile.gettempdir(),'ls_import_probe.db')
import server
q=urllib.parse.quote
class Client:
    def __init__(s,port): s.port=port;s.ck=None
    def call(s,m,p,b=None,hd=None):
        c=http.client.HTTPConnection('127.0.0.1',s.port);H={'Content-Type':'application/json'}
        if s.ck: H['Cookie']=s.ck
        if hd: H.update(hd)
        c.request(m,p,json.dumps(b) if b is not None else None,H);r=c.getresponse();raw=r.read();sc=r.getheader('Set-Cookie') or ''
        if sc.startswith('sid=') and 'Max-Age=0' not in sc: s.ck=sc.split(';')[0]
        try: d=json.loads(raw)
        except Exception: d=raw
        s.last_cookie=sc;return r.status,d
    def login(s,email,pw,role,**kw): return s.call('POST','/api/login',dict(email=email,**{'pass':pw},role=role,**kw))
class Base(unittest.TestCase):
    DEMO='0'
    PW='Test#Pass1'   # الحسابات التجريبية بقت إلزامي تغيّر كلمة مرورها أول تشغيل، فالاختبارات بتبدأ بعد الخطوة دي
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.mkdtemp();server.DBP=os.path.join(cls.tmp,'loader.db');os.environ['LS_DEMO']=cls.DEMO
        server.FAILS.clear();server.init()
        db=sqlite3.connect(server.DBP);db.execute('update users set pass=?,must_change=0',(server.hp(cls.PW),));db.commit();db.close()
        cls.httpd=server.ThreadingHTTPServer(('127.0.0.1',0),server.H);cls.port=cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.httpd.shutdown();shutil.rmtree(cls.tmp,ignore_errors=True)
    def setUp(self): server.FAILS.clear()
    def admin(self):
        c=Client(self.port);s,d=c.login('admin@loader.com',self.PW,'manager');self.assertEqual(s,200,d);return c
    def staff(self):
        c=Client(self.port);s,d=c.login('staff@loader.com',self.PW,'employee');self.assertEqual(s,200,d);return c
    def db(self): return sqlite3.connect(server.DBP)
    def product(self,c,name,code,q=10,cost=50,price=80,**kw):
        s,d=c.call('POST','/api/products',dict(code=code,n=name,c='فلاتر',q=q,min=1,cost=cost,price=price,**kw));self.assertEqual(s,200,d);return d['id']
    def get_product(self,c,pid):
        return [x for x in c.call('GET','/api/products')[1] if x['id']==pid][0]
class TestBarcode(unittest.TestCase):
    def test_ean13_check_digit(self):
        for i in (1,7,12345,999999999):
            b=server.ean13(i);self.assertEqual(len(b),13);d=[int(x) for x in b];self.assertEqual((10-sum(x*(3 if k%2 else 1) for k,x in enumerate(d[:12]))%10)%10,d[12])
    def test_charset(self):
        self.assertTrue(server.bc_ok('AB-123'));self.assertFalse(server.bc_ok('عربي'));self.assertFalse(server.bc_ok('a b'));self.assertFalse(server.bc_ok('x'*41))
class TestAuth(Base):
    def test_login_and_weak_flag(self):
        c=Client(self.port);s,d=c.login('admin@loader.com',self.PW,'manager');self.assertEqual((s,d['weak']),(200,False))
    def test_wrong_role_and_password(self):
        self.assertEqual(Client(self.port).login('admin@loader.com','bad','manager')[0],401)
        self.assertEqual(Client(self.port).login('admin@loader.com',self.PW,'employee')[0],403)
    def test_lockout_after_5_failures(self):
        c=Client(self.port)
        for _ in range(5): c.login('lock@x.com','bad','manager')
        self.assertEqual(c.login('lock@x.com','bad','manager')[0],429)
    def test_secure_cookie_and_remember(self):
        c=Client(self.port);c.login('staff@loader.com',self.PW,'employee',remember=True,)
        self.assertIn('Max-Age=2592000',c.last_cookie)
        c2=Client(self.port);c2.call('POST','/api/login',dict(email='staff@loader.com',**{'pass':self.PW},role='employee'),hd={'X-Forwarded-Proto':'https'});self.assertIn('Secure',c2.last_cookie);self.assertIn('Max-Age=28800',c2.last_cookie)
    def test_session_expiry(self):
        c=self.staff();self.assertEqual(c.call('GET','/api/products')[0],200)
        db=self.db();db.execute('update sessions set ts=ts-?',(9*3600,));db.commit();db.close()
        self.assertEqual(c.call('GET','/api/products')[0],401)
    def test_remembered_session_survives_8h(self):
        c=Client(self.port);c.login('staff@loader.com',self.PW,'employee',remember=True)
        db=self.db();db.execute('update sessions set ts=ts-?',(9*3600,));db.commit();db.close()
        self.assertEqual(c.call('GET','/api/products')[0],200)
    def test_employee_cannot_see_cost_or_manager_pages(self):
        c=self.staff();self.assertFalse(any('cost' in p for p in c.call('GET','/api/products')[1]))
        for path in ('/api/activity','/api/stats','/api/reports/sales?from=2026-01-01&to=2026-01-02','/api/purchases','/api/backups','/api/analysis'):
            self.assertEqual(c.call('GET',path)[0],403,path)
        self.assertEqual(c.call('POST','/api/products/import',{'rows':[]})[0],403)
        self.assertEqual(c.call('POST','/api/reset_data',{'confirm':'امسح'})[0],403)
class TestRecovery(Base):
    def test_recovery_code(self):
        a=self.admin();code=a.call('POST','/api/recovery')[1]['code'];self.assertRegex(code,r'^[A-Z0-9]{4}(-[A-Z0-9]{4}){2}$')
        c=Client(self.port);self.assertEqual(c.call('POST','/api/forgot',dict(email='admin@loader.com',code='WRONG-CODE-XXXX',new='NewPass#77'))[0],400)
        self.assertEqual(c.call('POST','/api/forgot',dict(email='admin@loader.com',code=code,new='123456'))[0],400)
        self.assertEqual(c.call('POST','/api/forgot',dict(email='admin@loader.com',code=code,new='NewPass#77'))[0],200)
        self.assertEqual(Client(self.port).login('admin@loader.com','NewPass#77','manager')[0],200)
        self.assertEqual(c.call('POST','/api/forgot',dict(email='admin@loader.com',code=code,new='Another#88'))[0],400)  # single use
class TestUserAdmin(Base):
    def test_reset_password_and_disable(self):
        a=self.admin();users=a.call('GET','/api/users')[1];sid=[u for u in users if u['email']=='staff@loader.com'][0]['id']
        s,d=a.call('POST',f'/api/users/{sid}/reset_password');self.assertEqual(s,200);temp=d['temp'];self.assertEqual(len(temp),8)
        c=Client(self.port);s,d=c.login('staff@loader.com',temp,'employee');self.assertEqual((s,d['weak']),(200,True))
        self.assertEqual(c.call('POST','/api/password',{'old':temp,'new':'Staff#Pass1'})[0],200)
        c2=Client(self.port);self.assertEqual(c2.login('staff@loader.com','Staff#Pass1','employee')[1]['weak'],False)
        self.assertEqual(a.call('POST',f'/api/users/{sid}/toggle')[1]['st'],'disabled');self.assertEqual(Client(self.port).login('staff@loader.com','Staff#Pass1','employee')[0],403)
        self.assertEqual(c2.call('GET','/api/products')[0],401)
        a.call('POST',f'/api/users/{sid}/toggle');self.assertEqual(Client(self.port).login('staff@loader.com','Staff#Pass1','employee')[0],200)
        me=[u for u in users if u['email']=='admin@loader.com'][0]['id'];self.assertEqual(a.call('POST',f'/api/users/{me}/toggle')[0],400)
class TestProducts(Base):
    def test_validation(self):
        a=self.admin()
        for body in (dict(code='T1',n='x',c='فلاتر',q=-1,min=1,cost=1,price=2),dict(code='T1',n='x',c='فلاتر',q=1.5,min=1,cost=1,price=2),dict(code='T1',n='x',c='مفيش',q=1,min=1,cost=1,price=2),dict(code='',n='x',c='فلاتر',q=1,min=1,cost=1,price=2)):
            self.assertEqual(a.call('POST','/api/products',body)[0],400,body)
        self.assertEqual(a.call('POST','/api/products',dict(code='fl-1001',n='x',c='فلاتر',q=1,min=1,cost=1,price=2))[0],409)
    def test_auto_barcode_and_lookup(self):
        a=self.admin();pid=self.product(a,'قطعة باركود','BC-1');p=self.get_product(a,pid);self.assertEqual(p['barcode'],server.ean13(pid))
        s,d=a.call('GET','/api/products?barcode='+p['barcode']);self.assertEqual([x['id'] for x in d],[pid])
        s,d=a.call('GET','/api/products?barcode=bc-1');self.assertEqual([x['id'] for x in d],[pid])   # code also matches (case-insensitive)
    def test_manual_barcode_unique_and_kept_on_update(self):
        a=self.admin();p1=self.product(a,'أ','BC-2',barcode='MY-CODE-1');self.assertEqual(self.get_product(a,p1)['barcode'],'MY-CODE-1')
        self.assertEqual(a.call('POST','/api/products',dict(code='BC-3',n='ب',c='فلاتر',q=1,min=1,cost=1,price=2,barcode='MY-CODE-1'))[0],409)
        self.assertEqual(a.call('POST','/api/products',dict(code='BC-4',n='ج',c='فلاتر',q=1,min=1,cost=1,price=2,barcode='باركود'))[0],400)
        body=dict(code='BC-2',n='أ',c='فلاتر',q=5,min=1,cost=1,price=2,barcode='');self.assertEqual(a.call('PUT',f'/api/products/{p1}',body)[0],200);self.assertEqual(self.get_product(a,p1)['barcode'],'MY-CODE-1')
    def test_soft_delete_and_undo(self):
        a=self.admin();pid=self.product(a,'للحذف','DEL-1');self.assertEqual(a.call('DELETE',f'/api/products/{pid}')[0],200)
        self.assertFalse([x for x in a.call('GET','/api/products')[1] if x['id']==pid])
        act=a.call('GET','/api/activity')[1][0];self.assertTrue(act['can_undo']);self.assertEqual(a.call('POST',f"/api/activity/{act['id']}/undo")[0],200);self.assertTrue(self.get_product(a,pid))
    def test_undo_update_restores_value(self):
        a=self.admin();pid=self.product(a,'للتعديل','UPD-1',price=80);p=self.get_product(a,pid);p['price']=99
        self.assertEqual(a.call('PUT',f'/api/products/{pid}',p)[0],200);act=a.call('GET','/api/activity')[1][0];self.assertEqual(a.call('POST',f"/api/activity/{act['id']}/undo")[0],200);self.assertEqual(self.get_product(a,pid)['price'],80)
    def test_import_preview_and_commit(self):
        a=self.admin();rows=[dict(code='IM-1',n='استيراد 1',c='تصنيف جديد',q=5,min=1,cost=10,price=20),dict(code='IM-2',n='استيراد 2',c='فلاتر',q='x',min=1,cost=10,price=20),dict(code='IM-1',n='مكرر',c='فلاتر',q=1,min=1,cost=1,price=2),dict(code='fl-1001',n='موجود',c='فلاتر',q=1,min=1,cost=1,price=2),dict(code='IM-3',n='بباركود',c='فلاتر',q=2,min='',cost=3,price=4,barcode='IMP-BC-3')]
        s,d=a.call('POST','/api/products/import',dict(rows=rows,commit=False));self.assertEqual((s,d['valid'],d['created']),(200,2,0));self.assertEqual([e['row'] for e in d['errors']],[2,3,4])
        self.assertFalse([x for x in a.call('GET','/api/products')[1] if x['code']=='IM-1'])
        s,d=a.call('POST','/api/products/import',dict(rows=rows,commit=True));self.assertEqual(d['created'],2);self.assertEqual(d['new_categories'],['تصنيف جديد'])
        ps={x['code']:x for x in a.call('GET','/api/products')[1]};self.assertEqual(ps['IM-3']['barcode'],'IMP-BC-3');self.assertTrue(len(ps['IM-1']['barcode'])==13)
        self.assertIn('تصنيف جديد',[c['name'] for c in a.call('GET','/api/categories')[1]])
        self.assertEqual(a.call('POST','/api/products/import',dict(rows=[]))[0],400)
class TestSales(Base):
    def test_invoice_stores_cost_user_and_deducts_stock(self):
        a=self.admin();pid=self.product(a,'للبيع','SL-1',q=10,cost=40,price=100)
        s,d=a.call('POST','/api/invoices',dict(cust='عميل',items=[{'n':'للبيع','q':3}],disc=10));self.assertEqual(s,201)
        self.assertEqual(self.get_product(a,pid)['q'],7);det=a.call('GET',f"/api/invoices/{d['id']}")[1]
        self.assertEqual((det['status'],det['user_name'],det['subtotal'],det['total']),('active','مدير النظام',300,(300-10)+round(290*.14)))
        db=self.db();row=db.execute('select product_id,cost from invoice_items where inv_id=?',(d['id'],)).fetchone();db.close();self.assertEqual(row,(pid,40.0))
    def test_overselling_and_bad_discount(self):
        a=self.admin();self.product(a,'قليل','SL-2',q=2)
        self.assertEqual(a.call('POST','/api/invoices',dict(items=[{'n':'قليل','q':3}]))[0],400)
        self.assertEqual(a.call('POST','/api/invoices',dict(items=[{'n':'قليل','q':1}],disc=9999))[0],400)
        self.assertEqual(a.call('POST','/api/invoices',dict(items=[{'n':'قليل','q':1}],disc='x'))[0],400)
    def test_cancel_invoice_restores_stock(self):
        a=self.admin();pid=self.product(a,'للإلغاء','SL-3',q=10);d=a.call('POST','/api/invoices',dict(items=[{'n':'للإلغاء','q':4}]))[1];self.assertEqual(self.get_product(a,pid)['q'],6)
        self.assertEqual(self.staff().call('POST',f"/api/invoices/{d['id']}/cancel")[0],403)
        self.assertEqual(a.call('POST',f"/api/invoices/{d['id']}/cancel")[0],200);self.assertEqual(self.get_product(a,pid)['q'],10)
        self.assertEqual(a.call('POST',f"/api/invoices/{d['id']}/cancel")[0],409)
        self.assertEqual(a.call('GET','/api/invoices')[1][0]['status'],'cancelled')
    def test_employee_can_sell(self):
        a=self.admin();self.product(a,'للموظف','SL-4',q=5);st=self.staff();s,d=st.call('POST','/api/invoices',dict(items=[{'n':'للموظف','q':1}]));self.assertEqual(s,201)
        self.assertEqual(a.call('GET',f"/api/invoices/{d['id']}")[1]['user_name'],'سارة - موظفة')
class TestPurchases(Base):
    def make(self,a,pid,q,cost,receive=False,sup='مورد'):
        s,d=a.call('POST','/api/purchases',dict(sup=sup,items=[{'product_id':pid,'q':q,'cost':cost}],receive=receive));self.assertEqual(s,201,d);return d['id']
    def test_pending_then_receive_updates_stock_and_average_cost(self):
        a=self.admin();pid=self.product(a,'للشراء','PU-1',q=10,cost=100);po=self.make(a,pid,10,200)
        self.assertEqual(self.get_product(a,pid)['q'],10)   # pending: no stock change
        self.assertEqual(a.call('POST',f'/api/purchases/{po}/receive')[0],200);p=self.get_product(a,pid);self.assertEqual((p['q'],p['cost']),(20,150.0))
        self.assertEqual(a.call('POST',f'/api/purchases/{po}/receive')[0],409)
    def test_receive_on_create(self):
        a=self.admin();pid=self.product(a,'استلام فوري','PU-2',q=0,cost=0);self.make(a,pid,5,30,receive=True);p=self.get_product(a,pid);self.assertEqual((p['q'],p['cost']),(5,30.0))
    def test_cancel_received_removes_stock_and_blocks_when_sold(self):
        a=self.admin();pid=self.product(a,'إلغاء شراء','PU-3',q=0,cost=0);po=self.make(a,pid,5,10,receive=True)
        a.call('POST','/api/invoices',dict(items=[{'n':'إلغاء شراء','q':3}]))
        self.assertEqual(a.call('POST',f'/api/purchases/{po}/cancel')[0],409)
        po2=self.make(a,pid,4,10,receive=True);self.assertEqual(a.call('POST',f'/api/purchases/{po2}/cancel')[0],200);self.assertEqual(self.get_product(a,pid)['q'],2)
        self.assertEqual(a.call('POST',f'/api/purchases/{po2}/cancel')[0],409);self.assertEqual(a.call('POST',f'/api/purchases/{po2}/receive')[0],409)
    def test_validation_and_guards(self):
        a=self.admin();pid=self.product(a,'تحقق','PU-4')
        for body in (dict(sup='',items=[{'product_id':pid,'q':1,'cost':1}]),dict(sup='م',items=[]),dict(sup='م',items=[{'product_id':pid,'q':0,'cost':1}]),dict(sup='م',items=[{'product_id':pid,'q':1,'cost':-1}]),dict(sup='م',items=[{'product_id':9999,'q':1,'cost':1}]),dict(sup='م',date='2026-13-40',items=[{'product_id':pid,'q':1,'cost':1}])):
            self.assertEqual(a.call('POST','/api/purchases',body)[0],400,body)
        po=self.make(a,pid,1,1);det=a.call('GET',f'/api/purchases/{po}')[1];self.assertEqual(len(det['items']),1)
        self.assertEqual(a.call('DELETE',f'/api/purchases/{po}')[0],409)
        self.assertTrue([r for r in a.call('GET','/api/purchases')[1] if r['id']==po][0]['lines']==1)
class TestReports(Base):
    def test_sales_report_profit_and_cancelled(self):
        a=self.admin();t=server.today();b0=a.call('GET',f'/api/reports/sales?from={t}&to={t}')[1];self.product(a,'تقرير','RP-1',q=20,cost=40,price=100)
        i1=a.call('POST','/api/invoices',dict(items=[{'n':'تقرير','q':2}]))[1]['id'];i2=a.call('POST','/api/invoices',dict(items=[{'n':'تقرير','q':1}]))[1]['id']
        a.call('POST',f'/api/invoices/{i2}/cancel');s,d=a.call('GET',f'/api/reports/sales?from={t}&to={t}');self.assertEqual(s,200)
        tot,t0=d['totals'],b0['totals'];self.assertEqual((tot['count']-t0['count'],tot['net']-t0['net'],tot['cost']-t0['cost'],tot['profit']-t0['profit'],d['cancelled']-b0['cancelled']),(1,200,80.0,120.0,1))
        self.assertIn('مدير النظام',[e['name'] for e in d['by_employee']]);self.assertEqual(len(d['by_day']),1);self.assertEqual(len(d['invoices'])-len(b0['invoices']),2)
    def test_dates_validation_and_stats(self):
        a=self.admin()
        for q in ('from=bad&to=2026-01-01','from=2026-02-01&to=2026-01-01','from=2020-01-01&to=2026-01-01','from=2026-02-30&to=2026-03-01'): self.assertEqual(a.call('GET','/api/reports/sales?'+q)[0],400,q)
        s,d=a.call('GET','/api/stats?days=7');self.assertEqual((s,len(d['by_day'])),(200,7))
    def test_analysis(self):
        a=self.admin();self.product(a,'راكد','AN-1',q=5,cost=10);self.product(a,'متباع','AN-2',q=9,cost=10,price=50);a.call('POST','/api/invoices',dict(items=[{'n':'متباع','q':2}]))
        d=a.call('GET','/api/analysis')[1];self.assertEqual(d['counts']['A'],1);self.assertIn('راكد',[x['n'] for x in d['dead']]);self.assertNotIn('متباع',[x['n'] for x in d['dead']])
class TestBackups(Base):
    def test_manual_backup_list_and_restore(self):
        a=self.admin();pid=self.product(a,'قبل النسخة','BK-1');s,d=a.call('POST','/api/backups');self.assertEqual(s,201);name=d['name']
        self.assertIn(name,[b['name'] for b in a.call('GET','/api/backups')[1]])
        self.product(a,'بعد النسخة','BK-2');self.assertEqual(a.call('POST','/api/backups/loader-manual-20200101-000000.db/restore')[0],404);self.assertEqual(a.call('POST','/api/backups/..%2Fx.db/restore')[0],400)
        self.assertEqual(a.call('POST',f'/api/backups/{name}/restore')[0],200)
        c=self.admin();codes=[p['code'] for p in c.call('GET','/api/products')[1]];self.assertIn('BK-1',codes);self.assertNotIn('BK-2',codes)
        self.assertTrue([b for b in c.call('GET','/api/backups')[1] if b['kind']=='prerestore'])
    def test_prune_keeps_last_14(self):
        a=self.admin();d=server.backup_dir();os.makedirs(d,exist_ok=True)
        for k in range(20): open(os.path.join(d,f'loader-auto-202001{k+1:02d}-000000.db'),'wb').close()
        server.prune_backups();self.assertEqual(len([f for f in os.listdir(d) if f.startswith('loader-auto-')]),14)
class TestResetData(Base):
    def test_reset_requires_confirm_and_keeps_users(self):
        a=self.admin();self.assertEqual(a.call('POST','/api/reset_data',dict(confirm='no'))[0],400);s,d=a.call('POST','/api/reset_data',dict(confirm='امسح'));self.assertEqual(s,200);self.assertTrue(d['backup'].startswith('loader-prereset-'))
        self.assertEqual(a.call('GET','/api/products')[1],[]);self.assertEqual(a.call('GET','/api/invoices')[1],[]);self.assertEqual(self.admin().call('GET','/api/users')[0],200)
class TestDemo(Base):
    DEMO='1'
    def test_demo_loaded_with_barcodes_and_images(self):
        a=self.admin();ps=a.call('GET','/api/products')[1];self.assertGreater(len(ps),80);self.assertTrue(all(len(p['barcode'])>=8 for p in ps));self.assertEqual(len({p['barcode'] for p in ps}),len(ps))
        self.assertEqual(len(a.call('GET','/api/product_images')[1]),len(ps))
    def test_fitment_and_alerts(self):
        a=self.admin();s,d=a.call('GET','/api/fitment?make=Caterpillar&model='+q('CAT 966H')+'&year=2020');self.assertGreater(len(d),5)
        self.assertEqual(a.call('GET','/api/fitment?make=Caterpillar')[0],400);lv={x['level'] for x in a.call('GET','/api/alerts')[1]};self.assertTrue({'out','low','soon'}<=lv)
        vs=a.call('GET','/api/vehicles')[1];pid=d[0]['id'];self.assertEqual(a.call('PUT',f'/api/product_vehicles/{pid}',{'fits':[{'vehicle_id':vs[0]['id'],'year_from':2025,'year_to':2020}]})[0],400)
    def test_demo_invoices_have_cost_so_profit_is_realistic(self):
        db=self.db();bad=db.execute('select count(*) from invoice_items where product_id is null or cost is null').fetchone()[0];db.close();self.assertEqual(bad,0)
        a=self.admin();t=a.call('GET','/api/stats?days=30')[1]['totals'];self.assertGreater(t['count'],20);self.assertGreater(t['profit'],0);self.assertLess(t['profit'],t['net']*0.6)
        self.assertGreater(len(a.call('GET','/api/reports/sales?from='+server.today()[:8]+'01&to='+server.today())[1]['by_employee']),0)
    def test_activity_log_records_new_events(self):
        a=self.admin();pid=a.call('GET','/api/products')[1][0]['id'];a.call('POST','/api/purchases',dict(sup='م',items=[{'product_id':pid,'q':1,'cost':1}],receive=True))
        self.assertTrue(any('فاتورة شراء' in x['summary'] for x in a.call('GET','/api/activity')[1]))
class TestFirstRunPassword(unittest.TestCase):
    """الحسابات التجريبية مش بتشتغل غير بعد تغيير كلمة المرور الافتراضية."""
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.mkdtemp();cls.old_db=server.DBP;cls.old_demo=os.environ.get('LS_DEMO')
        server.DBP=os.path.join(cls.tmp,'loader.db');os.environ['LS_DEMO']='0'
        cls.httpd=server.ThreadingHTTPServer(('127.0.0.1',0),server.H);cls.port=cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown();server.DBP=cls.old_db
        if cls.old_demo is None: os.environ.pop('LS_DEMO',None)
        else: os.environ['LS_DEMO']=cls.old_demo
        shutil.rmtree(cls.tmp,ignore_errors=True)
    def setUp(self):
        server.FAILS.clear()
        for f in ('loader.db','loader.db-wal','loader.db-shm'):
            try: os.remove(os.path.join(self.tmp,f))
            except OSError: pass
        server.init()
    def test_seeded_accounts_must_change(self):
        db=sqlite3.connect(server.DBP);rows=dict(db.execute('select email,must_change from users').fetchall());db.close()
        self.assertEqual(rows,{'admin@loader.com':1,'staff@loader.com':1})
    def test_api_blocked_until_password_changed(self):
        c=Client(self.port);s,d=c.login('admin@loader.com','123456','manager');self.assertEqual((s,d['weak']),(200,True))
        self.assertEqual(c.call('GET','/api/me')[0],200)   # الاسم يظهر عادي عشان يعرف يفتح تغيير كلمة المرور
        s,d=c.call('GET','/api/products');self.assertEqual(s,403);self.assertIn('كلمة المرور',d['error'])
        self.assertEqual(c.call('POST','/api/products',dict(code='X1',n='x',c='فلاتر',q=1,min=1,cost=1,price=2))[0],403)
        self.assertEqual(c.call('POST','/api/password',{'old':'123456','new':'123456'})[0],400)
        self.assertEqual(c.call('POST','/api/password',{'old':'wrong','new':'Admin#Pass1'})[0],400)
        self.assertEqual(c.call('POST','/api/password',{'old':'123456','new':'Admin#Pass1'})[0],200)
        self.assertEqual(c.call('GET','/api/products')[0],200)   # بعد التغيير بقى شغال
        c2=Client(self.port);s,d=c2.login('admin@loader.com','Admin#Pass1','manager');self.assertEqual((s,d['weak']),(200,False))
    def test_logout_works_before_changing(self):
        c=Client(self.port);c.login('staff@loader.com','123456','employee')
        self.assertEqual(c.call('POST','/api/logout')[0],200)
        self.assertEqual(c.call('GET','/api/products')[0],401)
    def test_existing_install_on_default_password_is_flagged_on_start(self):
        db=sqlite3.connect(server.DBP);db.execute("update users set pass=?,must_change=0 where email='staff@loader.com'",(server.hp('123456'),))
        db.execute("delete from meta where k='pw_migrated'");db.commit();db.close()   # قاعدة قديمة من قبل التحديث
        server.init()   # الترحيل بيلاحظ إن الباسورد لسه افتراضي
        db=sqlite3.connect(server.DBP);mc=db.execute("select must_change from users where email='staff@loader.com'").fetchone()[0];db.close()
        self.assertEqual(mc,1)
class TestPublishGuard(unittest.TestCase):
    """run-global-server.bat مش بيفتح لينك عام طول ما كلمة مرور المدير لسه افتراضية."""
    def test_guard_follows_admin_password(self):
        tmp=tempfile.mkdtemp();old=server.DBP;old_demo=os.environ.get('LS_DEMO')
        try:
            server.DBP=os.path.join(tmp,'loader.db');os.environ['LS_DEMO']='0'
            self.assertTrue(server.admin_needs_password_setup())   # لسه مفيش قاعدة بيانات
            server.init()
            self.assertTrue(server.admin_needs_password_setup())   # الباسورد الافتراضي
            db=sqlite3.connect(server.DBP);db.execute("update users set pass=?,must_change=0 where email='admin@loader.com'",(server.hp('Admin#Pass1'),));db.commit();db.close()
            self.assertFalse(server.admin_needs_password_setup())
            db=sqlite3.connect(server.DBP);db.execute("update users set must_change=1 where email='admin@loader.com'");db.commit();db.close()
            self.assertTrue(server.admin_needs_password_setup())
        finally:
            server.DBP=old
            if old_demo is None: os.environ.pop('LS_DEMO',None)
            else: os.environ['LS_DEMO']=old_demo
            shutil.rmtree(tmp,ignore_errors=True)
    def test_works_on_a_database_from_before_the_must_change_column(self):
        tmp=tempfile.mkdtemp();old=server.DBP
        try:
            server.DBP=os.path.join(tmp,'loader.db')
            db=sqlite3.connect(server.DBP)
            db.execute('create table users(id integer primary key autoincrement,name text,email text unique,phone text,pass text,role text,st text default \'\')')
            db.execute("insert into users(name,email,pass,role) values('a','admin@loader.com',?,'مدير')",(server.hp('123456'),));db.commit();db.close()
            self.assertTrue(server.admin_needs_password_setup())
            db=sqlite3.connect(server.DBP);db.execute('update users set pass=?',(server.hp('Admin#Pass1'),));db.commit();db.close()
            self.assertFalse(server.admin_needs_password_setup())
        finally:
            server.DBP=old;shutil.rmtree(tmp,ignore_errors=True)
if __name__=='__main__': unittest.main()
