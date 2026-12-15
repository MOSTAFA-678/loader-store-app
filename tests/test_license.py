"""License tests. Run: python -m unittest discover -s tests -v"""
import os,sys,datetime,tempfile,threading,shutil,unittest,json,http.client
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..'))
os.environ['LS_BACKUP']='0'
import licensing as lic,server
SK=bytes(range(32));PK=lic.publickey(SK).hex();MID='TEST-0000-0001';TODAY=datetime.date(2026,12,10)
class TestKeys(unittest.TestCase):
    def setUp(self): self.old=lic.PUBKEY;lic.PUBKEY=PK
    def tearDown(self): lic.PUBKEY=self.old
    def chk(self,key,mid=MID,today=TODAY): return lic.check_key(key,mid,today)
    def test_valid_forever_and_name(self):
        r=self.chk(lic.make_key(SK,'صاحبي أحمد',MID));self.assertEqual((r['ok'],r['name'],r['expires']),(True,'صاحبي أحمد',None))
    def test_wrong_machine_rejected(self): self.assertFalse(self.chk(lic.make_key(SK,'x','OTHER-PC-0000'))['ok'])
    def test_expiry(self):
        k=lic.make_key(SK,'x',MID,'2026-12-20');r=self.chk(k);self.assertEqual((r['ok'],r['days_left']),(True,10));self.assertTrue(self.chk(k,today=datetime.date(2026,12,20))['ok'])
        r=self.chk(k,today=datetime.date(2026,12,21));self.assertFalse(r['ok']);self.assertIn('انتهى',r['reason'])
    def test_tampered_or_foreign_key_rejected(self):
        k=lic.make_key(SK,'x',MID,'2026-12-20');tag,p,sg=k.split('.')
        forged=lic.make_key(SK,'x',MID,'0').split('.');self.assertFalse(self.chk('.'.join([tag,forged[1],sg]))['ok'])   # payload swapped, old signature
        self.assertFalse(self.chk(lic.make_key(bytes(range(1,33)),'x',MID))['ok'])                                       # signed by someone else
        for bad in ('','abc','LS1.a.b','LS2.'+p+'.'+sg): self.assertFalse(self.chk(bad)['ok'])
    def test_whitespace_in_pasted_key_is_ignored(self):
        k=lic.make_key(SK,'x',MID);self.assertTrue(self.chk(' '+k[:30]+'\n'+k[30:]+' \n')['ok'])
    def test_unconfigured_public_key_blocks(self):
        lic.PUBKEY='__PUBKEY__';self.assertFalse(self.chk(lic.make_key(SK,'x',MID))['ok'])
