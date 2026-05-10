
import os,json,time,secrets
from pathlib import Path
from functools import wraps
import requests
from flask import Flask,request,jsonify,redirect

BASE=Path(__file__).resolve().parent
DATA=BASE/'data'; DATA.mkdir(exist_ok=True)
CLIENTS=DATA/'clients.json'; VACS=DATA/'vacancies.json'; SUPPORT=DATA/'support.json'
ADMIN_PASSWORD=os.getenv('ADMIN_PASSWORD','change_me_admin_password')
PUBLIC_BASE_URL=os.getenv('PUBLIC_BASE_URL','').rstrip('/')
PAGE_SIZE=5
COUNTRIES={'cz':'🇨🇿 Чехія','country2':'🌍 Країна 2','country3':'🏴 Країна 3'}
CATS={'warehouse':'Склад','production':'Виробництво','other':'Інше'}
STATE={}
app=Flask(__name__)

def load(path,default):
    try:
        if not path.exists(): save(path,default); return default
        with path.open('r',encoding='utf-8') as f: data=json.load(f)
        if isinstance(data,dict): return data
        if isinstance(data,list): return {'items':data}
        return default
    except Exception: return default

def save(path,data):
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2)
    tmp.replace(path)

def ensure():
    load(CLIENTS,{'clients':[]}); load(VACS,{'items':[]}); load(SUPPORT,{'items':[]})

def nowid(): return str(int(time.time()*1000))
def now(): return time.strftime('%Y-%m-%d %H:%M:%S')
def admin_ok(): return request.args.get('password','')==ADMIN_PASSWORD
def alink(p): return f'{p}?password={ADMIN_PASSWORD}'

def find_client(cid):
    for c in load(CLIENTS,{'clients':[]}).get('clients',[]):
        if c.get('client_id')==cid: return c
    return None

def save_client(c):
    d=load(CLIENTS,{'clients':[]}); arr=d.setdefault('clients',[])
    for i,x in enumerate(arr):
        if x.get('client_id')==c.get('client_id'):
            arr[i]=c; save(CLIENTS,d); return
    arr.insert(0,c); save(CLIENTS,d)

def is_owner(c,uid): return bool(str(c.get('owner_viber_id') or '').strip()) and str(uid)==str(c.get('owner_viber_id')).strip()
def countries(c): return [x for x in (c.get('countries') or ['cz']) if x in COUNTRIES]
def vlist(cid,country=None,cat=None):
    items=[x for x in load(VACS,{'items':[]}).get('items',[]) if x.get('client_id')==cid]
    if country: items=[x for x in items if x.get('country')==country]
    if cat: items=[x for x in items if x.get('category')==cat]
    return items

def add_vac(cid,country,cat,text):
    text=(text or '').strip()
    if not text: return None,'empty'
    d=load(VACS,{'items':[]})
    for x in d.get('items',[]):
        if x.get('client_id')==cid and x.get('country')==country and x.get('category')==cat and (x.get('text') or '').strip().lower()==text.lower():
            return None,'duplicate'
    item={'id':nowid(),'client_id':cid,'country':country,'category':cat,'text':text,'created_at':now()}
    d.setdefault('items',[]).insert(0,item); save(VACS,d); return item,None

def del_vac(cid,vid):
    d=load(VACS,{'items':[]}); before=len(d.get('items',[]))
    d['items']=[x for x in d.get('items',[]) if not (x.get('client_id')==cid and x.get('id')==vid)]
    ok=len(d['items'])!=before
    if ok: save(VACS,d)
    return ok

def supports(cid,status=None):
    arr=[x for x in load(SUPPORT,{'items':[]}).get('items',[]) if x.get('client_id')==cid]
    return [x for x in arr if not status or x.get('status')==status]

def sup_get(cid,sid):
    for x in supports(cid):
        if x.get('id')==sid: return x
    return None

def sup_update(cid,sid,**kw):
    d=load(SUPPORT,{'items':[]}); ok=False
    for x in d.get('items',[]):
        if x.get('client_id')==cid and x.get('id')==sid: x.update(kw); ok=True; break
    if ok: save(SUPPORT,d)
    return ok

