"""Seed the isolated Visit Relay demo with reproducible, fictional data only."""
from pathlib import Path
from datetime import date, timedelta
import random, secrets, json
import server

ROOT=Path(__file__).resolve().parent
assert ROOT.name=='VisitRelay-Demo' and server.DB==ROOT/'data'/'visit-relay-demo.sqlite3', 'Refusing to seed non-demo workspace.'
assert server.provider_ready({'id':1}) is False
EMAIL='demo@visitrelay.invalid'
PASSWORD='VisitRelay-Demo-2027!'
BUSINESS='Visit Relay Demo Fitness'
TODAY=server.today()
def same_occasion(age):
    yr=TODAY.year-age
    while True:
        try:return TODAY.replace(year=yr)
        except ValueError:yr-=1
m=TODAY.month-6;y=TODAY.year
if m<=0:m+=12;y-=1
START=date(y,m,1)
rng=random.Random(20270101)
first=['Aarav','Ishaan','Vihaan','Arjun','Kabir','Aditya','Rohan','Dev','Kunal','Samar','Ananya','Diya','Ira','Meera','Naina','Riya','Sana','Tara','Aditi','Kavya']
last=['Sharma','Mehta','Kapoor','Rao','Verma']
names=[f'{a} {b}' for a in first for b in last]
rng.shuffle(names)
def stamp(d):return d.isoformat()+'T09:00:00+05:30'
server.setup()
with server.connect() as c:
    count=c.execute('SELECT COUNT(*) FROM businesses').fetchone()[0]
    if count:
        b=c.execute('SELECT id FROM businesses WHERE email=?',(EMAIL,)).fetchone()
        if not b:raise RuntimeError('Demo DB is not empty and has no expected sample account; refusing to overwrite.')
        print('Demo already seeded; preserving any user changes.')
        raise SystemExit(0)
    salt=secrets.token_hex(16)
    bid=c.execute('INSERT INTO businesses(name,kind,email,password,salt,hours,address,faq,offer,cutoff,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (BUSINESS,'gym',EMAIL,server.digest(PASSWORD,salt),salt,'Monday-Saturday 6 AM–10 PM; Sunday 8 AM–6 PM','Fictional fitness studio, New Delhi (sample location only)','Sample membership: ₹1,500/month, ₹4,000/quarter, personal training by appointment. Ask our team about group sessions.','Enjoy a complimentary demo training session on your next visit.',21,stamp(START-timedelta(days=90)))).lastrowid
    rows=[]
    for i,name in enumerate(names):
        # Reserved fictional NANP 202-555-0100–0199; no real phone numbers.
        phone=f'+120255501{i:02d}'
        joined=START-timedelta(days=rng.randint(1,200)) if i<72 else START+timedelta(days=rng.randint(0,(TODAY-START).days))
        if i<14: expiry=TODAY+timedelta(days=i%8)
        elif i<22:expiry=TODAY-timedelta(days=rng.randint(2,45))
        elif i<36:expiry=TODAY+timedelta(days=rng.randint(8,30))
        else:expiry=TODAY+timedelta(days=rng.randint(31,330))
        if expiry<joined:expiry=joined+timedelta(days=30)
        consent=(i<14 or i%9!=0)
        if i<3:birthday=same_occasion(21+i*3)
        else:
            yy=rng.randint(1978,2006);mm=rng.randint(1,12);birthday=date(yy,mm,rng.randint(1,28))
        anniversary=same_occasion(3) if i==3 else (date(rng.randint(2018,2025),rng.randint(1,12),rng.randint(1,28)) if i%6==0 else None)
        week_set=set(rng.sample(range(7),rng.choice([3,4,4,5,5,6])))
        if i<12:week_set.add(TODAY.weekday())
        adherence=.85 if i<55 else .62 if i<83 else .34
        notes=('Synthetic sample | '+('Regular member' if i<55 else 'Variable schedule' if i<83 else 'Occasional member')+' | '+rng.choice(['Strength focus','General fitness','Group classes','Evening workouts','Morning workouts']))
        cid=c.execute('INSERT INTO customers(business_id,name,phone,birthday,anniversary,joined,consent,consent_at,schedule,expiry,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (bid,name,phone,birthday.isoformat(),anniversary.isoformat() if anniversary else None,joined.isoformat(),int(consent),stamp(joined) if consent else None,','.join(map(str,sorted(week_set))),expiry.isoformat(),notes)).lastrowid
        c.execute('INSERT INTO consent_events(business_id,customer_id,consent,source,created) VALUES(?,?,?,?,?)',(bid,cid,int(consent),'synthetic-demo',stamp(joined)))
        d=max(START,joined);end=min(TODAY,expiry);last_visit=None
        while d<=end:
            scheduled=d.weekday() in week_set
            if scheduled:
                r=rng.random()
                if d==TODAY and i<12:
                    status='present' if i<5 else 'absent' if i<9 else 'off'
                elif r<.065:status='off'
                elif r<.065+adherence*.935:status='present'
                else:status='absent'
            elif rng.random()<.035:status='present'
            else:d+=timedelta(days=1);continue
            rows.append((bid,cid,d.isoformat(),status))
            if status=='present':last_visit=d.isoformat()
            d+=timedelta(days=1)
        c.execute('UPDATE customers SET last_visit=? WHERE id=? AND business_id=?',(last_visit,cid,bid))
    c.executemany('INSERT INTO attendance(business_id,customer_id,day,status) VALUES(?,?,?,?)',rows)
    b=server.row(c,'SELECT * FROM businesses WHERE id=?',(bid,))
    queued=server.scan(c,b)
    for msg in ['What time do you open?','How much is a monthly membership?','Where is your gym?','Do you have an offer?']:
        c.execute('INSERT INTO chats(business_id,input,reply,created) VALUES(?,?,?,?)',(bid,msg,server.bot_reply(b,msg),server.timestamp()))
with server.connect() as c:
    total=c.execute('SELECT COUNT(*) FROM customers WHERE business_id=?',(bid,)).fetchone()[0]
    historical=c.execute('SELECT MIN(day),MAX(day),COUNT(*) FROM attendance WHERE business_id=?',(bid,)).fetchone()
    summary=server.rows(c,"SELECT substr(day,1,7) month, SUM(status='present') present, SUM(status='absent') absent, SUM(status='off') planned_off, COUNT(*) total FROM attendance WHERE business_id=? GROUP BY month ORDER BY month",(bid,))
    current=server.rows(c,'SELECT status,COUNT(*) total FROM attendance WHERE business_id=? AND day=? GROUP BY status',(bid,TODAY.isoformat()))
    pending=server.rows(c,"SELECT kind,COUNT(*) total FROM outbox WHERE business_id=? AND state='pending' GROUP BY kind",(bid,))
    opted=c.execute('SELECT SUM(consent) FROM customers WHERE business_id=?',(bid,)).fetchone()[0]
    expiring=c.execute('SELECT COUNT(*) FROM customers WHERE business_id=? AND expiry BETWEEN ? AND ?',(bid,TODAY.isoformat(),(TODAY+timedelta(days=7)).isoformat())).fetchone()[0]
    assert total==100 and historical[0]==START.isoformat() and historical[1]==TODAY.isoformat()
    assert not c.execute("SELECT COUNT(*) FROM outbox WHERE state='sent'").fetchone()[0]
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    stats={'workspace':BUSINESS,'profiles':total,'opted_in':opted,'expiring_next_7_days':expiring,'first_attendance':historical[0],'last_attendance':historical[1],'attendance_records':historical[2],'today':current,'monthly':summary,'pending_reminders':pending}
print(json.dumps(stats,indent=2))
(ROOT/'demo-summary.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
