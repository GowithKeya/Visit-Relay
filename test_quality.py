"""Reliability regressions against private, temporary synthetic SQLite only."""
import contextlib
import json
import os
import socket
import subprocess
import sys
import threading
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.error import HTTPError
from http.cookiejar import CookieJar
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import server
from sqlite_backup import snapshot


class SQLiteQuality(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="visitrelay-quality-")
        self.directory = Path(self.tmp.name)
        self.source = self.directory / "source.sqlite3"
        self.fake_path = patch.object(server, "DB", self.source)
        self.fake_path.start()
        server.setup()

    def tearDown(self):
        self.fake_path.stop()
        self.tmp.cleanup()

    def test_wal_backup_and_restore_with_sessions_revoked(self):
        with contextlib.closing(sqlite3.connect(self.source)) as live:
            live.execute("PRAGMA journal_mode=WAL")
            live.execute("PRAGMA wal_autocheckpoint=0")
            live.execute(
                "INSERT INTO businesses(name,kind,email,password,salt,created) VALUES(?,?,?,?,?,?)",
                ("Fictional", "gym", "synthetic@example.invalid", server.digest("synthetic-backup-password!", "11"*16), "11"*16, "2027-01-01"),
            )
            bid = live.execute("SELECT id FROM businesses").fetchone()[0]
            live.execute("INSERT INTO sessions(token,business_id,expires,csrf_token) VALUES(?,?,?,?)",
                         ("synthetic-session-hash", bid, 9999999999, "synthetic-csrf"))
            live.execute("INSERT INTO customers(business_id,name,phone,joined) VALUES(?,?,?,?)",
                         (bid, "Fictional member", "+12025550100", "2027-01-01"))
            live.commit()
            self.assertTrue(Path(str(self.source) + "-wal").exists())
            backup = self.directory / "backup.sqlite3"
            snapshot(self.source, backup)
            with contextlib.closing(sqlite3.connect(backup)) as copied:
                self.assertEqual(copied.execute("SELECT name FROM customers").fetchone()[0], "Fictional member")
                self.assertEqual(copied.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)
            restored = self.directory / "restored.sqlite3"
            snapshot(backup, restored, restore=True)
            with contextlib.closing(sqlite3.connect(restored)) as recovered:
                self.assertEqual(recovered.execute("SELECT name FROM customers").fetchone()[0], "Fictional member")
                self.assertEqual(recovered.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
                self.assertEqual(recovered.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(live.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)
            # Verify the user entry point against the freshly restored copy (never source).
            env = {**os.environ, "LOCALENGAGE_DB": str(restored), "WHATSAPP_ENABLE": "0"}
            proc = subprocess.Popen([sys.executable, "-B", "server.py", "--port", "0", "--no-scheduler"],
                                    cwd=Path(__file__).resolve().parent, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                ready = proc.stdout.readline().strip()
                self.assertTrue(ready.startswith("LocalEngage ready:"), ready)
                url = ready.split(" ", 2)[2]
                browser = build_opener(HTTPCookieProcessor(CookieJar()))
                with self.assertRaises(HTTPError) as denied:
                    browser.open(url + "/api/dashboard", timeout=5)
                self.assertEqual(denied.exception.code, 401)
                denied.exception.close()
                with browser.open(Request(url + "/api/login", headers={"Content-Type":"application/json"},
                                       data=json.dumps({"email":"synthetic@example.invalid","password":"synthetic-backup-password!"}).encode()), timeout=5) as r:
                    self.assertEqual(r.status, 200)
                with browser.open(url + "/api/dashboard", timeout=5) as r:
                    self.assertEqual(json.load(r)["customers"][0]["name"], "Fictional member")
            finally:
                proc.terminate()
                proc.wait(timeout=10)
                proc.stdout.close()
            if os.name != "nt":
                self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_refuse_overwrite_and_invalid_source(self):
        existing = self.directory / "existing.sqlite3"
        existing.write_bytes(b"unchanged")
        with self.assertRaises(FileExistsError):
            snapshot(self.source, existing)
        self.assertEqual(existing.read_bytes(), b"unchanged")
        with self.assertRaises(FileExistsError):
            snapshot(self.source, self.source)
        with self.assertRaises(FileNotFoundError):
            snapshot(self.directory / "missing.sqlite3", self.directory / "new.sqlite3")
        corrupt_backup = self.directory / "corrupt-copy.sqlite3"
        with self.assertRaises(sqlite3.Error):
            snapshot(existing, corrupt_backup)
        self.assertFalse(corrupt_backup.exists())
        self.assertEqual(list(self.directory.glob(".visitrelay-snapshot-*")), [])

    def test_login_account_bucket_is_independent_of_ip(self):
        # Some Windows environments limit loopback aliases. Exercise two
        # separate IP addresses when available; no public network is involved.
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.2", 0))
            except OSError:
                self.skipTest("Second loopback address is not available")
        host = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=host.serve_forever, daemon=True)
        thread.start()
        try:
            with server.RATE_LOCK:
                server.LOGIN_ATTEMPTS.clear()
                server.LOGIN_IP_ATTEMPTS.clear()
            def login(source):
                conn = HTTPConnection("127.0.0.1", host.server_port,
                                      source_address=(source, 0), timeout=5)
                try:
                    conn.request("POST", "/api/login",
                                 json.dumps({"email":"unknown@example.invalid","password":"synthetic"}),
                                 {"Content-Type":"application/json"})
                    response = conn.getresponse()
                    response.read()
                    return response.status
                finally:
                    conn.close()
            with patch.object(server, "MAX_LOGIN_PER_ACCOUNT", 1):
                self.assertEqual(login("127.0.0.1"), 401)
                self.assertEqual(login("127.0.0.2"), 429)
        finally:
            host.shutdown()
            host.server_close()
            thread.join(timeout=5)
            with server.RATE_LOCK:
                server.LOGIN_ATTEMPTS.clear()
                server.LOGIN_IP_ATTEMPTS.clear()

    def test_query_plans_use_indexes(self):
        with server.connect() as c:
            checks = [
                ("SELECT * FROM customers WHERE business_id=? ORDER BY name COLLATE NOCASE", (1,), "customer_business_name"),
                ("SELECT * FROM attendance WHERE business_id=? AND day=?", (1,"2027-01-01"), "attendance_business_day"),
                ("DELETE FROM sessions WHERE expires<?", (0,), "session_expiry"),
                ("SELECT input,reply,created FROM chats WHERE business_id=? ORDER BY id DESC LIMIT 25", (1,), "chats_business_id"),
            ]
            for query, args, expected in checks:
                plan = " ".join(str(row[3]) for row in c.execute("EXPLAIN QUERY PLAN " + query, args))
                self.assertIn(expected, plan)
                self.assertNotIn("USE TEMP B-TREE", plan)


if __name__ == "__main__":
    unittest.main(verbosity=2)
