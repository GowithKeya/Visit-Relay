"""LocalEngage: dependency-free local CRM and customer engagement backend."""
import argparse
import base64
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import socket
import struct
import threading
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent
DEFAULT_DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'LocalEngage'
DB = Path(os.environ.get('LOCALENGAGE_DB', str(DEFAULT_DATA / 'engage.sqlite3')))
IST = timezone(timedelta(hours=5, minutes=30))
SESSION_HOURS = 12
MAX_BODY = 64 * 1024
MAX_LOGO_BYTES = 256 * 1024
MAX_LOGO_BODY = 512 * 1024
MAX_LOGO_DIM = 1024
WEEKDAYS = ('Mon','Tue','Wed','Thu','Fri','Sat','Sun')
KINDS = ('birthday','missed','renewal','return','anniversary','appointment','rebook')

BUSINESS_TYPES = {
    'gym': {
        'label': 'Gym / fitness studio',
        'subtitle': 'Fitness workspace',
        'mode': 'attendance',
        'activity_label': 'Attendance',
        'secondary_activity_label': None,
        'summary_metric': 'Present today',
        'summary_hint': 'Recorded check-ins',
        'hero_focus': 'attendance and renewals',
        'schedule_label': 'Scheduled workout days',
        'expiry_label': 'Membership expiry',
        'has_schedule': True,
        'has_expiry': True,
        'has_attendance': True,
        'has_loyalty': False,
        'has_appointments': False,
        'rebook_days': None,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Track daily attendance, planned rest days, missed-workout alerts and membership renewals.',
    },
    'cafe': {
        'label': 'Café / coffee shop',
        'subtitle': 'Café workspace',
        'mode': 'loyalty',
        'activity_label': 'Loyalty',
        'secondary_activity_label': None,
        'summary_metric': 'Loyalty points',
        'summary_hint': 'Points across customers',
        'hero_focus': 'loyalty and repeat visits',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': True,
        'has_appointments': False,
        'rebook_days': None,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Track visits, loyalty points, redemptions and 30-day repeat-visit offers.',
    },
    'salon': {
        'label': 'Salon / barbershop',
        'subtitle': 'Salon workspace',
        'mode': 'appointments',
        'activity_label': 'Appointments',
        'secondary_activity_label': None,
        'summary_metric': 'Upcoming bookings',
        'summary_hint': 'Scheduled appointments',
        'hero_focus': 'appointments and rebooking',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': False,
        'has_appointments': True,
        'rebook_days': 28,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Manage your appointment calendar, reminders and 28-day rebooking prompts.',
    },
    'yoga': {
        'label': 'Yoga / dance studio',
        'subtitle': 'Studio workspace',
        'mode': 'attendance',
        'activity_label': 'Attendance',
        'secondary_activity_label': None,
        'summary_metric': 'Present today',
        'summary_hint': 'Class check-ins',
        'hero_focus': 'class attendance and renewals',
        'schedule_label': 'Scheduled class days',
        'expiry_label': 'Membership expiry',
        'has_schedule': True,
        'has_expiry': True,
        'has_attendance': True,
        'has_loyalty': False,
        'has_appointments': False,
        'rebook_days': None,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Track class schedules, attendance, rest days and membership renewals.',
    },
    'coaching': {
        'label': 'Coaching centre',
        'subtitle': 'Coaching workspace',
        'mode': 'attendance',
        'activity_label': 'Attendance',
        'secondary_activity_label': 'Sessions',
        'summary_metric': 'Present today',
        'summary_hint': 'Class attendance',
        'hero_focus': 'attendance, sessions and fee renewals',
        'schedule_label': 'Scheduled batch days',
        'expiry_label': 'Fee renewal date',
        'has_schedule': True,
        'has_expiry': True,
        'has_attendance': True,
        'has_loyalty': False,
        'has_appointments': True,
        'rebook_days': None,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Track class attendance, upcoming sessions and fee renewal dates (no academic grading).',
    },
    'spa': {
        'label': 'Spa / wellness',
        'subtitle': 'Spa workspace',
        'mode': 'appointments',
        'activity_label': 'Appointments',
        'secondary_activity_label': None,
        'summary_metric': 'Upcoming bookings',
        'summary_hint': 'Scheduled treatments',
        'hero_focus': 'bookings and rebooking',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': False,
        'has_appointments': True,
        'rebook_days': 35,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Manage spa appointments, reminders and 35-day rebooking prompts.',
    },
    'pet_grooming': {
        'label': 'Pet grooming',
        'subtitle': 'Pet grooming workspace',
        'mode': 'appointments',
        'activity_label': 'Appointments',
        'secondary_activity_label': None,
        'summary_metric': 'Upcoming bookings',
        'summary_hint': 'Scheduled grooming slots',
        'hero_focus': 'grooming bookings and rebooking',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': False,
        'has_appointments': True,
        'rebook_days': 35,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Manage pet grooming appointments, reminders and 35-day rebooking prompts.',
    },
    'restaurant': {
        'label': 'Restaurant',
        'subtitle': 'Restaurant workspace',
        'mode': 'loyalty',
        'activity_label': 'Loyalty',
        'secondary_activity_label': None,
        'summary_metric': 'Loyalty points',
        'summary_hint': 'Points across diners',
        'hero_focus': 'visits and repeat-order offers',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': True,
        'has_appointments': False,
        'rebook_days': None,
        'allow_occasions': True,
        'allow_notes': True,
        'allow_offers': True,
        'description': 'Track guest visits, loyalty points, redemptions and repeat-order offers.',
    },
    'clinic': {
        'label': 'Small clinic (admin only)',
        'subtitle': 'Clinic admin workspace',
        'mode': 'appointments',
        'activity_label': 'Appointments',
        'secondary_activity_label': None,
        'summary_metric': 'Upcoming bookings',
        'summary_hint': 'Scheduled visits',
        'hero_focus': 'appointment administration',
        'schedule_label': '',
        'expiry_label': '',
        'has_schedule': False,
        'has_expiry': False,
        'has_attendance': False,
        'has_loyalty': False,
        'has_appointments': True,
        'rebook_days': None,
        'allow_occasions': False,
        'allow_notes': False,
        'allow_offers': False,
        'description': 'Appointment administration, generic reminders and opening-hours FAQ only. No health data, diagnoses or medical advice.',
    },
}
BUSINESS_TYPE_KEYS = tuple(BUSINESS_TYPES.keys())
KIND_CHECK_SQL = ','.join(f"'{k}'" for k in BUSINESS_TYPE_KEYS)
def type_cfg(kind): return BUSINESS_TYPES[kind]
def public_types():
    return [{'key':k,**v} for k,v in BUSINESS_TYPES.items()]
RATE_WINDOW = 300
MAX_LOGIN_PER_ACCOUNT = 10
MAX_LOGIN_PER_IP = 30
MAX_SIGNUP_PER_IP = 10
MAX_RATE_KEYS = 4096
STOP_EVENT = threading.Event()
RATE_LOCK = threading.Lock()
LOGIN_ATTEMPTS = {}
LOGIN_IP_ATTEMPTS = {}
SIGNUP_ATTEMPTS = {}

class ProviderRejected(Exception):
    """Explicit provider rejection or local pre-send failure."""

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def urlopen(req, timeout=20):
    # Never forward Authorization or customer content to a redirected host.
    return build_opener(NoRedirect()).open(req, timeout=timeout)

class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

def now(): return datetime.now(IST)
def today(): return now().date()
def timestamp(): return now().isoformat(timespec='seconds')
@contextlib.contextmanager
def connect():
    c=sqlite3.connect(DB, timeout=30)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=30000')
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

