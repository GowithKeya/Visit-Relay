"""Add eight synthetic industry workspaces to the existing isolated gym demo."""
from pathlib import Path
from datetime import date,timedelta
import random,secrets,json,hashlib
import server
ROOT=Path(__file__).resolve().parent
assert ROOT.name=='VisitRelay-Demo' and server.DB==ROOT/'data'/'visit-relay-demo.sqlite3'
assert server.DB.is_file() and not server.provider_ready({'id':1})
TODAY=server.today()
def same_occasion(age):
    yr=TODAY.year-age
    while True:
        try:return TODAY.replace(year=yr)
        except ValueError:yr-=1
m=TODAY.month-6;y=TODAY.year
if m<=0:m+=12;y-=1
START=date(y,m,1)
rng=random.Random(7212027)
password='VisitRelay-Demo-2027!'
specs=[
('cafe','cafe@visitrelay.invalid','Visit Relay Daily Brew Café','Mon-Sun 8am-9pm','Sample coffee and bakery menu. Loyalty: points redeemable for drinks.','Enjoy a complimentary sample pastry with your next coffee.',['Cappuccino','Fresh pastry','Iced latte']),
('salon','salon@visitrelay.invalid','Visit Relay Studio Salon','Tue-Sun 10am-8pm','Sample haircut ₹500, styling ₹800, bookings by appointment.','Book your next visit for a synthetic welcome offer.',['Haircut','Styling','Trim','Beard grooming']),
('spa','spa@visitrelay.invalid','Visit Relay Calm Spa','Mon-Sun 10am-8pm','Sample relaxation service pricing and bookings available from reception.','Ask about a sample return-visit package.',['Relaxation session','Spa booking','Wellness session']),
('pet_grooming','pet@visitrelay.invalid','Visit Relay Paws Grooming','Mon-Sat 9am-7pm','Sample grooming packages by appointment.','Book your next grooming slot.',['Bath and brush','Grooming','Nail trim']),
('yoga','yoga@visitrelay.invalid','Visit Relay Flow Yoga','Mon-Sat 6am-8pm','Sample monthly class pass ₹1,200. Morning and evening batches.','Try a sample complimentary class.',['Morning flow','Evening class','Weekend class']),
('coaching','coaching@visitrelay.invalid','Visit Relay Apex Coaching','Mon-Sat 9am-7pm','Sample adult learning batches and fee renewal information.','Ask about an adult learning session.',['Math workshop','Language session','Coding workshop']),
('restaurant','restaurant@visitrelay.invalid','Visit Relay Spice Bistro','Mon-Sun 11am-10pm','Sample menu and loyalty offers; reservations by reception.','Sample return-visit menu offer.',['Lunch','Dinner','Weekend visit']),
('clinic','clinic@visitrelay.invalid','Visit Relay Clinic Reception','Mon-Sat 9am-6pm','','',['Appointment']),
]
first=['Amara','Rohan','Nisha','Ayan','Sana','Rishi','Tara','Kiran','Arjun','Maya','Nikhil','Ira','Varun','Diya','Asha','Kabir','Neha','Vikram','Ishaan','Meera','Kavya','Vivek','Anika','Dev','Samar','Leena','Mihir','Ananya','Aditi','Rehan']
last=['Rao','Shah','Mehta','Kapoor','Desai','Verma','Joshi','Sethi','Malhotra','Khanna','Sen','Nair','Bose','Sharma','Jain','Iyer','Saxena','Chawla','Suri','Bhatia']
areas=['212','312','415']
def stamp(d):return d.isoformat()+'T09:00:00+05:30'
def gym_digest(c,bid):
    # Synthetic data only. Compare exact rows before/after; do not output customer details.
    h=hashlib.sha256()
    for table in ('businesses','customers','attendance','outbox','consent_events','appointments','chats'):
        field='id' if table=='businesses' else 'business_id'
        order='customer_id,day' if table=='attendance' else 'id'
        for row in c.execute(f'SELECT * FROM {table} WHERE {field}=? ORDER BY {order}',(bid,)):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()
