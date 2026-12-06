"""Accès SQLite : connexion (WAL, clés étrangères), migrations versionnées, intégrité, sauvegarde, verrou d'instance."""
from __future__ import annotations

import fcntl
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class DatabaseError(RuntimeError):
    pass


def connect(path: Path | str, busy_timeout_ms: int = 5000) -> sqlite3.Connection:
    """Connexion en mode autocommit explicite : les transactions sont gérées par `StateStore.tx()`."""
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=busy_timeout_ms / 1000)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    return conn


def integrity_check(conn: sqlite3.Connection) -> None:
    rows = [r[0] for r in conn.execute("PRAGMA integrity_check")]
    if rows != ["ok"]:
        raise DatabaseError(f"intégrité SQLite compromise : {rows[:3]}")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise DatabaseError("violations de clés étrangères")


def _available(directory: Path) -> list[tuple[int, str, Path]]:
    out = []
    for p in sorted(directory.glob("*.sql")):
        m = _NAME.match(p.name)
        if not m:
            raise DatabaseError(f"nom de migration invalide : {p.name}")
        out.append((int(m.group(1)), m.group(2), p))
    versions = [v for v, _, _ in out]
    if versions != list(range(1, len(versions) + 1)):
        raise DatabaseError(f"suite de migrations non contiguë : {versions}")
    return out


def current_version(conn: sqlite3.Connection) -> int:
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
    return conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0] if has else 0


def migrate(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Applique les migrations manquantes, chacune dans sa transaction. Refuse une base plus récente que le code."""
    available = _available(directory)
    cur = current_version(conn)
    if cur > len(available):
        raise DatabaseError(f"base en version {cur}, code connaît {len(available)} : mise à jour du code requise")
    applied = []
    for version, name, path in available:
        if version <= cur:
            continue
        now = datetime.now(timezone.utc).isoformat()
        script = (f"BEGIN IMMEDIATE;\n{path.read_text('utf-8')}\n"
                  f"INSERT INTO schema_migrations(version,name,applied_at) VALUES({version},'{name}','{now}');\nCOMMIT;")
        try:
            conn.executescript(script)
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise DatabaseError(f"migration {version}_{name} échouée : {e}") from e
        applied.append(version)
    return applied


def backup_database(conn: sqlite3.Connection, dest: Path) -> None:
    """Sauvegarde cohérente avec WAL via l'API de sauvegarde SQLite, puis vérification d'intégrité."""
    dest = Path(dest)
    if dest.exists():
        raise FileExistsError(dest)
    target = sqlite3.connect(str(dest))
    try:
        conn.backup(target)
    finally:
        target.close()
    check = connect(dest)
    try:
        integrity_check(check)
    finally:
        check.close()


class InstanceLock:
    """Une seule instance active par base (CLAUDE.md §9) : verrou `flock` non bloquant."""

    def __init__(self, path: Path | str, timeout: float = 0.0):
        self.path = Path(path)
        self.timeout = timeout  # attente bornée (s) : utile pour des appels CLI courts successifs
        self._fd = None

    def acquire(self) -> "InstanceLock":
        self._fd = open(self.path, "a+")
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError as e:
                if time.monotonic() >= deadline:
                    self._fd.close(); self._fd = None
                    raise DatabaseError(f"une autre instance utilise déjà cette base ({self.path})") from e
                time.sleep(0.1)

    def release(self) -> None:
        if self._fd:
            fcntl.flock(self._fd, fcntl.LOCK_UN); self._fd.close(); self._fd = None

    __enter__ = acquire
    def __exit__(self, *exc): self.release()
