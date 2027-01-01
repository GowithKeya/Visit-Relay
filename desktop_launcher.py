"""Visit Relay Windows Local Edition launcher. No bundled customer records."""
import argparse
import contextlib
from pathlib import Path
import os
import re
import signal
import sys
import threading
import webbrowser
from urllib.parse import urlparse
import server

VERSION = "0.1.1"
COOKIE = "visitrelay_desktop_session"
# Packaged preview is intentionally offline/local. Do not inherit provider configuration.
server.provider_ready = lambda business: False
def reject_provider(*args, **kwargs):
    raise server.ProviderRejected("Outbound delivery is disabled in this Windows Local Edition.")
server.provider_send = reject_provider

class DesktopHandler(server.Handler):
    def cookie(self):
        match = re.search(r"(?:^|;\s*)" + COOKIE + r"=([0-9a-f]{64})(?:;|$)", self.headers.get("Cookie", ""))
        return match.group(1) if match else ""

    def send(self, status, obj, cookie=None):
        if cookie is not None and cookie.startswith("session="):
            cookie = COOKIE + cookie[len("session"):]
        return super().send(status, obj, cookie)

    def input(self, max_bytes=server.MAX_BODY):
        obj = super().input(max_bytes)
        if urlparse(self.path).path == "/api/outbox" and obj.get("action") != "cancel":
            raise ValueError("Outbound delivery is disabled in this Windows Local Edition.")
        return obj

@contextlib.contextmanager
def workspace_lock(folder):
    import msvcrt
    path=folder/"workspace.lock"
    with path.open("a+b") as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b"0"); f.flush()
        f.seek(0)
        try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: raise RuntimeError("Visit Relay is already running for this workspace.")
        try: yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def main():
    parser=argparse.ArgumentParser(description="Visit Relay Windows Local Edition")
    parser.add_argument("--version",action="version",version=f"Visit Relay {VERSION} (Windows Local Edition)")
    parser.add_argument("--no-browser",action="store_true",help="Keep browser closed; print local address")
    parser.add_argument("--data-dir",type=Path,help="Alternate local workspace directory (optional)")
    parser.add_argument("--port",type=int,default=0,help="Local loopback port; default finds a free port")
    args=parser.parse_args()
    if not 0 <= args.port <= 65535: parser.error("port must be between 0 and 65535")
    data=args.data_dir or Path(os.environ.get("LOCALAPPDATA", str(Path.home()/"AppData"/"Local")))/"VisitRelay"
    data=data.expanduser().resolve()
    data.mkdir(parents=True,exist_ok=True)
    server.DB=data/"visitrelay.sqlite3"
    if hasattr(signal,"SIGBREAK"):
        signal.signal(signal.SIGBREAK,lambda signum,frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        with workspace_lock(data):
            http=server.LocalServer(("127.0.0.1",args.port),DesktopHandler)
            try:
                server.setup(recover=True)
                threading.Thread(target=server.schedule_loop,daemon=True).start()
                url=f"http://127.0.0.1:{http.server_port}"
                print(f"Visit Relay {VERSION} Windows Local Edition ready: {url}",flush=True)
                print(f"Your workspace: {data}",flush=True)
                print("This window runs Visit Relay. Press Ctrl+C or close it to stop.",flush=True)
                print("Reminder previews are local; outbound messaging is disabled.",flush=True)
                if not args.no_browser:
                    def browse():
                        try: webbrowser.open(url,new=1)
                        except Exception: pass # URL remains printed for manual browser entry.
                    timer=threading.Timer(.3,browse); timer.daemon=True; timer.start()
                http.serve_forever()
            except KeyboardInterrupt:
                print("Visit Relay stopped.",flush=True)
            finally:
                server.STOP_EVENT.set()
                http.server_close()
    except (RuntimeError,OSError) as exc:
        print(f"Could not start Visit Relay: {exc}",file=sys.stderr,flush=True)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
