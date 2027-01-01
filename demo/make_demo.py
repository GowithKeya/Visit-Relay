from pathlib import Path
import argparse, ast, hashlib, os, re, shutil, subprocess, sys
src=Path(__file__).resolve().parents[1]
args=argparse.ArgumentParser(description='Create a fresh, entirely synthetic demo workspace.')
args.add_argument('--destination',type=Path,default=src.parent/'VisitRelay-Demo')
dst=args.parse_args().destination.resolve()
if dst.name!='VisitRelay-Demo':raise SystemExit('Destination folder must be named VisitRelay-Demo.')
if dst.exists():raise SystemExit('Destination already exists; refusing to overwrite it.')
if src==dst or src in dst.parents:raise SystemExit('Choose a separate sibling or other demo location, not inside application source.')
files=['server.py','web/index.html','web/app.js','web/styles.css','web/Visit-Relay-Logo.png']
data={f:(src/f).read_bytes() for f in files}
assert all(hashlib.sha256((src/f).read_bytes()).digest()==hashlib.sha256(data[f]).digest() for f in files),'Source changed during snapshot; retry later.'
script=data['server.py'].decode('utf-8-sig').replace('\r\n','\n')
def change(a,b):
    global script
    if script.count(a)!=1:raise RuntimeError('Unexpected server source: '+a[:100])
    script=script.replace(a,b)
