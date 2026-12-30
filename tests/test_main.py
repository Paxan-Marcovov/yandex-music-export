"""Проверки без интернета, на подставном аккаунте: python -m pytest -q"""
import os,sys,types
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent)); import main as m, pytest
from yandex_music.exceptions import *
N=types.SimpleNamespace
def T(i,title='Песня',ar=('Кино',),ver=None): return N(id=i,title=title,artists=[N(name=a) for a in ar],version=ver,ugc_artist_name=None)
def S(i,track=None): return N(id=i,track_id=f'{i}:7',track=track)
class C:
    account_uid=5; me=N(account=N(login='me',display_name=None)); fail=0; calls=0
    def __init__(s,likes=3,pl=()): s.l=[S(i) for i in range(likes)]; s.pl=list(pl); s.db={}
    def users_likes_tracks(s): return N(tracks=s.l)
    def users_playlists_list(s): return [N(title=t,kind=k,owner=N(uid=u),track_count=len(x)) for t,k,u,x in s.pl]
    def users_playlists(s,k,u): return N(tracks=next(x for t,kk,_,x in s.pl if kk==k))
    def tracks(s,ids):
        s.calls+=1
        if s.fail: s.fail-=1; raise NetworkError('x')
        assert len(ids)<=200; return [s.db.get(int(i.split(':')[0]),T(int(i.split(':')[0]),f"Песня {i.split(':')[0]}")) for i in reversed(ids) if s.db.get(int(i.split(':')[0]),1)]
@pytest.fixture(autouse=True)
def box(tmp_path,monkeypatch):
    for n in('OUT','KEY'): monkeypatch.setattr(m,n,tmp_path/getattr(m,n).name)
    monkeypatch.setattr(m,'PARTS',m.OUT/'Для SoundCloud'); monkeypatch.setattr(m.time,'sleep',lambda s:0); monkeypatch.setattr(m,'con',m.Console(file=open(os.devnull,'w',encoding='utf-8'),width=100,record=True))
    monkeypatch.setattr(m.webbrowser,'open',lambda u:1); monkeypatch.setattr(m.subprocess,'Popen',lambda *a:1)
rd=lambda n:(m.OUT/n).read_text('utf-8').splitlines()
def test_line():
    assert m.line(T(1,'Creepin',('Metro Boomin','The Weeknd'),'Remix'))=='Metro Boomin, The Weeknd - Creepin (Remix)'; assert m.line(T(1,'A (Live)',ver='live'))=='Кино - A (Live)'
    assert m.line(T(1,' a\n b ',()))=='a b' and m.line(T(1,None)) is None
def test_key(): 
    s='y0_секрет'; m.KEY.write_bytes(m.base64.b64encode(m.crypt(s.encode(),True))); assert m.saved()==s and b'y0_' not in m.KEY.read_bytes(); m.KEY.write_bytes(b'xx'); assert m.saved() is None; m.KEY.unlink(); assert m.saved() is None
def test_order_lost():
    c=C(450); c.db[7]=None; r,l=m.load(c,c.l); assert l==1 and len(r)==449 and r[0]=='Кино - Песня 0' and r[-1]=='Кино - Песня 449' and c.calls==3
def test_retry(): 
    c=C(2); c.fail=2; assert len(m.load(c,c.l)[0])==2; c.fail=9
    with pytest.raises(NetworkError): m.load(c,c.l)
def test_all():
    c=C(1201,[('Рок: лучшее?',10,5,[S(1),S(9000)]),('рок  лучшее',11,5,[S(5)]),('Чужой',12,6,[S(3)]),('Мне нравится',3,5,[S(1)]),('Пусто',13,5,[]),('Все треки',14,5,[S(4)])]); xs=m.lists(c)
    assert [x['name'] for x in xs]==['Мне нравится','Рок: лучшее?','рок  лучшее','Пусто','Все треки']; assert m.export(c,xs,True)
    assert len(rd('Мне нравится.txt'))==1201 and len(rd('Все треки.txt'))==1202 and rd('Рок лучшее.txt')==['Кино - Песня 1','Кино - Песня 9000'] and rd('рок лучшее (2).txt')==['Кино - Песня 5'] and rd('Все треки (2).txt')==['Кино - Песня 4']
    p=sorted(f.name for f in m.PARTS.glob('*')); assert len(p)==6 and 'Мне нравится 3 из 3.txt' in p and len(rd('Для SoundCloud/Мне нравится 3 из 3.txt'))==201
    m.export(C(600),[xs[0]],False); p=sorted(f.name for f in m.PARTS.glob('Мне*')); assert p==['Мне нравится 1 из 2.txt','Мне нравится 2 из 2.txt'] and len(rd('Все треки.txt'))==1202 and not (m.OUT/'Мне нравится.txt').read_bytes().startswith(b'\xef')
def test_empty(): c=C(0); assert not m.export(c,m.lists(c),True) and not list(m.OUT.glob('*'))
def test_names(): assert m.safe('a/b:c*?')=='a b c' and m.safe('...')=='Без названия' and m.safe('CON')=='CON_' and len(m.safe('я'*300))==80
def test_login(monkeypatch):
    seq=iter([None,NetworkError('x'),DeviceAuthError('expired_token'),None,N(access_token='tok')]); codes=[]
    class A:
        def request_device_code(s,**k): codes.append(1); return N(verification_url='u',user_code='c',interval=0,expires_in=99,device_code='d')
        def poll_device_token(s,d):
            x=next(seq)
            if isinstance(x,Exception): raise x
            return x
    monkeypatch.setattr(m,'Client',A); assert m.login()=='tok' and m.saved()=='tok' and len(codes)==2
def test_bad_token(monkeypatch):
    m.KEY.write_bytes(m.base64.b64encode(m.crypt(b'old',True)))
    def Cl(t): return N(init=lambda: N(account_uid=5)) if t=='new' else (_ for _ in ()).throw(UnauthorizedError('x'))
    monkeypatch.setattr(m,'Client',Cl); monkeypatch.setattr(m,'login',lambda:'new'); assert m.enter().account_uid==5 and not m.KEY.exists()
def test_main(monkeypatch):
    c=C(3,[('Мой [bold]',10,5,[S(1)])]); ans=iter(['','','2','','9','','п','','о','ъ','','в']); monkeypatch.setattr(m,'enter',lambda:c); monkeypatch.setattr(m.con,'input',lambda *a:next(ans)); monkeypatch.setattr(m.con,'clear',lambda:0); monkeypatch.setattr(m.os,'system',lambda s:0); monkeypatch.setattr(m.ctypes.windll.kernel32,'SetConsoleTitleW',lambda s:0)
    m.main(); x=m.con.export_text(); assert next(ans,1)==1 and 'Мой [bold]' in x and x.count('Готово')==2 and x.count('Не понял')==2 and len(rd('Все треки.txt'))==3