server.setup()
with server.connect() as c:
    gym=c.execute("SELECT id FROM businesses WHERE email='demo@visitrelay.invalid' AND kind='gym'").fetchone()
    assert gym,'Existing gym demo is missing.'
    before=gym_digest(c,gym[0])
    gym_counts=tuple(c.execute('SELECT (SELECT COUNT(*) FROM customers WHERE business_id=?),(SELECT COUNT(*) FROM attendance WHERE business_id=?),(SELECT COUNT(*) FROM outbox WHERE business_id=? AND state="pending")',(gym[0],gym[0],gym[0])).fetchone())
    for j,(kind,email,name,hours,faq,offer,services) in enumerate(specs):
        old=c.execute('SELECT id,kind FROM businesses WHERE email=?',(email,)).fetchone()
        if old:
            assert old['kind']==kind
            continue
        cfg=server.type_cfg(kind);salt=secrets.token_hex(16)
        bid=c.execute('INSERT INTO businesses(name,kind,email,password,salt,hours,address,faq,offer,cutoff,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (name,kind,email,server.digest(password,salt),salt,hours,'Fictional sample location, Delhi NCR',faq,offer,21,stamp(START-timedelta(days=60)))).lastrowid
        for i in range(30):
            person=f'{first[i]} {last[(i+j*3)%len(last)]}'
            k=j*30+i
            phone=f'+1{areas[k//100]}55501{k%100:02d}'
            joined=START-timedelta(days=rng.randint(2,150)) if i<24 else START+timedelta(days=rng.randint(0,max(0,(TODAY-START).days-60)))
            consent=i%8!=7
            birthday=None if kind=='clinic' else same_occasion(24) if i==0 else date(rng.randint(1980,2004),rng.randint(1,12),rng.randint(1,28))
            anniversary=None if kind=='clinic' or i%9 else (same_occasion(2) if i==0 else date(2022,rng.randint(1,12),rng.randint(1,28)))
            expiry=None
            if cfg['has_expiry']:
                expiry=TODAY+timedelta(days=i if i<8 else rng.randint(15,150))
            week=set(rng.sample(range(7),rng.choice([3,4,5]))) if cfg['has_schedule'] else set()
            if cfg['has_schedule'] and i<6:week.add(TODAY.weekday())
            notes='' if kind=='clinic' else 'Synthetic demo | '+rng.choice(services)
            points=rng.choice([0,20,50,80,120,160,240,350,500]) if cfg['has_loyalty'] else 0
            last_visit=None
            if cfg['has_loyalty']:
                last_visit=(TODAY-timedelta(days=(35+i%15 if i<9 else rng.randint(0,25)))).isoformat()
            cid=c.execute('INSERT INTO customers(business_id,name,phone,birthday,anniversary,joined,consent,consent_at,schedule,expiry,notes,points,last_visit) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (bid,person,phone,birthday.isoformat() if birthday else None,anniversary.isoformat() if anniversary else None,joined.isoformat(),int(consent),stamp(joined) if consent else None,','.join(map(str,sorted(week))),expiry.isoformat() if expiry else None,notes,points,last_visit)).lastrowid
            c.execute('INSERT INTO consent_events(business_id,customer_id,consent,source,created) VALUES(?,?,?,?,?)',(bid,cid,int(consent),'synthetic-demo',stamp(joined)))
            if cfg['has_attendance']:
                d=max(START,joined); records=[]
                while d<=TODAY:
                    if d.weekday() in week:
                        r=rng.random()
                        status='off' if r<.08 else 'present' if r<(.84 if i<18 else .57) else 'absent'
                        if d==TODAY and i<6:status=('present','present','present','absent','off','absent')[i]
                        records.append((bid,cid,d.isoformat(),status))
                    d+=timedelta(days=1)
                c.executemany('INSERT INTO attendance(business_id,customer_id,day,status) VALUES(?,?,?,?)',records)
            if cfg['has_appointments']:
                # Past bookings with varied statuses. Every title is administrative only in clinics.
                for n in range(rng.randint(1,3)):
                    d=TODAY-timedelta(days=(38+i%18+n*14 if i<10 else 5+n*18+i%12))
                    if d<joined:continue
                    status='completed' if n==0 or rng.random()<.78 else rng.choice(['cancelled','no_show'])
                    c.execute('INSERT INTO appointments(business_id,customer_id,title,starts_at,duration_min,status,notes,created) VALUES(?,?,?,?,?,?,?,?)',
                        (bid,cid,'Appointment' if kind=='clinic' else rng.choice(services),d.isoformat()+f'T{9+i%8:02d}:00',rng.choice([20,30,45,60]),status,'',stamp(d-timedelta(days=2))))
                if i>=10:
                    d=TODAY+timedelta(days=1 if i<22 else rng.randint(2,12))
                    c.execute('INSERT INTO appointments(business_id,customer_id,title,starts_at,duration_min,status,notes,created) VALUES(?,?,?,?,?,?,?,?)',
                        (bid,cid,'Appointment' if kind=='clinic' else rng.choice(services),d.isoformat()+f'T{9+i%8:02d}:30',rng.choice([20,30,45,60]),'scheduled','',server.timestamp()))
            if cfg['has_attendance'] or cfg['has_appointments']:
                server.recompute_last_visit(c,bid,cid)
        b=server.row(c,'SELECT * FROM businesses WHERE id=?',(bid,))
        server.scan(c,b)
        # Clinic has no persisted question text or clinical data.
        if kind!='clinic':
            for msg in ['What are your opening hours?','Where are you located?','How do I book?']:
                c.execute('INSERT INTO chats(business_id,input,reply,created) VALUES(?,?,?,?)',(bid,msg,server.bot_reply(b,msg),server.timestamp()))
    assert gym_digest(c,gym[0])==before,'Existing gym rows unexpectedly changed.'
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    results=server.rows(c,"""SELECT b.name,b.kind,b.email,
        (SELECT COUNT(*) FROM customers c WHERE c.business_id=b.id) customers,
        (SELECT COUNT(*) FROM attendance a WHERE a.business_id=b.id) attendance,
        (SELECT COUNT(*) FROM appointments a WHERE a.business_id=b.id) appointments,
        (SELECT COALESCE(SUM(points),0) FROM customers c WHERE c.business_id=b.id) points,
        (SELECT COUNT(*) FROM outbox o WHERE o.business_id=b.id AND o.state='pending') pending
        FROM businesses b ORDER BY b.id""")
    assert len(results)==9
    assert all(r['customers']==30 for r in results if r['kind']!='gym')
    assert not c.execute("SELECT 1 FROM outbox WHERE state='sent' LIMIT 1").fetchone()
    assert not c.execute("SELECT 1 FROM customers WHERE business_id=(SELECT id FROM businesses WHERE kind='clinic') AND (birthday IS NOT NULL OR anniversary IS NOT NULL OR notes!='') LIMIT 1").fetchone()
    assert not c.execute("SELECT 1 FROM appointments WHERE business_id=(SELECT id FROM businesses WHERE kind='clinic') AND (title!='Appointment' OR notes!='') LIMIT 1").fetchone()
    assert not c.execute("SELECT 1 FROM chats WHERE business_id=(SELECT id FROM businesses WHERE kind='clinic') LIMIT 1").fetchone()
stats={'gym_preserved':True,'gym_counts_before':gym_counts,'workspaces':results}
(ROOT/'all-demo-summary.json').write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(stats,indent=2,ensure_ascii=True))