def _businesses_table_sql(name='businesses'):
    return f"""
CREATE TABLE IF NOT EXISTS {name}(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ({KIND_CHECK_SQL})),
 email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, salt TEXT NOT NULL,
 hours TEXT NOT NULL DEFAULT 'Mon-Sat, 7am-9pm', address TEXT NOT NULL DEFAULT '',
 faq TEXT NOT NULL DEFAULT '', offer TEXT NOT NULL DEFAULT 'Ask us about your next visit!',
 cutoff INTEGER NOT NULL DEFAULT 21 CHECK(cutoff BETWEEN 0 AND 23), created TEXT NOT NULL);
"""

def _migrate_businesses_kind(c):
    row_ddl = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='businesses'").fetchone()
    if not row_ddl or not row_ddl[0]: return
    ddl = row_ddl[0]
    if all(f"'{k}'" in ddl for k in BUSINESS_TYPE_KEYS): return
    # Non-destructive table rebuild preserving IDs, rows, and foreign-key integrity.
    c.commit()
    c.execute('PRAGMA foreign_keys=OFF')
    try:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DROP TABLE IF EXISTS businesses_new')
        c.execute(_businesses_table_sql('businesses_new'))
        c.execute("""INSERT INTO businesses_new(id,name,kind,email,password,salt,hours,address,faq,offer,cutoff,created)
                     SELECT id,name,kind,email,password,salt,hours,address,faq,offer,cutoff,created FROM businesses""")
        c.execute('DROP TABLE businesses')
        c.execute('ALTER TABLE businesses_new RENAME TO businesses')
        fk_errors = c.execute('PRAGMA foreign_key_check').fetchall()
        if fk_errors:
            raise RuntimeError(f'Foreign key check failed after businesses migration: {fk_errors[:3]}')
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.execute('PRAGMA foreign_keys=ON')

def setup(recover=False):
    DB.parent.mkdir(parents=True,exist_ok=True)
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript(_businesses_table_sql('businesses') + """
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE, expires REAL NOT NULL,
 csrf_token TEXT);
CREATE TABLE IF NOT EXISTS customers(
 id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
 name TEXT NOT NULL, phone TEXT NOT NULL, birthday TEXT, anniversary TEXT, joined TEXT NOT NULL,
 consent INTEGER NOT NULL DEFAULT 0 CHECK(consent IN (0,1)), consent_at TEXT,
 schedule TEXT NOT NULL DEFAULT '0,1,2,3,4,5', expiry TEXT, points INTEGER NOT NULL DEFAULT 0 CHECK(points>=0),
 last_visit TEXT, notes TEXT NOT NULL DEFAULT '', UNIQUE(business_id,phone), UNIQUE(id,business_id));
CREATE TABLE IF NOT EXISTS attendance(
 business_id INTEGER NOT NULL, customer_id INTEGER NOT NULL, day TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('present','off','absent')),
 PRIMARY KEY(business_id,customer_id,day),
 FOREIGN KEY(customer_id,business_id) REFERENCES customers(id,business_id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS appointments(
 id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, customer_id INTEGER NOT NULL,
 title TEXT NOT NULL DEFAULT '', starts_at TEXT NOT NULL,
 duration_min INTEGER NOT NULL DEFAULT 30 CHECK(duration_min BETWEEN 5 AND 480),
 status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','completed','cancelled','no_show')),
 notes TEXT NOT NULL DEFAULT '', created TEXT NOT NULL,
 FOREIGN KEY(customer_id,business_id) REFERENCES customers(id,business_id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS appointments_business_starts ON appointments(business_id,starts_at);
CREATE TABLE IF NOT EXISTS business_logos(
 business_id INTEGER PRIMARY KEY REFERENCES businesses(id) ON DELETE CASCADE,
 mime TEXT NOT NULL CHECK(mime IN ('image/png','image/jpeg','image/webp')),
 width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 1024),
 height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 1024),
 data BLOB NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(
 id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, customer_id INTEGER NOT NULL,
 kind TEXT NOT NULL, occurrence TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending'
 CHECK(state IN ('pending','sent','cancelled','failed','sending')), created TEXT NOT NULL, sent_at TEXT,
 provider_ref TEXT, error TEXT, UNIQUE(business_id,customer_id,kind,occurrence),
 FOREIGN KEY(customer_id,business_id) REFERENCES customers(id,business_id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS outbox_business ON outbox(business_id,state,created);
CREATE TABLE IF NOT EXISTS chats(
 id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
 input TEXT NOT NULL, reply TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS consent_events(
 id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, customer_id INTEGER NOT NULL,
 consent INTEGER NOT NULL CHECK(consent IN (0,1)), source TEXT NOT NULL DEFAULT 'owner-ui',
 created TEXT NOT NULL,
 FOREIGN KEY(customer_id,business_id) REFERENCES customers(id,business_id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS consent_events_customer ON consent_events(business_id,customer_id,id);
-- Match the hosted database's query indexes for the local SQLite edition.
CREATE INDEX IF NOT EXISTS customer_business_name ON customers(business_id,name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS attendance_business_day ON attendance(business_id,day);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
CREATE INDEX IF NOT EXISTS chats_business_id ON chats(business_id,id DESC);
""")
        _migrate_businesses_kind(c)
        cols = {r[1] for r in c.execute('PRAGMA table_info(sessions)')}
        if 'csrf_token' not in cols:
            c.execute('ALTER TABLE sessions ADD COLUMN csrf_token TEXT')
        for r in c.execute('SELECT token FROM sessions WHERE csrf_token IS NULL OR csrf_token = ""').fetchall():
            c.execute('UPDATE sessions SET csrf_token=? WHERE token=?', (secrets.token_hex(32), r[0]))
        if recover:
            # Only executed once the exclusive localhost socket has been acquired.
            c.execute("UPDATE outbox SET error=? WHERE state='sending' AND error IS NULL",
                      ('Interrupted send. Check WhatsApp Manager before reconciling; never retry automatically.',))

def rows(c, sql, args=()): return [dict(r) for r in c.execute(sql,args)]
def row(c, sql,args=()):
    r=c.execute(sql,args).fetchone()
    return dict(r) if r else None

def digest(password,salt): return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt), 600_000).hex()
def phone(v):
    if not isinstance(v,str): raise ValueError('Phone must be text.')
    p=re.sub(r'[\s()-]','',v)
    if not re.fullmatch(r'\+[1-9][0-9]{7,14}',p): raise ValueError('Enter a phone with country code, e.g. +919876543210.')
    return p
def string(v, label, max_len=250, optional=False):
    if not isinstance(v,str): raise ValueError(f'{label} must be text.')
    v=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]','',v).strip()
    if (not v and not optional) or len(v)>max_len: raise ValueError(f'{label}: enter up to {max_len} characters.')
    return v
def template_param(v, max_len=1024):
    if not isinstance(v,str): raise ProviderRejected('Invalid template parameter.')
    cleaned=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]','',v)
    cleaned=re.sub(r'[\r\n\t]+',' ',cleaned)
    cleaned=re.sub(r' {2,}',' ',cleaned).strip()
    if not cleaned: raise ProviderRejected('Template parameter cannot be empty.')
    return cleaned[:max_len]
def record_consent(c,bid,cid,consent,source='owner-ui'):
    c.execute('INSERT INTO consent_events(business_id,customer_id,consent,source,created) VALUES(?,?,?,?,?)',
              (bid,cid,int(bool(consent)),source,timestamp()))
def day(v, label, optional=True):
    if optional and not v: return None
    try:
        d=date.fromisoformat(v)
        if d.isoformat()!=v: raise ValueError()
        return v
    except (ValueError,TypeError): raise ValueError(f'{label}: use YYYY-MM-DD.')
