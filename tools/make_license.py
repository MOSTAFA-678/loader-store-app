"""OWNER ONLY - never ship this folder or private.key.   python tools/make_license.py init | machine | issue --name X --machine ID [--days N | --until YYYY-MM-DD]"""
import os,sys,re,argparse,datetime,csv
HERE=os.path.dirname(os.path.abspath(__file__));sys.path.insert(0,os.path.join(HERE,'..'))
import licensing as L
KF=os.path.join(HERE,'private.key')
def sk(): return bytes.fromhex(open(KF).read().strip())
a=argparse.ArgumentParser();a.add_argument('cmd',choices=['init','machine','issue']);a.add_argument('--name');a.add_argument('--machine');a.add_argument('--days',type=int);a.add_argument('--until');x=a.parse_args()
if x.cmd=='machine': print('كود الجهاز ده:',L.machine_id())
elif x.cmd=='init':
    if os.path.exists(KF) and input('فيه مفتاح مالك موجود. هتبدّله وكل المفاتيح القديمة هتبطل. اكتب yes: ')!='yes': sys.exit()
    k=os.urandom(32);open(KF,'w').write(k.hex());pk=L.publickey(k).hex();p=os.path.join(HERE,'..','licensing.py');t=open(p,encoding='utf-8').read()
    open(p,'w',encoding='utf-8').write(re.sub(r"PUBKEY='[0-9a-f_A-Z]*'","PUBKEY='"+pk+"'",t,count=1));print('تم. المفتاح الخاص في tools/private.key (احتفظ بيه سري). ابنِ الـ exe من جديد.')
else:
    if not (x.name and x.machine): sys.exit('لازم --name و --machine')
    exp='0'
    if x.days: exp=(datetime.date.today()+datetime.timedelta(days=x.days)).isoformat()
    elif x.until: exp=datetime.date.fromisoformat(x.until).isoformat()
    key=L.make_key(sk(),x.name,x.machine.strip().upper(),exp);print('\nمفتاح التفعيل لـ',x.name,'(ينتهي:',exp if exp!='0' else 'من غير انتهاء',')\n\n'+key+'\n')
    new=not os.path.exists(os.path.join(HERE,'issued.csv'))
    with open(os.path.join(HERE,'issued.csv'),'a',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);new and w.writerow(['date','name','machine','expires']);w.writerow([datetime.date.today().isoformat(),x.name,x.machine,exp])
