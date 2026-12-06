"""CLI déterministe. DEV uniquement pour l'instant : adaptateurs locaux/mock, verrou d'instance, aucune action externe.

  python -m syndic.cli init-db   [--data-dir data/dev]
  python -m syndic.cli recover   [--data-dir data/dev]
  python -m syndic.cli status    [--data-dir data/dev]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from syndic.adapters.gmail_mock import GmailMockAdapter
from syndic.adapters.local_drive import LocalDriveAdapter
from syndic.services import db
from syndic.services.recovery import recover
from syndic.services.state import StateStore


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="syndic")
    ap.add_argument("command", choices=["init-db", "recover", "status"])
    ap.add_argument("--data-dir", default="data/dev", type=Path)
    a = ap.parse_args(argv)
    d = a.data_dir
    (d / "state").mkdir(parents=True, exist_ok=True)
    try:
        with db.InstanceLock(d / "state" / "syndic.lock"):
            conn = db.connect(d / "state" / "syndic.db")
            if a.command == "init-db":
                print(json.dumps({"migrations_applied": db.migrate(conn), "version": db.current_version(conn)}))
            elif a.command == "recover":
                rep = recover(StateStore(conn), GmailMockAdapter(d / "gmail"), LocalDriveAdapter(d / "drive"))
                print(json.dumps(rep.__dict__, indent=2, ensure_ascii=False))
            else:
                db.integrity_check(conn)
                rows = conn.execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status").fetchall()
                print(json.dumps({"version": db.current_version(conn), "tasks": {r["status"]: r["n"] for r in rows}}))
    except db.DatabaseError as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