def local_datetime(v, label='Appointment time'):
    if not isinstance(v,str): raise ValueError(f'{label}: use YYYY-MM-DDTHH:MM.')
    s=v.strip()
    try:
        dt=datetime.strptime(s,'%Y-%m-%dT%H:%M')
        if dt.strftime('%Y-%m-%dT%H:%M')!=s: raise ValueError()
        return s
    except ValueError: raise ValueError(f'{label}: use YYYY-MM-DDTHH:MM.')
def _jpeg_dimensions(data):
    i=2; n=len(data)
    while i+4<n:
        if data[i]!=0xff: raise ValueError('Invalid JPEG structure.')
        while i<n and data[i]==0xff: i+=1
        if i>=n: break
        marker=data[i]; i+=1
        if marker in (0xd8,0xd9,0x01) or 0xd0<=marker<=0xd7: continue
        if i+2>n: break
        seg_len=struct.unpack('>H',data[i:i+2])[0]
        if seg_len<2 or i+seg_len>n: break
        if marker in (0xc0,0xc1,0xc2):
            if seg_len<7: raise ValueError('Invalid JPEG frame header.')
            h,w=struct.unpack('>HH',data[i+3:i+7])
            return w,h
        i+=seg_len
    raise ValueError('Could not read JPEG image dimensions.')
def _webp_dimensions(data):
    if len(data)<30 or data[:4]!=b'RIFF' or data[8:12]!=b'WEBP':
        raise ValueError('Invalid WebP image.')
    chunk=data[12:16]
    if chunk==b'VP8X' and len(data)>=30:
        w=1+int.from_bytes(data[24:27],'little')
        h=1+int.from_bytes(data[27:30],'little')
        return w,h
    if chunk==b'VP8L' and len(data)>=25 and data[20]==0x2f:
        bits=int.from_bytes(data[21:25],'little')
        return (bits & 0x3fff)+1, ((bits>>14) & 0x3fff)+1
    if chunk==b'VP8 ' and len(data)>=30 and data[23:26]==b'\x9d\x01\x2a':
        w,h=struct.unpack('<HH',data[26:30])
        return w & 0x3fff, h & 0x3fff
    raise ValueError('Unsupported or invalid WebP image.')
def parse_logo_data_url(raw):
    if not isinstance(raw,str): raise ValueError('Logo must be an image data URL.')
    m=re.fullmatch(r'data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\r\n]+)',raw.strip())
    if not m: raise ValueError('Logo must be a PNG, JPEG or WebP image (SVG/HTML not allowed).')
    claimed=m.group(1)
    b64=re.sub(r'\s+','',m.group(2))
    try: data=base64.b64decode(b64,validate=True)
    except Exception: raise ValueError('Invalid base64 image payload.')
    if not data or len(data)>MAX_LOGO_BYTES:
        raise ValueError(f'Logo must be between 1 byte and {MAX_LOGO_BYTES//1024} KB.')
    head=data[:32].lower()
    if b'<svg' in head or b'<html' in head or b'<!doctype' in head:
        raise ValueError('SVG and HTML files are not allowed.')
    if data[:8]==b'\x89PNG\r\n\x1a\n' and len(data)>=24 and data[12:16]==b'IHDR':
        actual='image/png'; w,h=struct.unpack('>II',data[16:24])
    elif data[:3]==b'\xff\xd8\xff':
        actual='image/jpeg'; w,h=_jpeg_dimensions(data)
    elif data[:4]==b'RIFF' and data[8:12]==b'WEBP':
        actual='image/webp'; w,h=_webp_dimensions(data)
    else:
        raise ValueError('Unsupported or corrupted image file. Use PNG, JPEG or WebP.')
    if actual!=claimed:
        raise ValueError('Image file content does not match declared type.')
    if not (1<=w<=MAX_LOGO_DIM and 1<=h<=MAX_LOGO_DIM):
        raise ValueError(f'Logo dimensions must be between 1x1 and {MAX_LOGO_DIM}x{MAX_LOGO_DIM} pixels.')
    return actual, w, h, data
def save_logo(c,bid,raw):
    mime,w,h,data=parse_logo_data_url(raw)
    c.execute('INSERT INTO business_logos(business_id,mime,width,height,data,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(business_id) DO UPDATE SET mime=excluded.mime,width=excluded.width,height=excluded.height,data=excluded.data,updated=excluded.updated',
              (bid,mime,w,h,data,timestamp()))
def public_business(b,c=None):
    out={k:v for k,v in b.items() if k not in ('password','salt')}
    if c is not None:
        lr=row(c,'SELECT updated FROM business_logos WHERE business_id=?',(b['id'],))
        out['has_logo']=bool(lr)
        out['logo_version']=lr['updated'] if lr else None
    else:
        out['has_logo']=False
        out['logo_version']=None
    out['type_config']=type_cfg(b['kind'])
    return out
def days_of_week(v):
    if not isinstance(v,list) or any(type(x) is not int or x<0 or x>6 for x in v):
        raise ValueError('Select valid workout days.')
    return ','.join(map(str,sorted(set(v))))
def integer(v,label,minimum,maximum):
    if type(v) is not int or not minimum <= v <= maximum: raise ValueError(f'{label} must be between {minimum} and {maximum}.')
    return v
def boolean(v):
    if type(v) is not bool: raise ValueError('Consent must be true or false.')
    return int(v)
def owned(c,bid,cid):
    r=row(c,'SELECT * FROM customers WHERE business_id=? AND id=?',(bid,cid))
    if not r: raise LookupError('Customer not found.')
    return r

def queue(c,b,cust,kind,occurrence,body):
    if not cust['consent']: return 0
    return c.execute('INSERT OR IGNORE INTO outbox(business_id,customer_id,kind,occurrence,body,created) SELECT ?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM customers WHERE id=? AND business_id=? AND consent=1)',
                     (b['id'],cust['id'],kind,occurrence,body,timestamp(),cust['id'],b['id'])).rowcount

def cancel_invalid(c,b,cust,kinds=None):
    sql="UPDATE outbox SET state='cancelled' WHERE business_id=? AND customer_id=? AND state IN ('pending','failed')"
    args=[b['id'],cust['id']]
    if kinds: sql+=" AND kind IN ("+','.join('?'*len(kinds))+")";args.extend(kinds)
    c.execute(sql,args)

def recompute_last_visit(c,bid,cid):
    # Coaching combines attendance and appointments; corrections and deletions must update both.
    c.execute("""UPDATE customers SET last_visit=(SELECT MAX(d) FROM (
        SELECT day AS d FROM attendance WHERE business_id=? AND customer_id=? AND status='present'
        UNION ALL SELECT substr(starts_at,1,10) FROM appointments WHERE business_id=? AND customer_id=? AND status='completed'
        )) WHERE business_id=? AND id=?""",(bid,cid,bid,cid,bid,cid))

