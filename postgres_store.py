"""Hosted PostgreSQL storage, compatible with the audited local SQL operations.
No fallback to local disk or automatic schema creation in production."""
import contextlib
import os
import re
import sqlite3
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from psycopg.pq import TransactionStatus

ROOT = Path(__file__).resolve().parent
LOCK = 98273161
class Record(dict):
    def __getitem__(self, key):
        if isinstance(key, int): return list(self.values())[key]
        return super().__getitem__(key)

class Cursor:
    def __init__(self, cur, lastrowid=None):
        self.cur=cur
        self.rowcount=cur.rowcount
        self.lastrowid=lastrowid
    def fetchone(self):
        r=self.cur.fetchone()
        return Record(r) if r is not None else None
    def fetchall(self): return [Record(x) for x in self.cur.fetchall()]
    def __iter__(self): return (Record(x) for x in self.cur)

def deployment_mode():
    mode=os.environ.get('VISITRELAY_MODE','production')
    if mode not in ('production','demo'): raise RuntimeError('Invalid deployment mode.')
    return mode

def open_db():
    url=os.environ.get('DATABASE_URL','').strip()
    if not url: raise RuntimeError('DATABASE_URL required; hosted database not configured.')
    # Use explicit TLS verification for your provider in DATABASE_URL (sslmode=verify-full).
    # Local temporary PostgreSQL may be used only in tests, under explicitly private test environment.
    from psycopg.conninfo import conninfo_to_dict
    opts=conninfo_to_dict(url)
    local_test=(os.environ.get('VISITRELAY_TEST')=='1' and not os.environ.get('VERCEL') and opts.get('host') in ('127.0.0.1','localhost','::1'))
    if not local_test:
        if opts.get('sslmode') not in ('require','verify-ca','verify-full'):
            raise RuntimeError('DATABASE_URL must enforce TLS.')
    return psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=5, prepare_threshold=None)

class DB:
    next_day_only=True
    def __init__(self, conn): self.conn=conn
    @property
    def in_transaction(self):
        return self.conn.info.transaction_status != TransactionStatus.IDLE
    def begin(self):
        # Initial single-instance workload: a cross-instance transaction lock
        # preserves the same coherent snapshot guarantee as SQLite's writer lock.
        # All requests use it; optimize by tenant before scaling.
        if not self.in_transaction:
            self.conn.execute('BEGIN')
            self.conn.execute('SET LOCAL search_path = visitrelay, pg_catalog')
            self.conn.execute("SET LOCAL lock_timeout = '8s'")
            self.conn.execute("SET LOCAL statement_timeout = '15s'")
            self.conn.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,))
            m=self.conn.execute('SELECT mode FROM deployment_mode WHERE id=1').fetchone()
            if not m or m['mode']!=deployment_mode(): raise RuntimeError('Database deployment mode mismatch.')
    def execute(self, sql, args=()):
        if sql.strip().upper()=='BEGIN IMMEDIATE':
            self.begin()
            return None
        self.begin()
        sql=sql.replace('ORDER BY name COLLATE NOCASE','ORDER BY lower(name), id')
        sql=sql.replace('INSERT OR IGNORE INTO outbox','INSERT INTO outbox')
        if sql.startswith('INSERT INTO outbox') and 'WHERE EXISTS' in sql and 'ON CONFLICT' not in sql:
            sql += ' ON CONFLICT (business_id,customer_id,kind,occurrence) DO NOTHING'
        sql=sql.replace(')) WHERE business_id=? AND id=?',' ) AS visits) WHERE business_id=? AND id=?')
        generated=bool(re.match(r'INSERT INTO (businesses|customers|appointments)\(',sql,re.I))
        if generated: sql += ' RETURNING id'
        try:
            cur=self.conn.execute(sql.replace('?', '%s'),tuple(args))
            key=cur.fetchone()['id'] if generated else None
            return Cursor(cur,key)
        except psycopg.IntegrityError as e: raise sqlite3.IntegrityError('Constraint conflict') from e
        except (psycopg.errors.LockNotAvailable, psycopg.errors.QueryCanceled) as e: raise sqlite3.OperationalError('locked') from e
    def commit(self):
        if self.in_transaction: self.conn.execute('COMMIT')
    def rollback(self):
        if self.in_transaction: self.conn.execute('ROLLBACK')

@contextlib.contextmanager
def connect():
    conn=open_db()
    c=DB(conn)
    try:
        c.begin()
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        conn.close()

def migrate():
    """Run on a NEW empty managed database before deployment; never invoked by requests."""
    with open_db() as conn:
        conn.execute('BEGIN')
        try:
            conn.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,))
            conn.execute('CREATE SCHEMA IF NOT EXISTS visitrelay')
            conn.execute('REVOKE ALL ON SCHEMA visitrelay FROM PUBLIC')
            conn.execute('SET LOCAL search_path = visitrelay, pg_catalog')
            conn.execute((ROOT/'postgres_schema.sql').read_text(),prepare=False)
            conn.execute('INSERT INTO deployment_mode(id,mode) VALUES(1,%s) ON CONFLICT DO NOTHING',(deployment_mode(),))
            m=conn.execute('SELECT mode FROM deployment_mode WHERE id=1').fetchone()
            if not m or m['mode']!=deployment_mode(): raise RuntimeError('Refusing to switch production/demo database mode.')
            conn.execute('COMMIT')
        except Exception:
            conn.execute('ROLLBACK')
            raise

if __name__=='__main__':
    migrate()
    print('Visit Relay PostgreSQL schema initialized.')