class TestServerEnforcement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old=(lic.PUBKEY,lic.machine_id,os.environ.get('LS_LICENSE'),server.DBP);lic.PUBKEY=PK;lic.machine_id=lambda:MID;os.environ['LS_LICENSE']='on'
        cls.tmp=tempfile.mkdtemp();server.DBP=os.path.join(cls.tmp,'loader.db');os.environ['LS_DEMO']='0';server.FAILS.clear();server.init()
        cls.h=server.ThreadingHTTPServer(('127.0.0.1',0),server.H);cls.port=cls.h.server_address[1];threading.Thread(target=cls.h.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.h.shutdown();lic.PUBKEY,lic.machine_id,env,server.DBP=cls.old
        if env is None: os.environ.pop('LS_LICENSE',None)
        else: os.environ['LS_LICENSE']=env
        shutil.rmtree(cls.tmp,ignore_errors=True)
    def call(self,m,p,b=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port);c.request(m,p,json.dumps(b) if b is not None else None,{'Content-Type':'application/json'});r=c.getresponse();return r.status,json.loads(r.read() or b'{}')
    def test_flow_locked_then_activated(self):
        server.FAILS.clear();s,d=self.call('GET','/api/license');self.assertEqual((s,d['ok'],d['machine_id']),(200,False,MID))
        self.assertEqual(self.call('POST','/api/login',{'email':'admin@loader.com','pass':'123456','role':'manager'})[0],402)
        self.assertEqual(self.call('GET','/api/products')[0],402)
        self.assertEqual(self.call('POST','/api/license',{'key':lic.make_key(SK,'x','OTHER-PC-0000')})[0],400)
        s,d=self.call('POST','/api/license',{'key':lic.make_key(SK,'صاحبي',MID,'2099-01-01')});self.assertEqual((s,d['ok'],d['name']),(200,True,'صاحبي'))
        self.assertEqual(self.call('POST','/api/login',{'email':'admin@loader.com','pass':'123456','role':'manager'})[0],200)
        self.assertTrue(os.path.exists(server.lic_path()))
        self.assertTrue(os.path.exists(server.lic_state_path()))   # بيتسجل أكبر تاريخ شافه البرنامج
    def test_dev_bypass_is_ignored_in_frozen_exe(self):
        os.environ['LS_LICENSE']='off';old=server.FROZEN;server.FROZEN=True
        try:
            os.remove(server.lic_path()) if os.path.exists(server.lic_path()) else None;self.assertFalse(server.lic_status()['ok'])
        finally: server.FROZEN=old;os.environ['LS_LICENSE']='on'
class TestClockRollback(unittest.TestCase):
    """رجوع تاريخ الجهاز لورا مبيرجّعش ترخيص منتهي."""
    def setUp(self):
        self.old=(lic.PUBKEY,lic.STATE_PATH);self.old_cache=dict(lic._CACHE);self.old_seen=dict(lic._SEEN)
        lic.PUBKEY=PK;lic._CACHE.clear();lic._SEEN.clear()
        self.tmp=tempfile.mkdtemp();lic.STATE_PATH=os.path.join(self.tmp,'license.state')
    def tearDown(self):
        lic.PUBKEY,lic.STATE_PATH=self.old
        lic._CACHE.clear();lic._CACHE.update(self.old_cache)
        lic._SEEN.clear();lic._SEEN.update(self.old_seen)
        shutil.rmtree(self.tmp,ignore_errors=True)
    def seen(self):
        with open(lic.STATE_PATH,encoding='utf-8') as f: return f.read().strip()
    def test_state_file_created_and_keeps_latest_date(self):
        k=lic.make_key(SK,'x',MID,'2026-12-20')
        self.assertFalse(os.path.exists(lic.STATE_PATH))
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,15))['ok']);self.assertEqual(self.seen(),'2026-12-15')
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,18))['ok']);self.assertEqual(self.seen(),'2026-12-18')
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,17))['ok']);self.assertEqual(self.seen(),'2026-12-18')
    def test_clock_back_does_not_revive_expired_licence(self):
        k=lic.make_key(SK,'x',MID,'2026-12-20')
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,15))['ok'])
        self.assertFalse(lic.check_key(k,MID,datetime.date(2026,12,25))['ok'])
        r=lic.check_key(k,MID,datetime.date(2026,12,16));self.assertFalse(r['ok']);self.assertIn('انتهى',r['reason'])
        self.assertEqual(self.seen(),'2026-12-25')
    def test_without_state_file_behaves_as_before(self):
        k=lic.make_key(SK,'x',MID,'2026-12-20')
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,16))['ok'])
        self.assertTrue(os.path.exists(lic.STATE_PATH))
    def test_licence_without_expiry_survives_rollback(self):
        k=lic.make_key(SK,'x',MID)
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,25))['ok'])
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,1))['ok'])
    def test_no_tracking_when_not_configured(self):
        lic.STATE_PATH=None
        k=lic.make_key(SK,'x',MID,'2026-12-20')
        self.assertTrue(lic.check_key(k,MID,datetime.date(2026,12,15))['ok'])
        self.assertFalse(lic.check_key(k,MID,datetime.date(2026,12,21))['ok'])
if __name__=='__main__': unittest.main()