def scan(c,b,at=None):
    """Runs automatically, plus on-demand; unique occurrence keys prevent duplicates."""
    if not c.in_transaction: c.execute('BEGIN IMMEDIATE')
    # Serialize snapshot with opt-out/attendance/settings updates.
    b=row(c,'SELECT * FROM businesses WHERE id=?',(b['id'],))
    if not b: return 0
    at=at or now()
    d=at.date(); count=0
    cfg=type_cfg(b['kind'])
    business=b['name']
    if cfg['has_appointments']:
        # Never offer to send stale reminders once an appointment has begun.
        expired=rows(c,"SELECT id FROM appointments WHERE business_id=? AND starts_at<=?",(b['id'],at.strftime('%Y-%m-%dT%H:%M')))
        for appt in expired:
            c.execute("UPDATE outbox SET state='cancelled' WHERE business_id=? AND kind='appointment' AND occurrence LIKE ? AND state IN ('pending','failed')",(b['id'],f'appt:{appt["id"]}:%'))
    for cust in rows(c,'SELECT * FROM customers WHERE business_id=? AND consent=1',(b['id'],)):
        name=cust['name'].split()[0]
        if cfg['allow_occasions']:
            for kind,field,greeting in [('birthday','birthday','Happy birthday'),('anniversary','anniversary','Happy anniversary')]:
                if cust[field] and date.fromisoformat(cust[field]).strftime('%m-%d')==d.strftime('%m-%d'):
                    count+=queue(c,b,cust,kind,d.isoformat(),f'{greeting}, {name}! Best wishes from {business}. {b["offer"]}')
        if cfg['has_expiry']:
            expiry=date.fromisoformat(cust['expiry']) if cust['expiry'] else None
            if expiry and (expiry-d).days in range(0,8):
                label='fee' if b['kind']=='coaching' else 'membership'
                count+=queue(c,b,cust,'renewal',f'{expiry.isoformat()}:{ "today" if expiry==d else "week" }',
                    f'Hi {name}, your {business} {label} expires on {expiry:%d %b}. Contact us to renew.')
        if cfg['has_attendance']:
            expiry=date.fromisoformat(cust['expiry']) if cust['expiry'] else None
            dates=[d-timedelta(days=1)] + ([] if getattr(c,'next_day_only',False) else [d] if at.hour>=b['cutoff'] else [])
            for dd in dates:
                if dd<date.fromisoformat(cust['joined']) or (cust['consent_at'] and dd<date.fromisoformat(cust['consent_at'][:10])) or (expiry and dd>expiry): continue
                if str(dd.weekday()) not in cust['schedule'].split(','): continue
                a=row(c,'SELECT status FROM attendance WHERE business_id=? AND customer_id=? AND day=?',(b['id'],cust['id'],dd.isoformat()))
                if a and a['status'] in ('present','off'): continue
                noun='class' if b['kind'] in ('yoga','coaching') else 'session'
                count+=queue(c,b,cust,'missed',dd.isoformat(),f'Hi {name}, we missed you at {business} on {dd:%d %b}. Come back when you can — consistency matters!' if b['kind']=='gym' else f'Hi {name}, we missed your {noun} at {business} on {dd:%d %b}. See you next time!')
        if cfg['has_loyalty']:
            last=date.fromisoformat(cust['last_visit'] or cust['joined'])
            if (d-last).days>=30:
                msg=(f'Hi {name}, we miss seeing you at {business}! {b["offer"]} You have {cust["points"]} loyalty points.'
                     if b['kind']=='cafe' else
                     f'Hi {name}, we miss hosting you at {business}! {b["offer"]} You have {cust["points"]} loyalty points.')
                count+=queue(c,b,cust,'return',last.isoformat(),msg)
        if cfg['has_appointments']:
            appts=rows(c,"SELECT id,starts_at,status FROM appointments WHERE business_id=? AND customer_id=? AND status='scheduled' AND starts_at>? ORDER BY starts_at",(b['id'],cust['id'],at.strftime('%Y-%m-%dT%H:%M')))
            for appt in appts:
                appt_dt=datetime.strptime(appt['starts_at'],'%Y-%m-%dT%H:%M')
                days_ahead=(appt_dt.date()-d).days
                if days_ahead in (0,1):
                    when=f'{appt_dt:%d %b} at {appt_dt:%H:%M}'
                    if b['kind']=='clinic':
                        body=f'Hi {name}, this is a reminder for your appointment at {business} on {when}. Contact us to reschedule.'
                    elif b['kind']=='coaching':
                        body=f'Hi {name}, reminder for your upcoming session at {business} on {when}.'
                    else:
                        body=f'Hi {name}, reminder for your appointment at {business} on {when}. Contact us to reschedule.'
                    count+=queue(c,b,cust,'appointment',f'appt:{appt["id"]}:{appt["starts_at"]}',body)
            if cfg['rebook_days'] and not appts:
                last_comp=row(c,"SELECT MAX(substr(starts_at,1,10)) AS d FROM appointments WHERE business_id=? AND customer_id=? AND status='completed'",(b['id'],cust['id']))
                if last_comp and last_comp['d']:
                    last_d=date.fromisoformat(last_comp['d'])
                    if (d-last_d).days>=cfg['rebook_days']:
                        count+=queue(c,b,cust,'rebook',f'rebook:{last_comp["d"]}',f'Hi {name}, it has been a while since your last visit to {business}. Ready to book your next appointment? {b["offer"]}')
    return count

def schedule_loop(stop_event=STOP_EVENT):
    while not stop_event.is_set():
        try:
            with connect() as c:
                c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
                biz_list=rows(c,'SELECT * FROM businesses')
                c.commit()
            for b in biz_list:
                if stop_event.is_set(): break
                with connect() as c:
                    scan(c,b)
                    c.commit()
        except Exception: traceback.print_exc()
        stop_event.wait(60)

def bot_reply(b,message):
    s=message.lower()
    cfg=type_cfg(b['kind'])
    if re.search(r'\b(hours?|opening|open|close|timings?|time)\b',s): return f'Our opening hours at {b["name"]}: {b["hours"]}.'
    if re.search(r'\b(where|address|location|directions)\b',s): return b['address'] or 'Please contact our team for the exact location.'
    if re.search(r'\b(stop|unsubscribe|opt out)\b',s): return 'To stop reminders or messages, ask our staff to update your consent. We will respect your preference.'
    if b['kind']=='clinic':
        if re.search(r'\b(book|booking|appointment|reschedule|cancel|slot)\b',s):
            return 'Please contact our reception team to schedule, confirm or reschedule an appointment.'
        if re.search(r'\b(hi|hello|hey|namaste)\b',s): return f'Hello! Welcome to {b["name"]}. I can help with opening hours, location and appointment administration only.'
        return 'This assistant handles opening hours, location and appointment administration only. For medical questions or advice, please speak directly with the clinic team or a qualified clinician.'
    if cfg['allow_offers'] and re.search(r'\b(offer|offers|discount|deals?|birthday)\b',s): return b['offer']
    if re.search(r'\b(price|prices|cost|fee|fees|menu|class|classes|membership|renew|renewal|book|appointment|session|batch)\b',s):
        return b['faq'] or 'Please contact our team for current pricing, booking and packages.'
    if cfg['has_loyalty'] and re.search(r'\b(loyalty|points|rewards?)\b',s): return 'Ask our staff to look up your loyalty points and available rewards securely.'
    if re.search(r'\b(hi|hello|hey|namaste)\b',s): return f'Hello! Welcome to {b["name"]}. Ask me about hours, location, offers, pricing or bookings.'
    return 'I can help with hours, location, offers, pricing and bookings. For other questions, our team is happy to help.'

def _env_trimmed(name, default=''):
    return os.environ.get(name, default).strip()

def provider_ready(b):
    bid_env=_env_trimmed('WHATSAPP_BUSINESS_ID')
    lang=_env_trimmed('WHATSAPP_TEMPLATE_LANGUAGE','en_US')
    return bool(
        _env_trimmed('WHATSAPP_ENABLE')=='1'
        and re.fullmatch(r'\d+',bid_env)
        and int(bid_env)==b['id']
        and _env_trimmed('WHATSAPP_ACCESS_TOKEN')
        and re.fullmatch(r'\d+',_env_trimmed('WHATSAPP_PHONE_NUMBER_ID'))
        and re.fullmatch(r'v\d+\.\d+',_env_trimmed('WHATSAPP_API_VERSION'))
        and re.fullmatch(r'[a-z]{2}(_[A-Z]{2})?',lang)
    )

