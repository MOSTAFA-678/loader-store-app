"""Loader Store licensing (stdlib only): Ed25519-signed keys bound to this PC. The app holds only the PUBLIC key."""
import hashlib,base64,json,os,sys,uuid,datetime
import functools,http.client,re,tempfile,threading,time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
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
    if x>=q or y>=q or (-x*x+y*y-1-d*x*x*y*y)%q: raise ValueError('bad point')
    return (x,y)
def _a(h): return 2**(b-2)+sum(2**i*((h[i//8]>>(i%8))&1) for i in range(3,b-2))
def _Hint(m): return int.from_bytes(_H(m),'little')
def publickey(sk): return _enc(_mul(B,_a(_H(sk))))
def sign(m,sk):
    h=_H(sk);pk=publickey(sk);r=_Hint(h[32:]+m)%L;R=_enc(_mul(B,r));return R+((r+_Hint(R+pk+m)*_a(h))%L).to_bytes(32,'little')
def verify(sig,m,pk):
    try:
        if len(sig)!=64 or len(pk)!=32: return False
        R=_dec(sig[:32]);A=_dec(pk);S=int.from_bytes(sig[32:],'little')
        return S<L and _mul(B,S)==_add(R,_mul(A,_Hint(sig[:32]+pk+m)%L))
    except Exception: return False
def _raw_id():
    try:
        if sys.platform=='win32':
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\Microsoft\Cryptography',0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as k: return winreg.QueryValueEx(k,'MachineGuid')[0]
        for p in ('/etc/machine-id','/var/lib/dbus/machine-id'):
            if os.path.exists(p):
                with open(p) as f: return f.read().strip()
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
MAX_BODY = 8192
PRODUCT = 'loader-store'
TTL = 7 * 86400
REFRESH_WINDOW = 86400
UNAVAILABLE = 'مش قادرين نأكد التفعيل مع خادم التراخيص. اتأكد من الإنترنت وجرّب تاني.'
BAD_CONFIG = 'إعدادات خادم التراخيص مش كاملة أو مش صحيحة. كلّم صاحب البرنامج.'
BAD_KEY = 'مفتاح التفعيل غير صحيح'
NEEDS_KEY = 'البرنامج محتاج تفعيل'


def bad(reason, code=400):
    return {'ok':False,'reason':reason,'name':'','expires':None,'days_left':None,'code':code}


def good(name, expires, today):
    return {'ok':True,'reason':'','name':name,'expires':expires,
            'days_left':max(0,(datetime.date.fromisoformat(expires)-today).days) if expires else None}


def normalize_key(key):
    return ''.join(key.split()) if isinstance(key,str) and len(key)<=MAX_BODY else ''


def public_bytes(hex_key):
    if not re.fullmatch(r'[0-9a-fA-F]{64}',hex_key): raise ValueError('expected 32-byte public key')
    pk=bytes.fromhex(hex_key)
    A=_dec(pk)
    if A==(0,1) or _mul(A,L)!=(0,1): raise ValueError('invalid public key')
    return pk


@functools.lru_cache(maxsize=8)
def _public_bytes(hex_key):
    return public_bytes(hex_key)


def _signed_payload(text, tag, pk, prefix=b''):
    if not isinstance(text,str) or len(text)>MAX_BODY: raise ValueError('bad envelope')
    t,p,s=text.split('.')
    if t!=tag or not all(re.fullmatch(r'[A-Za-z0-9_-]+',v) for v in (p,s)): raise ValueError('bad envelope')
    payload,sig=_unb64(p),_unb64(s)
    if not verify(sig,prefix+payload,pk): raise ValueError('bad signature')
    claims=json.loads(payload)
    if not isinstance(claims,dict) or type(claims.get('v')) is not int or claims['v']!=1: raise ValueError('bad version')
    return claims


def check_key(key,mid=None,today=None,public_key=None):
    return dict(_check(normalize_key(key),mid or machine_id(),today or datetime.date.today(),
                       PUBKEY if public_key is None else public_key))


@functools.lru_cache(maxsize=128)
def _check(key,mid,today,public_key):
    try:
        data=_signed_payload(key,'LS1',_public_bytes(public_key))
        if data.get('m')!=mid: return bad('المفتاح ده لجهاز تاني')
        name,exp=data.get('n',''),data.get('e','0')
        if not isinstance(name,str) or not isinstance(exp,str): raise ValueError('bad claims')
        if exp!='0' and datetime.date.fromisoformat(exp)<today: return bad('انتهى الترخيص بتاريخ '+exp)
        return good(name,None if exp=='0' else exp,today)
    except (ValueError,TypeError,OverflowError,RecursionError):
        return bad(BAD_KEY)


def issue_session(seed,mid,key,status,now=None):
    now=int(time.time() if now is None else now)
    end=now+TTL
    if status['expires']:
        last=datetime.date.fromisoformat(status['expires'])
        if last<datetime.date.max:
            midnight=datetime.datetime.combine(last+datetime.timedelta(days=1),datetime.time.min)
            end=min(end,int(midnight.timestamp()))
    if end<=now: raise ValueError('license expired')
    claims={'v':1,'p':PRODUCT,'m':mid,'k':hashlib.sha256(key.encode()).hexdigest(),
            'n':status['name'],'e':status['expires'],'iat':now,'exp':end}
    # Include the session envelope tag in the signed bytes to separate it from LS1 keys.
    payload=json.dumps(claims,separators=(',',':')).encode()
    return 'LSS1.'+_b64(payload)+'.'+_b64(sign(b'LSS1.'+payload,seed))


@functools.lru_cache(maxsize=32)
def _session_claims(token,public_key):
    try:
        data=_signed_payload(token,'LSS1',_public_bytes(public_key),b'LSS1.')
        if not isinstance(data.get('n'),str): return None
        if data.get('e') is not None: datetime.date.fromisoformat(data['e'])
        if type(data['iat']) is not int or type(data['exp']) is not int: return None
        if not 0<data['exp']-data['iat']<=TTL: return None
        return data
    except (KeyError,TypeError,ValueError,OverflowError,RecursionError):
        return None


def check_session(token,public_key,mid,key,now=None):
    now=time.time() if now is None else now
    if not isinstance(token,str) or not token: return None
    data=_session_claims(token,public_key)
    if (not data or data['iat']>now+300 or data['exp']<=now or data.get('p')!=PRODUCT
            or data.get('m')!=mid or data.get('k')!=hashlib.sha256(key.encode()).hexdigest()): return None
    return dict(good(data['n'],data.get('e'),datetime.date.today()),
                session_until=data['exp'],issued_at=data['iat'])


def atomic_write(path,text):
    folder=os.path.dirname(os.path.abspath(path))
    os.makedirs(folder,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=folder,suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def read_small(path,limit=MAX_BODY):
    try:
        with open(path,encoding='utf-8') as f: return f.read(limit+1)
    except (OSError,UnicodeError): return ''


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


class ActivationClient:
    """One app installation. The license issuer's private key never belongs here."""
    def __init__(self,url,public_key,key_path):
        self.public_key=public_key
        self.key_path=key_path
        self.state_path=os.path.join(os.path.dirname(key_path),'license-session.json')
        self.lock=threading.Lock()
        self.retry=(None,0,None)
        self.url=None
        self.loopback=False
        try:
            target=urlsplit(url)
            loopback=target.hostname in ('127.0.0.1','::1','localhost')
            if ((target.scheme=='https' or (target.scheme=='http' and loopback)) and target.hostname
                    and target.username is None and target.password is None and not target.query and not target.fragment
                    and not any(c.isspace() for c in url)):
                # Validate port as well as scheme before opening sockets.
                if target.port==0: raise ValueError('invalid port')
                _public_bytes(public_key)
                self.url=url.rstrip('/')+'/v1/activate'
                self.loopback=loopback
        except (TypeError,ValueError):
            pass

    def _state(self):
        if not os.path.exists(self.state_path): return normalize_key(read_small(self.key_path)),''
        try:
            data=json.loads(read_small(self.state_path,MAX_BODY*3))
            if isinstance(data,dict) and isinstance(data.get('token'),str):
                return normalize_key(data.get('key')),data['token']
        except (ValueError,RecursionError):
            pass
        return '',''

    def _store(self,key,token):
        atomic_write(self.state_path,json.dumps({'key':key,'token':token},separators=(',',':')))

    def _exchange(self,key,mid):
        body=json.dumps({'machine_id':mid,'key':key,'product':PRODUCT}).encode()
        if len(body)>MAX_BODY: return bad(BAD_KEY),''
        req=Request(self.url,body,{'Content-Type':'application/json'},method='POST')
        try:
            opener=build_opener(_NoRedirect,ProxyHandler({})) if self.loopback else build_opener(_NoRedirect)
            with opener.open(req,timeout=3) as response:
                raw=response.read(MAX_BODY+1)
            if len(raw)>MAX_BODY: return bad(UNAVAILABLE,503),''
            data=json.loads(raw)
            token=data.get('token') if isinstance(data,dict) else None
            result=check_session(token,self.public_key,mid,key)
            if result: return result,token
        except HTTPError as err:
            with err:
                if err.code in (400,401,403):
                    try:
                        reason=json.loads(err.read(MAX_BODY+1)).get('error')
                        if isinstance(reason,str) and 0<len(reason)<=200: return bad(reason),''
                    except (ValueError,AttributeError,RecursionError,OSError,http.client.HTTPException):
                        pass
                    return bad(BAD_KEY),''
        except (URLError,OSError,http.client.HTTPException,ValueError,RecursionError):
            pass
        return bad(UNAVAILABLE,503),''

    def status(self,mid):
        if not self.url: return bad(BAD_CONFIG,503)
        with self.lock:
            key,token=self._state()
            if not key: return bad(NEEDS_KEY)
            cache=check_session(token,self.public_key,mid,key)
            if cache:
                # For shorter licenses, refresh no earlier than halfway through the lease.
                window=min(REFRESH_WINDOW,(cache['session_until']-cache['issued_at'])/2)
                now=time.time()
                if now<max(cache['session_until']-window,cache['issued_at']+60): return cache
            retry_key,until,last=self.retry
            if retry_key==(key,mid) and time.monotonic()<until:
                return dict(cache,grace=True) if cache and last['code']==503 else last
            result,new_token=self._exchange(key,mid)
            if new_token:
                self._store(key,new_token)
                self.retry=(None,0,None)
                return result
            if result['code']!=503 and token:
                self._store(key,'')  # A server denial must not fall back to cached access.
            self.retry=((key,mid),time.monotonic()+60,result)
            remaining=check_session(token,self.public_key,mid,key) if cache else None
            return dict(remaining,grace=True) if remaining and result['code']==503 else result

    def activate(self,key,mid):
        if not self.url: return bad(BAD_CONFIG,503)
        key=normalize_key(key)
        if not key: return bad(BAD_KEY)
        with self.lock:
            result,token=self._exchange(key,mid)
            if token:
                self._store(key,token)
                self.retry=(None,0,None)
            elif result['code']!=503 and self._state()[0]==key:
                self._store(key,'')
                self.retry=((key,mid),time.monotonic()+60,result)
            return result
