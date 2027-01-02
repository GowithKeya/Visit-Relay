"""Optional browser smoke test. Requires Playwright; uses test database only."""
import os, shutil, sys, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parent

with tempfile.TemporaryDirectory(prefix='localengage-browser-') as td:
    env=dict(os.environ);env['LOCALENGAGE_DB']=str(Path(td)/'browser.sqlite3');env['WHATSAPP_ENABLE']='0'
    proc=subprocess.Popen([sys.executable,'-B','server.py','--port','0','--no-scheduler'],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
    try:
        ready=proc.stdout.readline().strip()
        assert ready.startswith('LocalEngage ready:'),ready
        url=ready.split(' ',2)[2]
        with sync_playwright() as p:
            try: browser=p.chromium.launch()
            except Exception:
                executable=shutil.which('chromium') or shutil.which('google-chrome')
                browser=p.chromium.launch(executable_path=executable) if executable else p.chromium.launch(channel='msedge')
            page=browser.new_page(viewport={'width':1440,'height':900})
            errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(url)
            expect(page.get_by_role('heading',name='Sign in to your workspace.')).to_be_visible()
            page.get_by_role('button',name='No account? Create a workspace').click()
            page.get_by_label('Business name').fill('Synthetic Fitness')
            page.get_by_label('Email').fill('browser@example.invalid')
            page.get_by_label('Password').fill('browser-test-password!')
            page.get_by_role('button',name='Create account').click()
            expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            page.get_by_role('button',name='Add customer').click()
            page.get_by_label('Full name').fill('<img src=x onerror=alert(1)>')
            page.get_by_label('Phone (with country code)').fill('+12025550104')
            page.get_by_role('button',name='Save customer').click()
            expect(page.get_by_text('Customer saved.')).to_be_visible()
            page.get_by_role('button',name='Customers',exact=False).click()
            expect(page.get_by_text('<img src=x onerror=alert(1)>',exact=True)).to_be_visible()
            assert page.locator('#content img').count()==0,'Customer name injected HTML'
            page.get_by_role('button',name='Chatbot').click()
            page.get_by_role('button',name='Opening hours?').click()
            expect(page.locator('.bubble').last).to_contain_text('Mon-Sat')
            page.get_by_role('button',name='Overview').click()
            expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible()
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),'Mobile page has horizontal overflow'
            # Check salon appointments + clinic privacy + logo upload/remove + mobile layout
            page.set_viewport_size({'width':1440,'height':900})
            page.get_by_role('button',name='Sign out').click()
            page.get_by_role('button',name='No account? Create a workspace').click()
            expect(page.locator('#signup-kind option')).to_have_count(9)
            page.get_by_label('Business name').fill('Glow Salon')
            page.locator('#signup-kind').select_option('salon')
            page.get_by_label('Email').fill('salon-ui@example.invalid')
            page.get_by_label('Password').fill('salon-test-password!')
            page.get_by_role('button',name='Create account').click()
            expect(page.get_by_role('button',name='Appointments')).to_be_visible()
            page.get_by_role('button',name='Add customer').click()
            page.get_by_label('Full name').fill('Priya')
            page.get_by_label('Phone (with country code)').fill('+12025550199')
            page.get_by_role('button',name='Save customer').click()
            page.get_by_role('button',name='Appointments').click()
            expect(page.get_by_role('button',name='+ Schedule')).to_be_visible()
            page.get_by_role('button',name='+ Schedule').click()
            expect(page.get_by_text('Appointment scheduled.')).to_be_visible()
            # Logo upload & remove in Settings
            page.get_by_role('button',name='Settings').click()
            png_path=Path(td)/'logo.png'
            import struct, zlib
            def _ck(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
            png_path.write_bytes(b'\x89PNG\r\n\x1a\n'+_ck(b'IHDR',struct.pack('>IIBBBBB',4,4,8,2,0,0,0))+_ck(b'IDAT',zlib.compress(b'\x00'*(4*3+1)*4))+_ck(b'IEND',b''))
            page.locator('#settings-logo').set_input_files(str(png_path))
            expect(page.get_by_text('Logo updated.')).to_be_visible()
            expect(page.locator('#biz-avatar img')).to_be_visible()
            expect(page.locator('#header-avatar img')).to_be_visible()
            page.get_by_role('button',name='Remove logo').click()
            expect(page.get_by_text('Logo removed.')).to_be_visible()
            expect(page.locator('#biz-avatar img')).to_have_count(0)
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),'Mobile salon settings overflow'
            page.get_by_role('button',name='Appointments').click()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),'Mobile salon appointments overflow'
            # Exercise the actual browser request wrapper, not a mock replacement.
            # Simulate a stalled HTTP call with a short test-only timeout.
            bounded=page.evaluate('''async () => {
                const nativeFetch=window.fetch, nativeTimer=window.setTimeout;
                let calls=0, aborted=0, error='';
                window.setTimeout=(fn,ms,...args)=>nativeTimer(fn,ms===API_TIMEOUT_MS?15:ms,...args);
                window.fetch=(url,opt)=>{
                    calls++;
                    return new Promise((resolve,reject)=>opt.signal.addEventListener('abort',()=>{
                        aborted++;
                        reject(new DOMException('Aborted','AbortError'));
                    },{once:true}));
                };
                try { await api('scan',{}); }
                catch (e) { error=e.message; }
                finally { window.fetch=nativeFetch; window.setTimeout=nativeTimer; }
                return {calls,aborted,error};
            }''')
            assert bounded['calls']==1 and bounded['aborted']==1, bounded
            assert 'Refresh and check the result before trying again' in bounded['error'], bounded
            invalid=page.evaluate('''async () => {
                const nativeFetch=window.fetch;
                window.fetch=async()=>new Response('<html>unavailable</html>',{status:503});
                try { await api('dashboard'); return ''; }
                catch (e) { return e.message; }
                finally { window.fetch=nativeFetch; }
            }''')
            assert 'Unexpected server response' in invalid, invalid
            assert not errors,errors
            browser.close()
        print('Browser end-to-end: signup (9 types), gym, salon appointments, logo upload/remove, escaped HTML, chatbot and mobile overflow checks passed.')
    finally:
        proc.terminate();proc.wait(timeout=10);proc.stdout.close()
