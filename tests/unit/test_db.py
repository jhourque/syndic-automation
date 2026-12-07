import sqlite3, tempfile, threading, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from syndic.services import db
from syndic.services.state import StateStore

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[2]


def fresh(path=":memory:"):
    c = db.connect(path); db.migrate(c); return c


class SchemaTests(unittest.TestCase):
    def test_migrate_idempotent_and_versioned(self):
        c = db.connect(":memory:")
        self.assertEqual(db.migrate(c), [1, 2]); self.assertEqual(db.migrate(c), []); self.assertEqual(db.current_version(c), 2)
        db.integrity_check(c)

    def test_schema_sql_matches_migrations(self):
        a = fresh(); b = sqlite3.connect(":memory:"); b.executescript((ROOT / "database" / "schema.sql").read_text())
        q = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY 1,2"
        self.assertEqual([tuple(r) for r in a.execute(q)], [tuple(r) for r in b.execute(q)])

    def test_required_tables(self):
        names = {r[0] for r in fresh().execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"schema_migrations", "email_events", "tasks", "operations", "documents",
                         "checkpoints", "audit_log", "approvals", "outbox"} <= names)

    def test_constraints(self):
        c = fresh(); s = StateStore(c)
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("INSERT INTO tasks(idempotency_key,title,status,created_at,updated_at) VALUES('k','t','BOGUS','x','x')")
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("INSERT INTO documents(drive_file_id,path,sha256,email_event_id,created_at) VALUES('a','a','h',999,'x')")
        s.audit("e")
        for sql in ("UPDATE audit_log SET actor='x'", "DELETE FROM audit_log"):
            with self.assertRaises(sqlite3.IntegrityError): c.execute(sql)

    def test_newer_database_refused_and_bad_migrations_rejected(self):
        c = fresh(); c.execute("INSERT INTO schema_migrations VALUES(99,'futur','x')")
        with self.assertRaises(db.DatabaseError): db.migrate(c)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "0002_x.sql").write_text("SELECT 1;")
            with self.assertRaises(db.DatabaseError): db.migrate(db.connect(":memory:"), Path(d))  # non contiguë

    def test_migration_v1_to_v2_keeps_data_and_rolls_back_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "0001_initial.sql").write_text((ROOT / "database/migrations/0001_initial.sql").read_text())
            c = db.connect(":memory:"); db.migrate(c, d)
            StateStore(c).create_task("k", "garder", now=T0)
            (d / "0002_note.sql").write_text("ALTER TABLE tasks ADD COLUMN note TEXT;")
            self.assertEqual(db.migrate(c, d), [2])
            self.assertEqual(c.execute("SELECT title, note FROM tasks").fetchone()[:], ("garder", None))
            (d / "0003_casse.sql").write_text("ALTER TABLE tasks ADD COLUMN ok TEXT; SELECT * FROM table_inexistante;")
            with self.assertRaises(db.DatabaseError): db.migrate(c, d)
            self.assertEqual(db.current_version(c), 2)
            self.assertNotIn("ok", [r[1] for r in c.execute("PRAGMA table_info(tasks)")])  # annulée


class ConcurrencyAndBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.db = Path(self.tmp.name) / "s.db"; fresh(self.db).close()
    def tearDown(self): self.tmp.cleanup()

    def test_wal_enabled(self):
        self.assertEqual(db.connect(self.db).execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_instance_lock_single_holder(self):
        with db.InstanceLock(Path(self.tmp.name) / "l.lock"):
            with self.assertRaises(db.DatabaseError): db.InstanceLock(Path(self.tmp.name) / "l.lock").acquire()
        db.InstanceLock(Path(self.tmp.name) / "l.lock").acquire().release()

    def test_concurrent_claims_never_double_claim(self):
        s = StateStore(db.connect(self.db))
        for i in range(10): s.create_task(f"t{i}", f"t{i}", kind="PROCESSING", now=T0)
        got, lock = [], threading.Lock()
        def worker(name):
            st = StateStore(db.connect(self.db))
            while (t := st.claim_task(name, now=T0)) is not None:
                with lock: got.append(t["id"])
        th = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
        [x.start() for x in th]; [x.join() for x in th]
        self.assertEqual(sorted(got), list(range(1, 11)))  # chacune exactement une fois

    def test_write_lock_contention_reports_busy(self):
        a = db.connect(self.db); b = db.connect(self.db, busy_timeout_ms=50)
        a.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError): b.execute("BEGIN IMMEDIATE")
        a.execute("ROLLBACK")

    def test_backup_restore(self):
        s = StateStore(db.connect(self.db)); s.create_task("k", "avant", now=T0)
        bak = Path(self.tmp.name) / "bak.db"; db.backup_database(s.conn, bak)
        s.create_task("k2", "après", now=T0)
        restored = db.connect(bak)
        self.assertEqual([r[0] for r in restored.execute("SELECT title FROM tasks")], ["avant"])
        with self.assertRaises(FileExistsError): db.backup_database(s.conn, bak)

    def test_lease_expiry_and_finish_ownership(self):
        s = StateStore(db.connect(self.db), max_attempts=3); s.create_task("k", "t", kind="PROCESSING", now=T0)
        t = s.claim_task("a", lease_seconds=60, now=T0)
        self.assertIsNone(s.claim_task("b", now=T0 + timedelta(seconds=30)))          # bail valide
        t2 = s.claim_task("b", now=T0 + timedelta(seconds=61))                          # bail expiré
        self.assertEqual(t2["id"], t["id"])
        with self.assertRaises(PermissionError): s.finish_task(t["id"], "a", now=T0)   # a a perdu son bail
        self.assertEqual(s.finish_task(t["id"], "b", ok=False, error="x", now=T0), "RETRYABLE_ERROR")
        s.claim_task("c", now=T0 + timedelta(seconds=200))
        self.assertEqual(s.finish_task(t["id"], "c", ok=False, error="x", now=T0), "FAILED")  # max_attempts atteint

    def test_idempotent_creation(self):
        s = StateStore(db.connect(self.db))
        _, c1 = s.record_email_event("m1", "t1", T0); _, c2 = s.record_email_event("m1", "t1", T0)
        self.assertEqual((c1, c2), (True, False))
        s.create_task("k", "t", now=T0); s.create_task("k", "t", now=T0)
        self.assertEqual(s.conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
