"""Local-only Android backend, sharing the audited Visit Relay business API."""
import hmac
import re
import secrets
import threading
from pathlib import Path
from urllib.parse import urlparse
import server

_http=None
_guard=threading.Lock()
_token=None
_session_name="visitrelay_android_session"
server.provider_ready=lambda business: False
def _reject(*args,**kwargs): raise server.ProviderRejected("Outbound delivery is disabled.")
server.provider_send=_reject

class AndroidHandler(server.Handler):
    # Other apps can access Android loopback sockets. Every request (including
    # static assets/health) additionally requires an unguessable app cookie.
    def trusted(self):
        token = re.search(r"(?:^|;\s*)visitrelay_boot=([0-9a-f]{64})(?:;|$)",self.headers.get("Cookie",""))
        return bool(token and _token and hmac.compare_digest(token.group(1),_token) and super().trusted())
    def cookie(self):
        match=re.search(r"(?:^|;\s*)"+_session_name+r"=([0-9a-f]{64})(?:;|$)",self.headers.get("Cookie",""))
        return match.group(1) if match else ""
    def send(self,status,obj,cookie=None):
        if cookie and cookie.startswith("session="): cookie=_session_name+cookie[len("session"):]
        return super().send(status,obj,cookie)
    def input(self,max_bytes=server.MAX_BODY):
        x=super().input(max_bytes)
        if urlparse(self.path).path=="/api/outbox" and x.get("action")!="cancel":
            raise ValueError("Outbound delivery is disabled in this local preview.")
        return x
    def log_message(self,*args): pass  # no access logs containing user request details

def start(files_dir,asset_dir):
    """Return port and boot token to app-private WebView, never public JavaScript."""
    global _http,_token
    with _guard:
        if _http is None:
            # Android files_dir is provided by Context.getFilesDir and is app private.
            data=Path(files_dir).resolve()/"workspace"
            data.mkdir(mode=0o700,parents=True,exist_ok=True)
            server.DB=data/"visitrelay.sqlite3"
            server.ROOT=Path(asset_dir).resolve()
            _token=secrets.token_hex(32)
            http=server.LocalServer(("127.0.0.1",0),AndroidHandler)
            http.daemon_threads=True
            try: server.setup(recover=True)
            except Exception:
                http.server_close();_token=None;raise
            server.STOP_EVENT.clear()
            _http=http
            threading.Thread(target=http.serve_forever,daemon=True,name="visitrelay-local-http").start()
            threading.Thread(target=server.schedule_loop,daemon=True,name="visitrelay-reminders").start()
        return [_http.server_port,_token]