def provider_send(c,b,item):
    """Explicit owner click only; never call from the automatic scheduler."""
    if not provider_ready(b): raise ProviderRejected('WhatsApp Cloud API is not configured (see README).')
    key=f'WHATSAPP_TEMPLATE_{item["kind"].upper()}'
    template=_env_trimmed(key)
    if not re.fullmatch(r'[a-z0-9_]+',template): raise ProviderRejected(f'Configure the approved template {key}.')
    cust=owned(c,b['id'],item['customer_id'])
    if not cust['consent']: raise ProviderRejected('Customer has not opted in.')
    lang=_env_trimmed('WHATSAPP_TEMPLATE_LANGUAGE','en_US')
    body={
        'messaging_product':'whatsapp',
        'to':cust['phone'][1:],
        'type':'template',
        'template':{
            'name':template,
            'language':{'code':lang},
            'components':[{'type':'body','parameters':[
                {'type':'text','text':template_param(cust['name'],120)},
                {'type':'text','text':template_param(b['name'],120)},
                {'type':'text','text':template_param(item['body'],1024)},
            ]}]
        }
    }
    url='https://graph.facebook.com/'+_env_trimmed('WHATSAPP_API_VERSION')+'/'+_env_trimmed('WHATSAPP_PHONE_NUMBER_ID')+'/messages'
    req=Request(url,json.dumps(body).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+_env_trimmed('WHATSAPP_ACCESS_TOKEN')},method='POST')
    try:
        with urlopen(req,timeout=20) as resp:
            result=json.loads(resp.read())
    except HTTPError as e:
        code=e.code
        try: e.close()
        except Exception: pass
        if 400 <= code < 500 and code not in (408,409):
            raise ProviderRejected(f'Provider rejected request (HTTP {code}).')
        raise RuntimeError(f'Provider server error (HTTP {code}).')
    msgs=result.get('messages') if isinstance(result,dict) else None
    ref=msgs[0].get('id') if isinstance(msgs,list) and msgs and isinstance(msgs[0],dict) else None
    if not ref: raise RuntimeError('Provider did not return a message ID.')
    return ref

def _prune_rate_store(store, now_ts, window=RATE_WINDOW):
    for k in list(store.keys()):
        fresh=[t for t in store[k] if now_ts-t<window]
        if fresh: store[k]=fresh
        else: store.pop(k,None)
    if len(store)>MAX_RATE_KEYS:
        oldest=sorted(store.items(),key=lambda kv: kv[1][-1])[:len(store)-MAX_RATE_KEYS]
        for k,_ in oldest: store.pop(k,None)

def _rate_limited(store, key, limit, now_ts, window=RATE_WINDOW):
    if len(store)>MAX_RATE_KEYS: _prune_rate_store(store,now_ts,window)
    fresh=[t for t in store.get(key,[]) if now_ts-t<window]
    if fresh: store[key]=fresh
    else: store.pop(key,None)
    return len(fresh)>=limit

def _rate_record(store, key, now_ts, window=RATE_WINDOW):
    fresh=[t for t in store.get(key,[]) if now_ts-t<window]
    fresh.append(now_ts)
    store[key]=fresh
    if len(store)>MAX_RATE_KEYS: _prune_rate_store(store,now_ts,window)

