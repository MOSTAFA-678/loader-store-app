"""Loader Store licensing (stdlib only): Ed25519-signed keys bound to this PC. The app holds only the PUBLIC key."""
import hashlib,base64,json,os,sys,uuid,datetime
PUBKEY='3aa70f429b5cdecae692ac3c627d3ed5a92002d6b442da490062ca0becf8cd8c'
b=256;q=2**255-19;L=2**252+27742317777372353535851937790883648493
def _H(m): return hashlib.sha512(m).digest()
def _inv(x): return pow(x,q-2,q)
d=-121665*_inv(121666)%q;I=pow(2,(q-1)//4,q)
def _xrec(y):
    xx=(y*y-1)*_inv(d*y*y+1);x=pow(xx,(q+3)//8,q)
    if (x*x-xx)%q: x=(x*I)%q
    return q-x if x%2 else x
By=4*_inv(5);B=(_xrec(By)%q,By%q)
def _add(P,Q):
    x1,y1=P;x2,y2=Q;t=d*x1*x2*y1*y2;return ((x1*y2+x2*y1)*_inv(1+t)%q,(y1*y2+x1*x2)*_inv(1-t)%q)
def _mul(P,e):
    R=(0,1)
    while e:
        if e&1: R=_add(R,P)
        P=_add(P,P);e>>=1
    return R
def _enc(P): x,y=P;return (y|((x&1)<<255)).to_bytes(32,'little')
def _dec(s):
    y=int.from_bytes(s,'little')&((1<<255)-1);x=_xrec(y)
    if x&1!=(s[31]>>7): x=q-x
    if (-x*x+y*y-1-d*x*x*y*y)%q: raise ValueError('bad point')
    return (x,y)
def _a(h): return 2**(b-2)+sum(2**i*((h[i//8]>>(i%8))&1) for i in range(3,b-2))
def _Hint(m): return int.from_bytes(_H(m),'little')
def publickey(sk): return _enc(_mul(B,_a(_H(sk))))
def sign(m,sk):
    h=_H(sk);pk=publickey(sk);r=_Hint(h[32:]+m);R=_enc(_mul(B,r));return R+((r+_Hint(R+pk+m)*_a(h))%L).to_bytes(32,'little')
def verify(sig,m,pk):
    try:
        if len(sig)!=64 or len(pk)!=32: return False
        R=_dec(sig[:32]);A=_dec(pk);S=int.from_bytes(sig[32:],'little')
        return S<L and _mul(B,S)==_add(R,_mul(A,_Hint(_enc(R)+pk+m)))
    except Exception: return False
def _raw_id():
    try:
        if sys.platform=='win32':
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\Microsoft\Cryptography',0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as k: return winreg.QueryValueEx(k,'MachineGuid')[0]
        for p in ('/etc/machine-id','/var/lib/dbus/machine-id'):
            if os.path.exists(p): return open(p).read().strip()
    except Exception: pass
    return f'{uuid.getnode():012x}'
_MID=[None]
def machine_id():
    if not _MID[0]:
        h=hashlib.sha256(('LoaderStore-v1|'+_raw_id()).encode()).hexdigest()[:12].upper();_MID[0]='-'.join(h[i:i+4] for i in (0,4,8))
    return _MID[0]
_b64=lambda x:base64.urlsafe_b64encode(x).rstrip(b'=').decode()
_unb64=lambda s:base64.urlsafe_b64decode(s+'='*(-len(s)%4))
def make_key(sk,name,mid,expiry='0'):
    p=json.dumps({'v':1,'n':name,'m':mid,'e':expiry},ensure_ascii=False,separators=(',',':')).encode();return 'LS1.'+_b64(p)+'.'+_b64(sign(p,sk))
_CACHE={}
# حماية من رجوع تاريخ الجهاز: الملف ده بيسجّل أكبر تاريخ شافه البرنامج.
# البرنامج بيحدده (جنب ملف الترخيص)؛ لو None يبقى الحماية مقفولة.
STATE_PATH=None
_SEEN={}
def _seen(path):
    if path in _SEEN: return _SEEN[path]
    d=None
    try:
        with open(path,encoding='utf-8') as f: v=f.read().strip()
        d=datetime.date.fromisoformat(v) if v else None
    except (OSError,ValueError): d=None
    _SEEN[path]=d;return d
def _seen_save(path,d):
    try:
        os.makedirs(os.path.dirname(path) or '.',exist_ok=True)
        with open(path,'w',encoding='utf-8') as f: f.write(d.isoformat())
        _SEEN[path]=d
    except OSError: pass
def highest_seen(today):
    """أكبر تاريخ شافه البرنامج على الجهاز ده (وبيسجّل النهارده لو أحدث)."""
    if not STATE_PATH: return today
    seen=_seen(STATE_PATH)
    if seen is None or today>seen: _seen_save(STATE_PATH,today);return today
    return seen
def check_key(key,mid=None,today=None):
    key=''.join(str(key or '').split());mid=mid or machine_id();today=today or datetime.date.today()
    seen=highest_seen(today);ck=(key,mid,seen,PUBKEY,STATE_PATH)
    if ck in _CACHE: return dict(_CACHE[ck])
    r=_check(key,mid,seen)
    if not r['ok'] and seen>today and 'انتهى' in r['reason']: r['reason']+=' (تاريخ الجهاز رجع لورا)'
    _CACHE[ck]=r;return dict(r)
def _check(key,mid,today):
    bad=lambda why:{'ok':False,'reason':why,'name':'','expires':None,'days_left':None}
    try:
        tag,p,sg=key.split('.');assert tag=='LS1';payload=_unb64(p);sig=_unb64(sg)
    except Exception: return bad('مفتاح التفعيل غير صحيح')
    if PUBKEY.startswith('__') or not verify(sig,payload,bytes.fromhex(PUBKEY)): return bad('مفتاح التفعيل غير صحيح')
    try: d_=json.loads(payload.decode())
    except Exception: return bad('مفتاح التفعيل غير صحيح')
    if d_.get('m')!=mid: return bad('المفتاح ده لجهاز تاني')
    exp=d_.get('e','0');left=None
    if exp!='0':
        try: left=(datetime.date.fromisoformat(exp)-today).days
        except ValueError: return bad('مفتاح التفعيل غير صحيح')
        if left<0: return bad('انتهى الترخيص بتاريخ '+exp)
    return {'ok':True,'reason':'','name':d_.get('n',''),'expires':None if exp=='0' else exp,'days_left':left}