def viber(c,method,payload):
    token=(c.get('viber_token') or '').strip()
    if not token: print('EMPTY TOKEN',c.get('client_id')); return None
    try:
        r=requests.post(f'https://chatapi.viber.com/pa/{method}',headers={'X-Viber-Auth-Token':token,'Content-Type':'application/json'},json=payload,timeout=20)
        if r.status_code>=400: print('VIBER ERROR',r.status_code,r.text)
        return r
    except Exception as e: print('VIBER EXCEPTION',e); return None

def keyboard(buttons):
    return {'Type':'keyboard','DefaultHeight':False,'Buttons':[{'Columns':3,'Rows':1,'Text':t,'ActionType':'reply','ActionBody':p,'TextSize':'regular'} for t,p in buttons[:12]]}

def send(c,uid,text,buttons=None):
    payload={'receiver':uid,'type':'text','text':str(text)[:7000]}
    if buttons: payload['keyboard']=keyboard(buttons)
    return viber(c,'send_message',payload)

def set_hook(c):
    if not PUBLIC_BASE_URL: return False,'PUBLIC_BASE_URL empty'
    url=f"{PUBLIC_BASE_URL}/webhook/{c['client_id']}"
    r=viber(c,'set_webhook',{'url':url,'event_types':['delivered','seen','failed','subscribed','unsubscribed','conversation_started','message'],'send_name':True,'send_photo':True})
    return (r is not None and r.status_code<400), (r.text if r is not None else 'request_failed')

def start(c,uid):
    STATE[(c['client_id'],uid)]={'screen':'start'}
    b=[('Далі','SCREEN_COUNTRIES')]
    if is_owner(c,uid): b.append(('Адмінка','ADMIN_HOME'))
    send(c,uid,'Вітаю!\n\nЦей бот допомагає швидко знаходити вакансії за країною та категорією.',b)

def show_countries(c,uid):
    STATE[(c['client_id'],uid)]={'screen':'countries'}
    b=[(COUNTRIES[x],f'COUNTRY:{x}') for x in countries(c)]
    if is_owner(c,uid): b.append(('Адмінка','ADMIN_HOME'))
    send(c,uid,'Обери країну:',b)

def show_cats(c,uid,country):
    STATE[(c['client_id'],uid)]={'screen':'cats','country':country}
    b=[('Склад',f'CAT:{country}:warehouse'),('Виробництво',f'CAT:{country}:production'),('Інше',f'CAT:{country}:other'),('Пошук',f'SEARCH:{country}'),('Підтримка',f'SUPPORT:{country}'),('Назад','SCREEN_COUNTRIES')]
    if is_owner(c,uid): b.append(('Адмінка','ADMIN_HOME'))
    send(c,uid,'Обери категорію вакансій:',b)