change("DB = Path(os.environ.get('LOCALENGAGE_DB', str(DEFAULT_DATA / 'engage.sqlite3')))","DB = ROOT / 'data' / 'visit-relay-demo.sqlite3' # permanently isolated synthetic data")
change("def provider_ready(b):","def provider_ready(b):\n    return False  # Demo can never enable external delivery, regardless of environment.")
change("def provider_send(c,b,item):","def provider_send(c,b,item):\n    raise ProviderRejected('Synthetic demo: external delivery is disabled.')")
# Cookie host scoping does not include ports; isolate cookie name to avoid interfering with 8075.
assert script.count("session=")==3
script=script.replace("session=","visitrelay_demo_session=")
change("                    act=x.get('action');cust=owned(c,bid,item['customer_id'])","                    act=x.get('action');cust=owned(c,bid,item['customer_id'])\n                    if act not in ('cancel',): return self.send(403,{'error':'Synthetic demo: message sending is disabled.'})")
change("                if path in ('/api/signup','/api/login'):","                if path=='/api/signup': return self.send(403,{'error':'Use the provided synthetic demo login.'})\n                if path in ('/api/signup','/api/login'):")
# Recognizable health marker, same functional API.
change("if path=='/health': return self.send(200,{'status':'ok'})","if path=='/health': return self.send(200,{'status':'ok','mode':'synthetic-demo','outbound_disabled':True})")
change("p.add_argument('--port',type=int,default=8075)","p.add_argument('--port',type=int,default=8076)")
ast.parse(script)
js=data['web/app.js'].decode('utf-8-sig').replace('\r\n','\n')
a=js.index("if(a==='whatsapp'){")
b=js.index("\nb.disabled=true;",a)
js=js[:a]+"if(a==='whatsapp'){toast('External delivery disabled in this synthetic demo.',true);return}"+js[b:]
a=js.index("(m.consent&&!data.hosted?'<button",js.index('function outbox()'))
b=js.index("+'<button data-id=",a)
js=js[:a]+"''"+js[b:]
# Remove any direct delivery handler names from delegated action list; server also rejects them.
js=js.replace("['cancel','manual','cloud','reconcile_sent','reconcile_failed','reconcile_cancel'].includes(a)","['cancel'].includes(a)")
js=js.replace("Live API is not configured. Review the message, then open WhatsApp to send it yourself. No messages are sent automatically.","Synthetic demo only. All message sending and WhatsApp links are disabled.")
js=js.replace("WhatsApp Cloud API configured. Send only after checking the recipient and template.","Synthetic demo only. All message sending and WhatsApp links are disabled.")
js=js.replace("Database is stored locally. WhatsApp Cloud API: ","Synthetic data is isolated locally. WhatsApp Cloud API: ")
js=js.replace("No background API delivery. See README for approved template configuration.","Outbound delivery is permanently disabled in this demo.")
assert 'https://wa.me/' not in js
html=data['web/index.html'].decode('utf-8-sig').replace('\r\n','\n')
html=html.replace('Visit Relay · Customer engagement','Visit Relay • Synthetic business demos').replace('WELCOME TO VISIT RELAY','VISIT RELAY / SYNTHETIC DEMO')
html=html.replace('<i>Le</i><span>local<span class="lime">engage.</span></span>','<i>VR</i><span>visit<span class="lime">relay.</span></span>')
html=html.replace('LOCALENGAGE / CUSTOMER OPERATIONS','VISIT RELAY / SYNTHETIC DEMO')
html=html.replace('CUSTOMER EXPERIENCE</span>','SYNTHETIC DATA · OUTBOUND DISABLED</span>')
html=html.replace('Local workspace. No information is sent to a cloud service unless you explicitly configure and use one.','Synthetic demo only. All names and contact details are invented. Do not enter real customer information.')
html=html.replace('No account? Create a workspace','Synthetic demo account only').replace('id="auth-toggle" class="text-button"','id="auth-toggle" class="text-button" hidden')
html=html.replace('Your business, your customers, one place.</p>','Choose one of nine synthetic industry workspaces. Outbound delivery is disabled.</p>')
html=html.replace('Local workspace</span>','Demo workspace</span>')
html=html.replace('placeholder="owner@business.com"','placeholder="demo@visitrelay.invalid"')
accounts=[('Gym','demo'),('Café','cafe'),('Salon / barbershop','salon'),('Yoga / dance','yoga'),('Coaching','coaching'),('Spa / wellness','spa'),('Pet grooming','pet'),('Restaurant','restaurant'),('Clinic admin only','clinic')]
options='<option value="">Choose demo account</option>'+''.join('<option value="'+key+'@visitrelay.invalid">'+label+'</option>' for label,key in accounts)
html=html.replace('<form id="auth-form">','<div class="notice"><b>Synthetic demo access</b><br>All workspaces share the test-only password VisitRelay-Demo-2027!</div><label>Demo workspace<select id="demo-account">'+options+'</select></label><form id="auth-form">',1)
js+="\n// Demo-only login convenience: never applies to a real business account.\n$('#demo-account').addEventListener('change',e=>{if(!e.target.value)return;$('#auth-form').elements.email.value=e.target.value;$('#auth-form').elements.password.value='VisitRelay-Demo-2027!';});\n"
html=html.replace('YOUR DATA STAYS YOURS','SYNTHETIC DATA ONLY')
dst.mkdir(parents=True)
(dst/'web').mkdir()
for f,body in [('server.py',script),('web/app.js',js),('web/index.html',html),('web/styles.css',data['web/styles.css'].decode('utf-8-sig').replace('\r\n','\n'))]:
    (dst/f).write_text(body,encoding='utf-8',newline='\n')
(dst/'web'/'Visit-Relay-Logo.png').write_bytes(data['web/Visit-Relay-Logo.png'])
for name in ('seed_demo.py','seed_more_demo.py','Start-VisitRelay-Demo.cmd','DEMO-README.md'):
    shutil.copyfile(src/'demo'/name,dst/name)
(dst/'.gitignore').write_text('data/\n__pycache__/\n*.log\n.env\n',encoding='utf-8')
env=dict(os.environ);env['WHATSAPP_ENABLE']='0'
for seed in ('seed_demo.py','seed_more_demo.py'):
    subprocess.run([sys.executable,'-B',seed],cwd=dst,env=env,check=True)
print('Fresh synthetic demo created at',dst)
print('Launch via Start-VisitRelay-Demo.cmd or python -B server.py --port 8076.')