class Handler(BaseHTTPRequestHandler):
    HOSTED=False
    server_version='LocalEngage/1'
    timeout=45
    def log_message(self,fmt,*args): print('%s %s'%(self.log_date_time_string(),fmt%args),flush=True)
    def send(self,status,obj,cookie=None):
        data=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(data)))
        if cookie: self.send_header('Set-Cookie',cookie+('; Secure' if self.HOSTED else ''))
        self.end_headers();self.wfile.write(data)
    def cookie(self):
        m=re.search(r'(?:^|;\s*)session=([0-9a-f]{64})(?:;|$)',self.headers.get('Cookie',''))
        return m.group(1) if m else ''
    def session_user(self,c):
        token=self.cookie()
        if not token: return None, None
        hashed=hashlib.sha256(token.encode()).hexdigest()
        r=row(c,'SELECT b.*, s.csrf_token FROM businesses b JOIN sessions s ON s.business_id=b.id WHERE s.token=? AND s.expires>?',(hashed,time.time()))
        if not r: return None, None
        csrf=r.pop('csrf_token',None)
        if not csrf:
            csrf=secrets.token_hex(32)
            c.execute('UPDATE sessions SET csrf_token=? WHERE token=?',(csrf,hashed))
            c.commit()
        return r, csrf
    def new_session(self,c,b):
        old_token=self.cookie()
        if old_token:
            c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(old_token.encode()).hexdigest(),))
        token=secrets.token_hex(32)
        csrf=secrets.token_hex(32)
        c.execute('INSERT INTO sessions(token,business_id,expires,csrf_token) VALUES(?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),b['id'],time.time()+SESSION_HOURS*3600,csrf))
        return f'session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_HOURS*3600}',csrf
    def input(self, max_bytes=MAX_BODY):
        if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json': raise ValueError('Expected application/json.')
        length=int(self.headers.get('Content-Length','0'))
        if length<0 or length>max_bytes: raise ValueError('Request body too large.')
        obj=json.loads(self.rfile.read(length))
        if not isinstance(obj,dict): raise ValueError('Expected JSON object.')
        return obj
    def trusted(self):
        host=self.headers.get('Host','')
        return host in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}') and (not self.headers.get('Origin') or self.headers['Origin']==f'http://{host}')
    def do_GET(self):
        if not self.trusted(): return self.send(403,{'error':'Localhost only.'})
        path=urlparse(self.path).path
        if path=='/health': return self.send(200,{'status':'ok'})
        if path=='/api/types': return self.send(200,{'types':public_types()})
        if path in ('/','/app.js','/styles.css','/Visit-Relay-Logo.png'):
            file=ROOT/'web'/({'/':'index.html','/app.js':'app.js','/styles.css':'styles.css','/Visit-Relay-Logo.png':'Visit-Relay-Logo.png'}[path])
            data=file.read_bytes();self.send_response(200)
            mime={'/':'text/html','/app.js':'application/javascript','/styles.css':'text/css','/Visit-Relay-Logo.png':'image/png'}[path]
            self.send_header('Content-Type',mime+('; charset=utf-8' if mime!='image/png' else ''))
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
        try:
            with connect() as c:
                b,csrf=self.session_user(c)
                if path=='/api/me': return self.send(200,{'business':public_business(b,c) if b else None,'csrf':csrf if b else None,'types':public_types()})
                if not b: return self.send(401,{'error':'Sign in first.'})
                bid=b['id']
                if path=='/api/logo':
                    lr=row(c,'SELECT mime,data FROM business_logos WHERE business_id=?',(bid,))
                    if not lr: return self.send(404,{'error':'Logo not found.'})
                    ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[lr['mime']]
                    data=lr['data']
                    self.send_response(200)
                    self.send_header('Content-Type',lr['mime'])
                    self.send_header('Content-Security-Policy',"default-src 'none'; sandbox")
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Referrer-Policy','no-referrer')
                    self.send_header('Cache-Control','private, no-store')
                    self.send_header('Content-Disposition',f'inline; filename="logo.{ext}"')
                    self.send_header('Content-Length',str(len(data)))
                    self.end_headers();self.wfile.write(data);return
                if path=='/api/dashboard':
                    customers=rows(c,'SELECT * FROM customers WHERE business_id=? ORDER BY name COLLATE NOCASE',(bid,))
                    attendance_day=day(parse_qs(urlparse(self.path).query).get('day',[today().isoformat()])[0],'Attendance day',False)
                    attendance=rows(c,'SELECT * FROM attendance WHERE business_id=? AND day=?',(bid,attendance_day))
                    appointments=rows(c,'SELECT a.*,c.name AS customer_name,c.phone AS customer_phone,c.consent AS customer_consent FROM appointments a JOIN customers c ON c.id=a.customer_id AND c.business_id=a.business_id WHERE a.business_id=? ORDER BY a.starts_at ASC LIMIT 500',(bid,))
                    outbox=rows(c,"SELECT o.*,c.name,c.phone,c.consent FROM outbox o JOIN customers c ON c.id=o.customer_id AND c.business_id=o.business_id WHERE o.business_id=? ORDER BY CASE WHEN o.state IN ('pending','sending','failed') THEN 0 ELSE 1 END, o.id DESC LIMIT 500",(bid,))
                    pending_count=c.execute("SELECT COUNT(*) FROM outbox WHERE business_id=? AND state='pending'",(bid,)).fetchone()[0]
                    chats=[] if b['kind']=='clinic' else rows(c,'SELECT input,reply,created FROM chats WHERE business_id=? ORDER BY id DESC LIMIT 25',(bid,))
                    return self.send(200,{'business':public_business(b,c),'customers':customers,'attendance':attendance,'attendance_day':attendance_day,'appointments':appointments,'outbox':outbox,'pending_count':pending_count,'chats':chats,'today':today().isoformat(),'provider_ready':provider_ready(b),'hosted':self.HOSTED,'demo':self.HOSTED and self.demo_mode(),'csrf':csrf})
            return self.send(404,{'error':'Not found.'})
        except (ValueError,TypeError) as e: self.send(400,{'error':str(e)})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Unexpected server error.'})
    def do_POST(self):
        if not self.trusted(): return self.send(403,{'error':'Localhost only.'})
        path=urlparse(self.path).path
        try:
            x=self.input(MAX_LOGO_BODY if path in ('/api/signup','/api/logo') else MAX_BODY)
            with connect() as c:
                if path in ('/api/signup','/api/login'):
                    email=string(x.get('email',''),'Email',254).lower()
                    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email): raise ValueError('Enter a valid email.')
                    password=x.get('password','')
                    if not isinstance(password,str) or not 1<=len(password)<=200: raise ValueError('Enter a valid password.')
                    if path=='/api/signup':
                        ip=self.client_address[0];tc=time.time()
                        if self.HOSTED:
                            if not self.signup_enabled(): return self.send(403,{'error':'Registration is not open yet.'})
                            if not self.reserve_rate(c,[('signup-ip',ip,MAX_SIGNUP_PER_IP)]):
                                return self.send(429,{'error':'Too many signup attempts. Try in five minutes.'})
                        else:
                            with RATE_LOCK:
                                if _rate_limited(SIGNUP_ATTEMPTS,ip,MAX_SIGNUP_PER_IP,tc):
                                    return self.send(429,{'error':'Too many signup attempts. Try in five minutes.'})
                                _rate_record(SIGNUP_ATTEMPTS,ip,tc)
                        if sum(not ch.isspace() for ch in password)<10: raise ValueError('Password needs at least 10 non-whitespace characters.')
                        name=string(x.get('name',''),'Business name',120)
                        kind=x.get('kind')
                        if kind not in BUSINESS_TYPES: raise ValueError('Choose a valid business type.')
                        logo_raw=x.get('logo')
                        if logo_raw:
                            parse_logo_data_url(logo_raw)
                        salt=secrets.token_hex(16)
                        bid=c.execute('INSERT INTO businesses(name,kind,email,password,salt,created) VALUES(?,?,?,?,?,?)',(name,kind,email,digest(password,salt),salt,timestamp())).lastrowid
                        if logo_raw:
                            save_logo(c,bid,logo_raw)
                        b=row(c,'SELECT * FROM businesses WHERE id=?',(bid,))
                    else:
                        ip=self.client_address[0];acct_key=email;tc=time.time()
                        if self.HOSTED:
                            if not self.reserve_rate(c,[('login-email',email,MAX_LOGIN_PER_ACCOUNT),('login-ip',ip,MAX_LOGIN_PER_IP)]):
                                return self.send(429,{'error':'Too many attempts. Try in five minutes.'})
                        else:
                            with RATE_LOCK:
                                if _rate_limited(LOGIN_ATTEMPTS,acct_key,MAX_LOGIN_PER_ACCOUNT,tc) or _rate_limited(LOGIN_IP_ATTEMPTS,ip,MAX_LOGIN_PER_IP,tc):
                                    return self.send(429,{'error':'Too many attempts. Try in five minutes.'})
                                # Reserve both rate slots before expensive PBKDF2.
                                _rate_record(LOGIN_ATTEMPTS,acct_key,tc)
                                _rate_record(LOGIN_IP_ATTEMPTS,ip,tc)
                        b=row(c,'SELECT * FROM businesses WHERE email=?',(email,))
                        expected=b['password'] if b else secrets.token_hex(32)
                        if not hmac.compare_digest(digest(password,b['salt'] if b else '0'*32),expected):
                            return self.send(401,{'error':'Incorrect email or password.'})
                        if not self.HOSTED:
                            with RATE_LOCK:
                                # Release only this successful attempt; do not erase concurrent failures.
                                for store,key in ((LOGIN_ATTEMPTS,acct_key),(LOGIN_IP_ATTEMPTS,ip)):
                                    values=store.get(key,[])
                                    if tc in values: values.remove(tc)
                                    if not values: store.pop(key,None)
                    cookie,csrf=self.new_session(c,b);c.commit();return self.send(200,{'business':public_business(b,c),'csrf':csrf},cookie)
                b,csrf=self.session_user(c)
                if not b: return self.send(401,{'error':'Sign in first.'})
                bid=b['id']
                if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),csrf): return self.send(403,{'error':'Invalid CSRF token. Refresh the page.'})
                # Read and mutate one coherent snapshot; re-check session after gaining the writer lock.
                if not c.in_transaction: c.execute('BEGIN IMMEDIATE')
                b,csrf=self.session_user(c)
                if not b: return self.send(401,{'error':'Sign in first.'})
                bid=b['id']
                cfg=type_cfg(b['kind'])
                if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),csrf): return self.send(403,{'error':'Invalid CSRF token. Refresh the page.'})
                if path=='/api/logout':
                    c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(self.cookie().encode()).hexdigest(),))
                    c.commit();return self.send(200,{'ok':True},'session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
                if path=='/api/logo':
                    save_logo(c,bid,x.get('data'))
                    out={'business':public_business(b,c)}
                elif path=='/api/logo/delete':
                    c.execute('DELETE FROM business_logos WHERE business_id=?',(bid,))
                    out={'business':public_business(b,c)}
                elif path=='/api/customers':
                    cid=x.get('id')
                    old=owned(c,bid,integer(cid,'ID',1,2**31-1)) if cid is not None else None
                    name=string(x.get('name',''),'Name',120); p=phone(x.get('phone'))
                    birthday=day(x.get('birthday'),'Birthday') if cfg['allow_occasions'] else None
                    anniversary=day(x.get('anniversary'),'Anniversary') if cfg['allow_occasions'] else None
                    if birthday and birthday>today().isoformat(): raise ValueError('Birthday cannot be in the future.')
                    if anniversary and anniversary>today().isoformat(): raise ValueError('Anniversary cannot be in the future.')
                    joined=day(x.get('joined') or today().isoformat(),'Joined',False)
                    if joined>today().isoformat(): raise ValueError('Join date cannot be in the future.')
                    expiry=day(x.get('expiry'),'Membership expiry') if cfg['has_expiry'] else None
                    if expiry and expiry<joined: raise ValueError('Membership expiry cannot be before join date.')
                    consent=boolean(x.get('consent',False))
                    if old and p!=old['phone'] and consent:
                        raise ValueError('A different number requires fresh consent. Save with consent off, then opt in after verifying permission.')
                    consent_at=old['consent_at'] if old and old['consent']==consent else timestamp() if consent else None
                    sched=days_of_week(x.get('schedule',[0,1,2,3,4,5])) if cfg['has_schedule'] else '0,1,2,3,4,5'
                    notes=string(x.get('notes',''),'Notes',1000,True)
                    if not cfg['allow_notes'] and notes:
                        raise ValueError('Clinic workspace does not store notes or health data.')
                    vals=(name,p,birthday,anniversary,joined,consent,consent_at,sched,expiry,notes)
                    if old:
                        c.execute('UPDATE customers SET name=?,phone=?,birthday=?,anniversary=?,joined=?,consent=?,consent_at=?,schedule=?,expiry=?,notes=? WHERE id=? AND business_id=?',vals+(cid,bid))
                        if old['consent']!=consent:
                            record_consent(c,bid,cid,consent,'owner-ui')
                        if old['consent'] and not consent: cancel_invalid(c,b,old)
                        elif any(old[k]!=v for k,v in zip(('name','phone','birthday','anniversary','joined','consent','consent_at','schedule','expiry','notes'),vals)):
                            cancel_invalid(c,b,old)
                    else:
                        cid=c.execute('INSERT INTO customers(name,phone,birthday,anniversary,joined,consent,consent_at,schedule,expiry,notes,business_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)',vals+(bid,)).lastrowid
                        record_consent(c,bid,cid,consent,'owner-ui')
                    out=owned(c,bid,cid)
                elif path=='/api/customer/delete':
                    cust=owned(c,bid,integer(x.get('id'),'ID',1,2**31-1))
                    c.execute('DELETE FROM customers WHERE id=? AND business_id=?',(cust['id'],bid));out={'ok':True}
                elif path=='/api/attendance':
                    if not cfg['has_attendance']: raise ValueError('Attendance is not enabled for this business type.')
                    cust=owned(c,bid,integer(x.get('id'),'ID',1,2**31-1))
                    dd=day(x.get('day'),'Date',False);status=x.get('status')
                    if status not in ('present','off','absent'): raise ValueError('Invalid attendance status.')
                    if dd<cust['joined']: raise ValueError('Date before join date.')
                    if dd>today().isoformat() and status!='off': raise ValueError('Only planned off days can be recorded in advance.')
                    c.execute('INSERT INTO attendance VALUES(?,?,?,?) ON CONFLICT(business_id,customer_id,day) DO UPDATE SET status=excluded.status',(bid,cust['id'],dd,status))
                    if status in ('present','off'):
                        c.execute("UPDATE outbox SET state='cancelled' WHERE business_id=? AND customer_id=? AND kind='missed' AND occurrence=? AND state IN ('pending','failed')",(bid,cust['id'],dd))
                    recompute_last_visit(c,bid,cust['id'])
                    out={'ok':True}
                elif path=='/api/appointments':
                    if not cfg['has_appointments']: raise ValueError('Appointments are not enabled for this business type.')
                    aid=x.get('id')
                    old_appt=None
                    if aid is not None:
                        aid=integer(aid,'Appointment ID',1,2**31-1)
                        old_appt=row(c,'SELECT * FROM appointments WHERE id=? AND business_id=?',(aid,bid))
                        if not old_appt: raise LookupError('Appointment not found.')
                    cust=owned(c,bid,integer(x.get('customer_id'),'Customer ID',1,2**31-1))
                    starts_at=local_datetime(x.get('starts_at'),'Appointment time')
                    duration_min=integer(x.get('duration_min',30),'Duration (minutes)',5,480)
                    status=x.get('status','scheduled')
                    if status not in ('scheduled','completed','cancelled','no_show'): raise ValueError('Invalid appointment status.')
                    if status in ('completed','no_show') and starts_at>now().strftime('%Y-%m-%dT%H:%M'):
                        raise ValueError('Cannot complete or mark no-show before the appointment starts.')
                    title='Appointment' if b['kind']=='clinic' else string(x.get('title',''),'Title',120,True)
                    notes=string(x.get('notes',''),'Notes',500,True)
                    if not cfg['allow_notes'] and notes:
                        raise ValueError('Clinic workspace does not store notes or health data.')
                    if old_appt:
                        c.execute('UPDATE appointments SET customer_id=?,title=?,starts_at=?,duration_min=?,status=?,notes=? WHERE id=? AND business_id=?',
                                  (cust['id'],title,starts_at,duration_min,status,notes,aid,bid))
                        if status!='scheduled' or starts_at!=old_appt['starts_at'] or cust['id']!=old_appt['customer_id']:
                            c.execute("UPDATE outbox SET state='cancelled' WHERE business_id=? AND kind='appointment' AND occurrence LIKE ? AND state IN ('pending','failed')",
                                      (bid,f'appt:{aid}:%'))
                    else:
                        aid=c.execute('INSERT INTO appointments(business_id,customer_id,title,starts_at,duration_min,status,notes,created) VALUES(?,?,?,?,?,?,?,?)',
                                      (bid,cust['id'],title,starts_at,duration_min,status,notes,timestamp())).lastrowid
                    if status=='scheduled':
                        cancel_invalid(c,b,cust,['rebook'])
                    if old_appt and old_appt['customer_id']!=cust['id']:
                        recompute_last_visit(c,bid,old_appt['customer_id'])
                    recompute_last_visit(c,bid,cust['id'])
                    out=row(c,'SELECT * FROM appointments WHERE id=? AND business_id=?',(aid,bid))
                elif path=='/api/appointment/delete':
                    if not cfg['has_appointments']: raise ValueError('Appointments are not enabled for this business type.')
                    aid=integer(x.get('id'),'Appointment ID',1,2**31-1)
                    appt=row(c,'SELECT * FROM appointments WHERE id=? AND business_id=?',(aid,bid))
                    if not appt: raise LookupError('Appointment not found.')
                    c.execute("UPDATE outbox SET state='cancelled' WHERE business_id=? AND kind='appointment' AND occurrence LIKE ? AND state IN ('pending','failed')",
                              (bid,f'appt:{aid}:%'))
                    c.execute('DELETE FROM appointments WHERE id=? AND business_id=?',(aid,bid))
                    recompute_last_visit(c,bid,appt['customer_id'])
                    out={'ok':True}
                elif path=='/api/visit':
                    if not cfg['has_loyalty']: raise ValueError('Loyalty visits are not enabled for this business type.')
                    cust=owned(c,bid,integer(x.get('id'),'ID',1,2**31-1))
                    delta=integer(x.get('points',10),'Points',-100000,100000)
                    if delta>0:
                        changed=c.execute('UPDATE customers SET points=points+?,last_visit=? WHERE id=? AND business_id=? AND points+?>=0',(delta,today().isoformat(),cust['id'],bid,delta)).rowcount
                        if changed: cancel_invalid(c,b,cust,['return'])
                    else:
                        changed=c.execute('UPDATE customers SET points=points+? WHERE id=? AND business_id=? AND points+?>=0',(delta,cust['id'],bid,delta)).rowcount
                    if not changed: raise ValueError('Not enough points.')
                    out=owned(c,bid,cust['id'])
                elif path=='/api/scan':
                    out={'created':scan(c,b)}
                elif path=='/api/settings':
                    offer_val=string(x.get('offer',''),'Offer',500,True) if cfg['allow_offers'] else ''
                    vals=(string(x.get('hours',''),'Hours',250),string(x.get('address',''),'Address',500,True),
                          '' if b['kind']=='clinic' else string(x.get('faq',''),'Pricing / FAQ',2000,True),offer_val,integer(x.get('cutoff',21),'Cutoff',0,23))
                    offer_changed=(vals[3]!=b['offer'])
                    c.execute('UPDATE businesses SET hours=?,address=?,faq=?,offer=?,cutoff=? WHERE id=?',vals+(bid,))
                    if offer_changed:
                        c.execute("UPDATE outbox SET state='cancelled' WHERE business_id=? AND kind IN ('birthday','anniversary','return','rebook') AND state IN ('pending','failed')",(bid,))
                    out={'ok':True}
                elif path=='/api/chat':
                    inp=string(x.get('message',''),'Message',500)
                    reply=bot_reply(b,inp)
                    # Clinic question text may accidentally include health information: never persist it.
                    if b['kind']!='clinic':
                        c.execute('INSERT INTO chats(business_id,input,reply,created) VALUES(?,?,?,?)',(bid,inp,reply,timestamp()))
                    out={'reply':reply}
                elif path=='/api/outbox':
                    oid=integer(x.get('id'),'ID',1,2**31-1)
                    item=row(c,'SELECT * FROM outbox WHERE id=? AND business_id=?',(oid,bid))
                    if not item: raise LookupError('Message not found.')
                    act=x.get('action');cust=owned(c,bid,item['customer_id'])
                    if self.HOSTED and act in ('prepare','manual','cloud'):
                        return self.send(403,{'error':'Outbound messaging is disabled in this hosted release.'})
                    if item['kind']=='appointment' and act in ('prepare','manual','cloud'):
                        match=re.fullmatch(r'appt:([0-9]+):(.+)',item['occurrence'])
                        appt=row(c,'SELECT * FROM appointments WHERE business_id=? AND id=?',(bid,int(match.group(1)))) if match else None
                        if not appt or appt['customer_id']!=cust['id'] or appt['status']!='scheduled' or appt['starts_at']!=match.group(2) or appt['starts_at']<=now().strftime('%Y-%m-%dT%H:%M'):
                            c.execute("UPDATE outbox SET state='cancelled' WHERE id=? AND business_id=? AND state IN ('pending','failed')",(oid,bid))
                            c.commit()
                            return self.send(409,{'error':'Appointment reminder is out of date.'})
                    if act=='prepare':
                        if item['state'] not in ('pending','failed') or not cust['consent']:
                            return self.send(409,{'error':'Message is no longer pending or consent was withdrawn.'})
                        out={'phone':cust['phone'],'body':item['body']}
                    elif act=='cancel':
                        changed=c.execute("UPDATE outbox SET state='cancelled' WHERE id=? AND business_id=? AND state IN ('pending','failed')",(oid,bid)).rowcount
                        if not changed: return self.send(409,{'error':'Message state changed; refresh and try again.'})
                        out={'ok':True}
                    elif act in ('reconcile_sent','reconcile_failed','reconcile_cancel'):
                        if x.get('confirm') is not True: raise ValueError('Explicit confirmation required.')
                        if act=='reconcile_sent':
                            changed=c.execute("UPDATE outbox SET state='sent',sent_at=?,provider_ref='owner-reconciled sent',error=NULL WHERE id=? AND business_id=? AND state='sending' AND error IS NOT NULL",(timestamp(),oid,bid)).rowcount
                        elif act=='reconcile_failed':
                            changed=c.execute("UPDATE outbox SET state='failed',error='Marked failed by owner after provider check.' WHERE id=? AND business_id=? AND state='sending' AND error IS NOT NULL",(oid,bid)).rowcount
                        else:
                            changed=c.execute("UPDATE outbox SET state='cancelled',error='Cancelled by owner after provider check.' WHERE id=? AND business_id=? AND state='sending' AND error IS NOT NULL",(oid,bid)).rowcount
                        if not changed: return self.send(409,{'error':'Message is still being sent or no longer requires reconciliation.'})
                        out={'ok':True}
                    elif act in ('manual','cloud'):
                        if not cust['consent']: raise ValueError('Customer has not opted in.')
                        if x.get('confirm') is not True: raise ValueError('Explicit confirmation required.')
                        if act=='manual':
                            changed=c.execute("UPDATE outbox SET state='sent',sent_at=?,provider_ref='owner-confirmed manual send',error=NULL WHERE id=? AND business_id=? AND state IN ('pending','failed') AND EXISTS (SELECT 1 FROM customers WHERE id=outbox.customer_id AND business_id=outbox.business_id AND consent=1)",(timestamp(),oid,bid)).rowcount
                            if not changed:
                                fresh_cust=owned(c,bid,item['customer_id'])
                                if not fresh_cust['consent']: raise ValueError('Customer has not opted in.')
                                return self.send(409,{'error':'Message state changed; refresh and try again.'})
                            out={'ok':True}
                        else:
                            if not provider_ready(b): raise ValueError('Configure WhatsApp Cloud API first.')
                            if not re.fullmatch(r'[a-z0-9_]+',_env_trimmed(f'WHATSAPP_TEMPLATE_{item["kind"].upper()}')): raise ValueError('Approved message template not configured.')
                            # Reserve atomically with consent verification before contacting provider.
                            changed=c.execute("UPDATE outbox SET state='sending',error=NULL WHERE id=? AND business_id=? AND state IN ('pending','failed') AND EXISTS (SELECT 1 FROM customers WHERE id=outbox.customer_id AND business_id=outbox.business_id AND consent=1)",(oid,bid)).rowcount
                            if not changed:
                                fresh_cust=owned(c,bid,item['customer_id'])
                                if not fresh_cust['consent']: raise ValueError('Customer has not opted in.')
                                return self.send(409,{'error':'Message state changed; refresh and try again.'})
                            c.commit()
                            try:
                                # Preserve durable reservation if interrupted; serialize the exact recipient/consent
                                # against edits/withdrawal during dispatch. The network timeout bounds this lock.
                                c.execute('BEGIN IMMEDIATE')
                                current=row(c,'SELECT * FROM outbox WHERE id=? AND business_id=?',(oid,bid))
                                current_customer=owned(c,bid,item['customer_id'])
                                if not current or current['state']!='sending' or current['error'] is not None:
                                    raise ProviderRejected('Send is no longer reserved.')
                                if not current_customer['consent'] or current_customer['phone']!=cust['phone']:
                                    raise ProviderRejected('Recipient or consent changed before dispatch.')
                                ref=provider_send(c,b,current)
                                done=c.execute("UPDATE outbox SET state='sent',sent_at=?,provider_ref=?,error=NULL WHERE id=? AND business_id=? AND state='sending' AND error IS NULL",(timestamp(),ref,oid,bid)).rowcount
                                if not done: raise RuntimeError('Could not persist provider acceptance.')
                                out={'ok':True}
                            except ProviderRejected as e:
                                c.execute("UPDATE outbox SET state='failed',error=? WHERE id=? AND business_id=? AND state='sending'",(str(e)[:240],oid,bid));c.commit()
                                return self.send(502,{'error':str(e)})
                            except Exception:
                                c.execute("UPDATE outbox SET error=? WHERE id=? AND business_id=? AND state='sending'",('Provider outcome unverified. Check WhatsApp Manager before retrying; no automatic retry.',oid,bid));c.commit()
                                return self.send(502,{'error':'Delivery unverified; check provider status before retrying.'})
                    else: raise ValueError('Message state/action is not valid.')
                else: return self.send(404,{'error':'Not found.'})
                c.commit();return self.send(200,out)
        except LookupError as e: self.send(404,{'error':str(e)})
        except (ValueError,TypeError,json.JSONDecodeError) as e: self.send(400,{'error':str(e)})
        except sqlite3.IntegrityError: self.send(409,{'error':'An account or customer with that email/phone already exists.'})
        except sqlite3.OperationalError as e:
            if 'locked' in str(e).lower(): self.send(503,{'error':'Workspace busy. Refresh and try again.'})
            else: traceback.print_exc();self.send(500,{'error':'Unexpected server error.'})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Unexpected server error.'})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8075);p.add_argument('--no-scheduler',action='store_true');a=p.parse_args()
    server=LocalServer(('127.0.0.1',a.port),Handler)
    try:
        setup(recover=True)
        if not a.no_scheduler: threading.Thread(target=schedule_loop,daemon=True).start()
        print(f'LocalEngage ready: http://127.0.0.1:{server.server_port}',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        STOP_EVENT.set()
        server.server_close()