def show_list(c,uid,country,cat,page=0):
    items=vlist(c['client_id'],country,cat)
    if not items: send(c,uid,'Поки що немає вакансій у цій категорії.',[('Назад',f'COUNTRY:{country}')]); return
    pages=max(1,(len(items)+PAGE_SIZE-1)//PAGE_SIZE); page=max(0,min(int(page),pages-1)); chunk=items[page*PAGE_SIZE:page*PAGE_SIZE+PAGE_SIZE]
    lines=[f"{CATS.get(cat,cat)} ({COUNTRIES.get(country,country)})",f'Сторінка {page+1}/{pages}','']
    for i,x in enumerate(chunk,1): lines += [f"{i}) {(x.get('text') or 'Вакансія')[:1200]}",'']
    b=[]
    if page>0: b.append(('◀️ Назад',f'LIST:{country}:{cat}:{page-1}'))
    if page+1<pages: b.append(('Далі ▶️',f'LIST:{country}:{cat}:{page+1}'))
    b.append(('Категорії',f'COUNTRY:{country}'))
    send(c,uid,'\n'.join(lines),b)

def ask_search(c,uid,country): STATE[(c['client_id'],uid)]={'screen':'await_search','country':country}; send(c,uid,'Введи місто або слово для пошуку одним повідомленням.',[('Назад',f'COUNTRY:{country}')])
def search_result(c,uid,country,q):
    q=(q or '').lower().strip(); items=[x for x in vlist(c['client_id'],country) if q in (x.get('text') or '').lower()][:10]
    if not items: send(c,uid,'Нічого не знайдено.',[('Новий пошук',f'SEARCH:{country}'),('Назад',f'COUNTRY:{country}')]); return
    lines=[f'Результати пошуку: {q}','']
    for i,x in enumerate(items,1): lines += [f"{i}) {(x.get('text') or '')[:1200]}",'']
    send(c,uid,'\n'.join(lines),[('Новий пошук',f'SEARCH:{country}'),('Назад',f'COUNTRY:{country}')])

def ask_support(c,uid,country): STATE[(c['client_id'],uid)]={'screen':'await_support','country':country}; send(c,uid,'Напиши своє питання одним повідомленням — ми передамо його в підтримку.',[('Назад',f'COUNTRY:{country}')])
def save_support(c,uid,country,text):
    d=load(SUPPORT,{'items':[]}); item={'id':nowid(),'client_id':c['client_id'],'platform':'viber','user_id':uid,'country':country,'text':text,'status':'new','created_at':now(),'answer_text':'','answered_at':''}
    d.setdefault('items',[]).insert(0,item); save(SUPPORT,d)
    send(c,uid,'Дякую! Повідомлення відправлено в підтримку.',[('Категорії',f'COUNTRY:{country}')])
    owner=str(c.get('owner_viber_id') or '').strip()
    if owner: send(c,owner,f"Нове звернення\nID: {item['id']}\nUser: {uid}\n\n{text[:1200]}",[('Відповісти',f"ADMIN_SUPPORT_REPLY:{item['id']}"),('Підтримка','ADMIN_SUPPORT')])

# admin chat
def admin_home(c,uid):
    if not is_owner(c,uid): send(c,uid,'Недостатньо прав.'); return
    STATE[(c['client_id'],uid)]={'screen':'admin'}
    send(c,uid,'🛠 Адмін-панель\n\nОбери дію:',[('Додати вакансію','ADMIN_ADD'),('Список вакансій','ADMIN_LIST'),('Підтримка','ADMIN_SUPPORT'),('В меню','SCREEN_COUNTRIES')])

def admin_add(c,uid):
    if not is_owner(c,uid): send(c,uid,'Недостатньо прав.'); return
    b=[(COUNTRIES[x],f'ADMIN_ADD_COUNTRY:{x}') for x in countries(c)]+[('Назад','ADMIN_HOME')]
    send(c,uid,'1) Обери країну:',b)

def admin_add_cat(c,uid,country):
    b=[('Склад',f'ADMIN_ADD_CAT:{country}:warehouse'),('Виробництво',f'ADMIN_ADD_CAT:{country}:production'),('Інше',f'ADMIN_ADD_CAT:{country}:other'),('Назад','ADMIN_ADD')]
    send(c,uid,f'2) Обери категорію для {COUNTRIES.get(country,country)}:',b)

def admin_await_text(c,uid,country,cat): STATE[(c['client_id'],uid)]={'screen':'admin_await_vac','country':country,'category':cat}; send(c,uid,'Надішли текст вакансії одним повідомленням.\nСкасувати: cancel',[('Скасувати','ADMIN_HOME')])
def admin_save_vac(c,uid,text):
    st=STATE.get((c['client_id'],uid),{}); item,err=add_vac(c['client_id'],st.get('country','cz'),st.get('category','warehouse'),text)
    if err=='duplicate': send(c,uid,'Ця вакансія вже існує.',[('Адмінка','ADMIN_HOME')]); return
    if err: send(c,uid,'Порожній текст. Надішли ще раз.',[('Скасувати','ADMIN_HOME')]); return
    send(c,uid,'Вакансія додана.',[('Додати ще','ADMIN_ADD'),('Адмінка','ADMIN_HOME')])

def admin_list(c,uid):
    items=vlist(c['client_id'])
    if not items: send(c,uid,'Вакансій поки немає.',[('Адмінка','ADMIN_HOME')]); return
    lines=['Останні вакансії:']; b=[]
    for x in items[:8]:
        txt=(x.get('text') or '').replace('\n',' ')[:35]; lines.append(f"{x['id']} | {x.get('country')} | {x.get('category')} | {txt}"); b.append((f"🗑 {txt[:14]}",f"ADMIN_DELETE:{x['id']}"))
    b.append(('Адмінка','ADMIN_HOME')); send(c,uid,'\n'.join(lines),b)

def admin_support(c,uid):
    items=supports(c['client_id'],'new')
    if not items: send(c,uid,'Нових звернень немає.',[('Адмінка','ADMIN_HOME')]); return
    lines=['Нові звернення:']; b=[]
    for x in items[:8]:
        txt=(x.get('text') or '').replace('\n',' ')[:45]; lines.append(f"{x['id']} | {txt}"); b.append((f"#{x['id'][-4:]}",f"ADMIN_SUPPORT_OPEN:{x['id']}"))
    b.append(('Адмінка','ADMIN_HOME')); send(c,uid,'\n'.join(lines),b)

def admin_open_support(c,uid,sid):
    x=sup_get(c['client_id'],sid)
    if not x: send(c,uid,'Звернення не знайдено.',[('Підтримка','ADMIN_SUPPORT')]); return
    text=f"ПИТАННЯ В ПІДТРИМКУ\n\nID: {x.get('id')}\nUser: {x.get('user_id')}\nКраїна: {x.get('country')}\nДата: {x.get('created_at')}\n\n{x.get('text')}"
    send(c,uid,text,[('Відповісти',f'ADMIN_SUPPORT_REPLY:{sid}'),('Закрити',f'ADMIN_SUPPORT_CLOSE:{sid}'),('Назад','ADMIN_SUPPORT')])

def admin_reply_start(c,uid,sid): STATE[(c['client_id'],uid)]={'screen':'admin_await_reply','support_id':sid}; send(c,uid,'Надішли відповідь одним повідомленням.\nСкасувати: cancel',[('Скасувати','ADMIN_SUPPORT')])
def admin_reply_send(c,uid,text):
    st=STATE.get((c['client_id'],uid),{}); sid=st.get('support_id'); x=sup_get(c['client_id'],sid)
    if not x: send(c,uid,'Звернення не знайдено.',[('Підтримка','ADMIN_SUPPORT')]); return
    send(c,x.get('user_id'),f'Відповідь від підтримки:\n\n{text}',[('Меню','SCREEN_COUNTRIES')])
    sup_update(c['client_id'],sid,status='answered',answer_text=text,answered_at=now())
    send(c,uid,'Відповідь відправлено.',[('Підтримка','ADMIN_SUPPORT'),('Адмінка','ADMIN_HOME')])

def handle_admin(c,uid,p):
    if not is_owner(c,uid): send(c,uid,'Недостатньо прав.'); return True
    if p=='ADMIN_HOME': admin_home(c,uid); return True
    if p=='ADMIN_ADD': admin_add(c,uid); return True
    if p.startswith('ADMIN_ADD_COUNTRY:'): admin_add_cat(c,uid,p.split(':',1)[1]); return True
    if p.startswith('ADMIN_ADD_CAT:'):
        _,country,cat=p.split(':',2); admin_await_text(c,uid,country,cat); return True
    if p=='ADMIN_LIST': admin_list(c,uid); return True
    if p.startswith('ADMIN_DELETE:'): ok=del_vac(c['client_id'],p.split(':',1)[1]); send(c,uid,'Видалено.' if ok else 'Не знайдено.',[('Список','ADMIN_LIST'),('Адмінка','ADMIN_HOME')]); return True
    if p=='ADMIN_SUPPORT': admin_support(c,uid); return True
    if p.startswith('ADMIN_SUPPORT_OPEN:'): admin_open_support(c,uid,p.split(':',1)[1]); return True
    if p.startswith('ADMIN_SUPPORT_REPLY:'): admin_reply_start(c,uid,p.split(':',1)[1]); return True
    if p.startswith('ADMIN_SUPPORT_CLOSE:'): ok=sup_update(c['client_id'],p.split(':',1)[1],status='closed'); send(c,uid,'Закрито.' if ok else 'Не знайдено.',[('Підтримка','ADMIN_SUPPORT'),('Адмінка','ADMIN_HOME')]); return True
    return False

def handle_payload(c,uid,p):
    if p.startswith('ADMIN_') and handle_admin(c,uid,p): return
    if p=='SCREEN_COUNTRIES': show_countries(c,uid); return
    if p.startswith('COUNTRY:'): show_cats(c,uid,p.split(':',1)[1]); return
    if p.startswith('CAT:'):
        _,country,cat=p.split(':',2); show_list(c,uid,country,cat,0); return
    if p.startswith('LIST:'):
        _,country,cat,page=p.split(':',3); show_list(c,uid,country,cat,page); return
    if p.startswith('SEARCH:'): ask_search(c,uid,p.split(':',1)[1]); return
    if p.startswith('SUPPORT:'): ask_support(c,uid,p.split(':',1)[1]); return
    start(c,uid)

def handle_text(c,uid,text):
    key=(c['client_id'],uid); st=STATE.get(key,{}); s=st.get('screen'); clean=(text or '').strip()
    if clean.lower() in ['/admin','admin','админ','адмін']: admin_home(c,uid); return
    if clean.lower() in ['/start','start','меню','menu','привіт','привет']: start(c,uid); return
    if clean.startswith(('COUNTRY:','CAT:','LIST:','SEARCH:','SUPPORT:','ADMIN_')) or clean=='SCREEN_COUNTRIES': handle_payload(c,uid,clean); return
    if s=='admin_await_vac':
        if clean.lower()=='cancel': admin_home(c,uid); return
        admin_save_vac(c,uid,clean); return
    if s=='admin_await_reply':
        if clean.lower()=='cancel': admin_support(c,uid); return
        admin_reply_send(c,uid,clean); return
    if s=='await_search': search_result(c,uid,st.get('country','cz'),clean); return
    if s=='await_support': save_support(c,uid,st.get('country','cz'),clean); return
    start(c,uid)

@app.get('/')
def home(): ensure(); return 'WorkCategor Central Viber Server with Chat Admin is running'

@app.post('/webhook/<client_id>')
def webhook(client_id):
    ensure(); c=find_client(client_id)
    if not c or not c.get('active',True): return jsonify({'status':0})
    body=request.get_json(silent=True) or {}; event=body.get('event')
    if event=='webhook': return jsonify({'status':0,'status_message':'ok'})
    if event in ['conversation_started','subscribed']:
        user=(body.get('user') or {}); uid=user.get('id')
        if uid: start(c,uid)
        return jsonify({'status':0})
    if event=='message':
        uid=(body.get('sender') or {}).get('id'); txt=(body.get('message') or {}).get('text','')
        if uid: handle_text(c,uid,txt)
    return jsonify({'status':0})

@app.get('/admin')
def web_admin():
    ensure()
    if not admin_ok(): return 'Wrong password. Use /admin?password=YOUR_ADMIN_PASSWORD',403
    rows=[]
    for c in load(CLIENTS,{'clients':[]}).get('clients',[]):
        rows.append(f"<tr><td>{c.get('client_id')}</td><td>{c.get('name')}</td><td>{c.get('owner_viber_id') or '-'}</td><td>{c.get('active',True)}</td><td>{','.join(c.get('countries',[]))}</td><td><a href='{alink('/admin/client/'+c.get('client_id'))}'>open</a></td></tr>")
    return f"<h1>WorkCategor Viber Admin</h1><p><a href='{alink('/admin/new')}'>Create new client</a></p><table border='1' cellpadding='8'><tr><th>ID</th><th>Name</th><th>Owner Viber ID</th><th>Active</th><th>Countries</th><th>Open</th></tr>{''.join(rows)}</table>"

@app.route('/admin/new',methods=['GET','POST'])
def new_client():
    ensure()
    if not admin_ok(): return 'Wrong password',403
    if request.method=='POST':
        c={'client_id':secrets.token_hex(4),'api_key':secrets.token_urlsafe(24),'name':request.form.get('name','Client').strip() or 'Client','viber_token':request.form.get('viber_token','').strip(),'owner_viber_id':request.form.get('owner_viber_id','').strip(),'countries':request.form.getlist('countries') or ['cz'],'active':True,'created_at':now()}
        save_client(c); return redirect(alink('/admin/client/'+c['client_id']))
    return f"""<h1>Create client</h1><form method='post' action='{alink('/admin/new')}'><p>Name:<br><input name='name' style='width:420px'></p><p>Viber token:<br><input name='viber_token' style='width:720px'></p><p>Owner Viber ID:<br><input name='owner_viber_id' style='width:420px'></p><p><b>Owner Viber ID нужен для /admin внутри Viber.</b></p><label><input type='checkbox' name='countries' value='cz' checked> cz</label><br><label><input type='checkbox' name='countries' value='country2'> country2</label><br><label><input type='checkbox' name='countries' value='country3'> country3</label><p><button type='submit'>Create</button></p></form><p><a href='{alink('/admin')}'>Back</a></p>"""

@app.get('/admin/client/<client_id>')
def client_page(client_id):
    if not admin_ok(): return 'Wrong password',403
    c=find_client(client_id)
    if not c: return 'Client not found',404
    wh=f"{PUBLIC_BASE_URL}/webhook/{client_id}" if PUBLIC_BASE_URL else 'PUBLIC_BASE_URL not set'
    return f"<h1>Client: {c.get('name')}</h1><p><b>client_id:</b> {c.get('client_id')}</p><p><b>api_key:</b> {c.get('api_key')}</p><p><b>owner_viber_id:</b> {c.get('owner_viber_id') or '-'}</p><p><b>webhook:</b> {wh}</p><p><b>vacancies:</b> {len(vlist(client_id))}</p><p><b>support:</b> {len(supports(client_id))}</p><p><a href='{alink('/admin/set_webhook/'+client_id)}'>Set Viber Webhook</a></p><p><a href='{alink('/admin')}'>Back</a></p>"

@app.get('/admin/set_webhook/<client_id>')
def set_webhook(client_id):
    if not admin_ok(): return 'Wrong password',403
    c=find_client(client_id)
    if not c: return 'Client not found',404
    ok,msg=set_hook(c); return f"<h2>Webhook result: {ok}</h2><pre>{msg}</pre><p><a href='{alink('/admin/client/'+client_id)}'>Back</a></p>"

def require_api(fn):
    @wraps(fn)
    def w(*a,**kw):
        c=find_client(request.headers.get('X-Client-ID','').strip())
        if not c or not c.get('active',True): return jsonify({'ok':False,'error':'client_not_found_or_blocked'}),403
        if request.headers.get('X-API-Key','').strip()!=c.get('api_key'): return jsonify({'ok':False,'error':'wrong_api_key'}),403
        request.client_data=c; return fn(*a,**kw)
    return w

@app.get('/api/ping')
@require_api
def ping(): return jsonify({'ok':True,'client':request.client_data.get('name')})
@app.get('/api/config')
@require_api
def cfg():
    c=request.client_data; return jsonify({'ok':True,'client_id':c['client_id'],'name':c.get('name'),'countries':c.get('countries',['cz']),'categories':list(CATS.keys())})
@app.get('/api/vacancies')
@require_api
def api_vacs():
    c=request.client_data; return jsonify({'ok':True,'items':vlist(c['client_id'],request.args.get('country'),request.args.get('category'))})
@app.post('/api/vacancies')
@require_api
def api_add():
    c=request.client_data; p=request.get_json(silent=True) or {}; item,err=add_vac(c['client_id'],p.get('country','cz'),p.get('category','warehouse'),p.get('text',''))
    if err: return jsonify({'ok':False,'error':err}),400
    return jsonify({'ok':True,'item':item})
@app.delete('/api/vacancies/<vid>')
@require_api
def api_del(vid): return jsonify({'ok':True,'deleted':del_vac(request.client_data['client_id'],vid)})
@app.get('/api/support')
@require_api
def api_sup(): return jsonify({'ok':True,'items':supports(request.client_data['client_id'])})

if __name__=='__main__':
    ensure(); app.run(host='0.0.0.0',port=int(os.getenv('PORT','8080')))
