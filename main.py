"""Workspace desktop prototype. Local-only server and transactional SQLite storage."""
import json
import inspect
import logging
import os
import secrets
import sqlite3
import sys
import threading
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from window_chrome import WindowChrome, PALETTES

BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
UI = BASE / 'ui'
ICON = BASE / 'assets' / 'workspace.ico'
DATA_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'Workspace'
MAX_BODY = 128 * 1024 * 1024
from interface_language import english_page
from llm_client import ModelClient, ModelError

PREFS = {'pw-ai-enabled': {'0', '1'}, 'pw-language': {'zh', 'en'}, 'pw-theme': {'light', 'dark'}, 'pw-compact-tasks': {'0', '1'}}

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

def validate(value):
    if not isinstance(value, dict) or not all(isinstance(value.get(k), list) for k in ('tasks', 'projects', 'logs')):
        raise ValueError('Invalid workspace data')
    for key in ('tasks', 'projects', 'logs', 'dailyRecords'):
        if key in value and (not isinstance(value[key], list) or not all(isinstance(x, dict) for x in value[key])):
            raise ValueError('Invalid record list: ' + key)
    return value

class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / 'workspace.db'
        self.lock = threading.RLock()
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY, saved_at TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);''')
            if not db.execute('SELECT 1 FROM workspace WHERE id=1').fetchone():
                seed=validate(json.loads((UI/('seed.json' if (UI/'seed.json').exists() else 'empty.json')).read_text(encoding='utf-8')))
                db.execute('INSERT INTO workspace VALUES(1,?)',(encode(seed),))
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()
    def state(self):
        with self.lock, self.connect() as db:
            return {'data':validate(json.loads(db.execute('SELECT payload FROM workspace WHERE id=1').fetchone()[0])), 'prefs':dict(db.execute('SELECT key,value FROM preferences'))}
    def save(self, value):
        payload=encode(validate(value))
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT payload FROM workspace WHERE id=1').fetchone()[0]
            if payload != old:
                db.execute('INSERT INTO revisions(saved_at,payload) VALUES(?,?)',(datetime.now(timezone.utc).isoformat(),old))
                db.execute('UPDATE workspace SET payload=? WHERE id=1',(payload,))
                db.execute('DELETE FROM revisions WHERE id NOT IN (SELECT id FROM revisions ORDER BY id DESC LIMIT 5)')
        return {'ok':True}
    def backups(self):
        with self.lock, self.connect() as db:
            return [{'savedAt':a,'payload':b} for a,b in db.execute('SELECT saved_at,payload FROM revisions ORDER BY id DESC')]
    def preference(self, value):
        k,v=value['key'],value['value']
        if k not in PREFS or v not in PREFS[k]: raise ValueError('Invalid preference')
        with self.lock, self.connect() as db:
            db.execute('INSERT INTO preferences VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,v))
        return {'ok':True}
    def daily_backup(self):
        folder=self.folder/'backups';folder.mkdir(exist_ok=True)
        dest=folder/('workspace-'+datetime.now().strftime('%Y-%m-%d')+'.db')
        if dest.exists(): return
        temp=dest.with_suffix('.tmp')
        with self.lock, self.connect() as src:
            target=sqlite3.connect(temp)
            try: src.backup(target)
            finally: target.close()
        os.replace(temp,dest)

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, store, chrome=None):
        self.store=store
        self.model=ModelClient(store)
        self.chrome=chrome
        self.prefix='/'+secrets.token_urlsafe(32)+'/'
        super().__init__(('127.0.0.1',0),Handler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
        self.url=self.origin+self.prefix+'index.html'

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,body,ctype='application/json; charset=utf-8'):
        self.send_response(status);self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        self.end_headers();self.wfile.write(body)
    def dispatch(self,post=False):
        s=self.server
        if self.headers.get('Host')!=f'127.0.0.1:{s.server_port}' or not self.path.startswith(s.prefix):
            return self.reply(404,b'Not found','text/plain')
        path=self.path[len(s.prefix):]
        if not post and path=='model.js':
            return self.reply(200,(UI/'model.js').read_bytes(),'application/javascript; charset=utf-8')
        if not post and path=='index.html':
            page = (UI/'index.html').read_text(encoding='utf-8')
            with s.store.connect() as db:
                language = db.execute("SELECT value FROM preferences WHERE key='pw-language'").fetchone()
            if language == ('en',):
                page = english_page(page)
            return self.reply(200,page.encode('utf-8'),'text/html; charset=utf-8')
        if self.headers.get('X-Workspace-Client')!='desktop-v1' or self.headers.get('Origin') not in (None,s.origin):
            return self.reply(403,b'{}')
        try:
            if path.startswith('api/model/'):
                with s.store.connect() as db:
                    enabled = db.execute("SELECT value FROM preferences WHERE key='pw-ai-enabled'").fetchone()
                if enabled != ('1',):
                    return self.reply(403,b'{"error":"AI features are off"}')
            if post:
                n=int(self.headers.get('Content-Length','0'))
                if n<=0 or n>MAX_BODY: return self.reply(413,b'{}')
                val=json.loads(self.rfile.read(n))
                if path=='api/save': result=s.store.save(val)
                elif path=='api/model/config': result=s.model.save(val)
                elif path=='api/model/template': result=s.model.save_template(val)
                elif path=='api/model/chat': result=s.model.chat(val)
                elif path=='api/preference':
                    result=s.store.preference(val)
                    if s.chrome and val['key']=='pw-theme':
                        s.chrome.set_theme(val['value'])
                else: return self.reply(404,b'{}')
            elif path=='api/model/template': result=s.model.template()
            elif path=='api/model/config': result=s.model.config()
            elif path=='api/state': result=s.store.state()
            elif path=='api/backups': result=s.store.backups()
            else: return self.reply(404,b'{}')
            self.reply(200,encode(result).encode('utf-8'))
        except ModelError as exc: self.reply(400,encode({"error":str(exc)}).encode())
        except (ValueError,KeyError,TypeError): self.reply(400,b'{"error":"invalid data"}')
        except Exception:
            traceback.print_exc();self.reply(500,b'{"error":"database operation failed"}')
    def do_GET(self): self.dispatch()
    def do_POST(self): self.dispatch(True)

class DesktopAPI:
    def export_json(self, payload, filename):
        import webview
        try:
            validate(json.loads(payload))
            result=webview.windows[0].create_file_dialog((webview.FileDialog.SAVE if hasattr(webview,'FileDialog') else webview.SAVE_DIALOG),save_filename=Path(filename).name,file_types=('JSON (*.json)',))
            if not result: return {'ok':False,'cancelled':True}
            path=Path(result if isinstance(result,str) else result[0])
            if path.suffix.lower()!='.json': path=path.with_suffix('.json')
            temp=path.with_name(path.name+'.'+secrets.token_hex(4)+'.tmp')
            try:
                temp.write_text(payload,encoding='utf-8');os.replace(temp,path)
            finally:
                temp.unlink(missing_ok=True)
            return {'ok':True}
        except Exception as exc: return {'ok':False,'error':str(exc)}

def message(text):
    if sys.platform=='win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,text,'Workspace',0x10)
    else: print(text,file=sys.stderr)

def main():
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    # Hold OS lock until process exits; never run two desktop instances on the same DB.
    lockfile=open(DATA_DIR/'workspace.lock','a+b')
    try:
        if sys.platform=='win32':
            import msvcrt
            lockfile.seek(0);lockfile.write(b'0');lockfile.flush();lockfile.seek(0)
            msvcrt.locking(lockfile.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        message('工作台已运行，请切换到已有窗口。');lockfile.close();return
    server=None
    try:
        import webview
        store=Store(DATA_DIR)
        try: store.daily_backup()
        except (OSError,sqlite3.Error): message('今日数据库备份未能创建，请检查磁盘空间。')
        # Retain the actual Windows frame, not a simulated HTML title bar.
        # This preserves native move, resize, maximize/restore, Snap and system menu.
        chrome=WindowChrome(store.state()['prefs'].get('pw-theme','light'))
        server=LocalServer(store,chrome)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        if sys.platform=='win32':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Workspace.Desktop')
            except Exception:
                logging.exception('Unable to set taskbar application identity')
        window=webview.create_window('Workspace',server.url,js_api=DesktopAPI(),width=1280,height=850,min_size=(840,560),background_color=PALETTES[chrome.theme]['caption'],text_select=True,frameless=False,easy_drag=False,resizable=True)
        if sys.platform=='win32':
            # Before_show avoids a flash of the default light caption when supported.
            if hasattr(window.events,'before_show'):
                window.events.before_show += lambda: chrome.attach(window)
            window.events.shown += lambda: chrome.attach(window)
        options={'gui':'edgechromium' if sys.platform=='win32' else None,'debug':False}
        if sys.platform=='win32' and ICON.exists() and 'icon' in inspect.signature(webview.start).parameters:
            options['icon']=str(ICON)
        webview.start(**options)
    except Exception:
        detail=traceback.format_exc()
        (DATA_DIR/'startup-error.log').write_text(detail,encoding='utf-8')
        message('启动失败，请确认已安装 PyWebView 和 Microsoft Edge WebView2 Runtime。\n详细日志：'+str(DATA_DIR/'startup-error.log'))
    finally:
        if server: server.shutdown();server.server_close()
        lockfile.close()

if __name__=='__main__': main()
