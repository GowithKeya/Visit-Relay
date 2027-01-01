"""Black-box test the actual packaged executable, using an isolated simulated LOCALAPPDATA."""
import contextlib
from datetime import datetime,timedelta,timezone
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import queue
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
from urllib.request import build_opener, Request, ProxyHandler, HTTPCookieProcessor
from urllib.error import HTTPError

base=Path(__file__).resolve().parent
exe=base/"dist"/"Visit-Relay-v0.1.1-local-Windows-x64.exe"
assert exe.is_file()
assert "Visit Relay 0.1.1 (Windows Local Edition)" in subprocess.check_output([str(exe),"--version"],text=True,timeout=60)
@contextlib.contextmanager
def running(env):
    proc=subprocess.Popen([str(exe),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",env=env,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    lines=queue.Queue()
    def consume():
        for line in proc.stdout: lines.put(line.strip())
    thread=threading.Thread(target=consume,daemon=True);thread.start()
    try:
        logs=[]
        while True:
            line=lines.get(timeout=60);logs.append(line)
            if line.startswith("Visit Relay 0.1.1 Windows Local Edition ready: "):
                url=line.split(": ",1)[1]
                break
        assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+",url)
        yield url
    finally:
        if proc.poll() is None:
            try:
                proc.send_signal(signal.CTRL_BREAK_EVENT);proc.wait(timeout=15)
            except Exception:
                subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
                proc.wait(timeout=20)
        proc.stdout.close()

def client(): return build_opener(ProxyHandler({}),HTTPCookieProcessor(CookieJar()))
def req(c,url,path,obj=None,csrf="",code=200,headers=None,raw=False):
    hdr={"Content-Type":"application/json","X-CSRF-Token":csrf,**(headers or {})}
    r=Request(url+path,data=None if obj is None else json.dumps(obj).encode(),headers=hdr)
    try:
        with c.open(r,timeout=10) as response:
            assert response.status==code,(path,response.status,code)
            b=response.read()
            if raw: return b,response.headers
            return json.loads(b)
    except HTTPError as exc:
        status=exc.code;payload=exc.read();exc.close()
        assert status==code,(path,status,code,payload)
        return json.loads(payload)

with tempfile.TemporaryDirectory(prefix="visitrelay-exe-test-") as td:
    # Simulate a brand-new user and avoid any existing workspace.
    env=dict(os.environ)
    env["LOCALAPPDATA"]=td
    env["LOCALENGAGE_DB"]=str(Path(td)/"must-not-touch.sqlite3")
    env.update(WHATSAPP_ENABLE="1",WHATSAPP_BUSINESS_ID="1",WHATSAPP_ACCESS_TOKEN="synthetic-not-a-token",WHATSAPP_PHONE_NUMBER_ID="123",WHATSAPP_API_VERSION="v99.0")
    db=Path(td)/"VisitRelay"/"visitrelay.sqlite3"
    with running(env) as url:
        assert db.is_file()
        assert not Path(env["LOCALENGAGE_DB"]).exists()
        with contextlib.closing(sqlite3.connect(db)) as conn: assert conn.execute("SELECT COUNT(*) FROM businesses").fetchone()[0]==0
        c=client()
        assert req(c,url,"/health")["status"]=="ok"
        html,_=req(c,url,"/",raw=True)
        logo,_=req(c,url,"/Visit-Relay-Logo.png",raw=True)
        js,_=req(c,url,"/app.js",raw=True)
        css,_=req(c,url,"/styles.css",raw=True)
        assert b"Windows Local Edition" in html and logo[:8]==b"\x89PNG\r\n\x1a\n" and b"--mark-image:74px" in css and b"translate(-50%,-52.5%)" in css and len(css)>1000 and b"outbound WhatsApp and manual sending are disabled" in js
        req(c,url,"/api/dashboard",code=401)
        req(c,url,"/",code=403,headers={"Host":"example.invalid"})
        req(c,url,"/api/types",code=403,headers={"Origin":"https://example.invalid"})
        raw_signup,hdr=req(c,url,"/api/signup",{"name":"Fictional Fitness","kind":"gym","email":"fit@example.invalid","password":"Synthetic-password-123!"},raw=True)
        assert hdr["Set-Cookie"].startswith("visitrelay_desktop_session=") and "HttpOnly" in hdr["Set-Cookie"] and "SameSite=Strict" in hdr["Set-Cookie"]
        csrf=json.loads(raw_signup)["csrf"]
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date()
        obj={"name":"Fictional customer","phone":"+12025550103","joined":(d-timedelta(days=3)).isoformat(),"expiry":d.isoformat(),"consent":True,"schedule":list(range(7))}
        record=req(c,url,"/api/customers",obj,csrf)
        req(c,url,"/api/attendance",{"id":record["id"],"day":d.isoformat(),"status":"present"},csrf)
        assert req(c,url,"/api/scan",{},csrf)["created"]>=0
        dash=req(c,url,"/api/dashboard")
        assert not dash["provider_ready"] and dash["customers"][0]["name"]=="Fictional customer"
        assert len(dash["outbox"])>0
        for action in ["prepare","manual","cloud"]:
            req(c,url,"/api/outbox",{"id":dash["outbox"][0]["id"],"action":action,"confirm":True},csrf,code=400)
        req(c,url,"/api/settings",{},csrf="wrong",code=403)
        other=client()
        cafe=req(other,url,"/api/signup",{"name":"Fictional Cafe","kind":"cafe","email":"cafe@example.invalid","password":"Synthetic-password-123!"})
        assert not req(other,url,"/api/dashboard")["customers"]
        req(other,url,"/api/customer/delete",{"id":record["id"]},cafe["csrf"],code=404)
        req(c,url,"/api/logout",{},csrf)
        assert req(c,url,"/api/me")["business"] is None
        # Actual executable rendered in a headless browser; no desktop browser disturbed.
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as p:
            try: browser=p.chromium.launch()
            except Exception: browser=p.chromium.launch(channel="msedge")
            page=browser.new_page(viewport={"width":1440,"height":900})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url)
            expect(page.get_by_role("heading",name="Sign in to your workspace.")).to_be_visible()
            page.get_by_label("Email").fill("fit@example.invalid")
            page.get_by_label("Password").fill("Synthetic-password-123!")
            page.get_by_role("button",name="Sign in").click()
            expect(page.get_by_role("heading",name="Overview",exact=True)).to_be_visible()
            page.get_by_role("button",name="Customers",exact=False).click()
            expect(page.get_by_text("Fictional customer",exact=True)).to_be_visible()
            page.get_by_role("button",name="Automations",exact=False).click()
            expect(page.get_by_text("Windows Local Edition: outbound WhatsApp and manual sending are disabled.",exact=False)).to_be_visible()
            assert page.get_by_role("button",name="Open WhatsApp",exact=False).count()==0
            assert page.get_by_role("button",name="Send by API",exact=False).count()==0
            page.set_viewport_size({"width":390,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors,errors
            browser.close()
        print("First launch, clean DB, assets and browser UI, custom cookie, tenant isolation, CSRF/Host/Origin, attendance, queued reminders, disabled outbound: PASS")
    with running(env) as url:
        fresh=client()
        login=req(fresh,url,"/api/login",{"email":"fit@example.invalid","password":"Synthetic-password-123!"})
        dash=req(fresh,url,"/api/dashboard")
        assert dash["customers"][0]["name"]=="Fictional customer"
        assert dash["attendance"][0]["status"]=="present"
        assert not any(m["state"] in ("sent","sending") for m in dash["outbox"])
        assert not Path(env["LOCALENGAGE_DB"]).exists()
        print("Restart persisted account/customer/attendance and no actual delivery: PASS")
print("Windows packaged executable smoke and browser tests passed.")

