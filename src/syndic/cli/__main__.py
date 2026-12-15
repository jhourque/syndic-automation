"""CLI déterministe `python -m syndic.cli <groupe> <commande>`. DEV uniquement (adaptateurs locaux)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from syndic.cli import commands as c
from syndic.services import accounting, config, db


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="syndic")
    ap.add_argument("--data-dir", type=Path, default=Path(os.environ.get("SYNDIC_DATA_DIR", "data/dev")))
    groups = ap.add_subparsers(dest="group", required=True)

    def cmd(sub, name, fn, **args):
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        for k, kw in args.items():
            p.add_argument(f"--{k.replace('_', '-')}", **({"required": True} | kw))
        return p

    for name, fn in (("init-db", c.init_db), ("recover", c.do_recover), ("status", c.status), ("health", c.health)):
        groups.add_parser(name).set_defaults(fn=fn)

    p = groups.add_parser("poll"); p.set_defaults(fn=c.poll); p.add_argument("--quiet-if-idle", action="store_true")
    p = groups.add_parser("backup-cloud"); p.set_defaults(fn=c.backup_cloud); p.add_argument("--quiet-if-ok", action="store_true")
    cmd(groups, "backup-db", c.backup_db, db={}, dest={})
    cmd(groups, "verify-db", c.verify_db, db={})
    groups.add_parser("doctor").set_defaults(fn=c.doctor)
    g = groups.add_parser("backup").add_subparsers(dest="cmd", required=True)
    cmd(g, "manifest", c.bk_manifest, dir={}, git_revision={"required": False}, image={"required": False}, hermes_version={"required": False},
        hermes_digest={"required": False}, cert_sha256={"required": False}, label={"required": False}, arch={"required": False}, schema_version={"required": False})
    cmd(g, "verify", c.bk_verify, dir={}); cmd(g, "prune", c.bk_prune, root={}, keep={}); cmd(g, "resolve", c.bk_resolve, root={}, ref={})
    g = groups.add_parser("release").add_subparsers(dest="cmd", required=True)
    p = cmd(g, "record", c.release_record, dir={}); p.add_argument("--field", action="append", default=[], help="clé=valeur")

    g = groups.add_parser("admin").add_subparsers(dest="cmd", required=True)
    cmd(g, "show", c.admin_show); cmd(g, "validate", c.admin_validate)

    g = groups.add_parser("accounting").add_subparsers(dest="cmd", required=True)
    cmd(g, "prepare-call", c.acc_prepare, amount={"help": "ex. 1234,56"}, period={"help": "ex. 2026-T1"},
        label={}, type={"required": False, "default": None, "help": "type d'opération (exceptions de répartition)"})
    cmd(g, "show", c.acc_show, key={})
    cmd(g, "reconcile", c.acc_reconcile, key={}, payments={"help": "fichier JSON [{lot, amount_cents, ...}]"})
    cmd(g, "notices", c.acc_notices, key={}, label={}, due={"help": "AAAA-MM-JJ"})

    g = groups.add_parser("ag").add_subparsers(dest="cmd", required=True)
    cmd(g, "search", c.ag_search, query={})
    cmd(g, "create", c.ag_create, date={"help": "AAAA-MM-JJ"}, place={"required": False}, kind={"required": False, "default": "ordinaire"})
    cmd(g, "show", c.ag_show, key={})
    cmd(g, "agenda-add", c.ag_agenda_add, key={}, title={}, majority={"help": "art24 | art25 | art26"},
        description={"required": False}, position={"required": False})
    cmd(g, "convocations", c.ag_convocations, key={}, as_of={"required": False, "help": "date du jour simulée (DEV)"}).add_argument(
        "--even-if-late", action="store_true")
    cmd(g, "mark-convoked", c.ag_mark_convoked, key={}, on={"help": "date réelle d'envoi AAAA-MM-JJ"}, approved_by={})
    cmd(g, "open", c.ag_open, key={}, approved_by={})
    cmd(g, "attendance", c.ag_attendance, key={}, lot={}, mode={"help": "present | represente | absent"},
        attendee={"required": False}, recorded_by={})
    cmd(g, "vote", c.ag_vote, key={}, item={"help": "numéro de résolution"}, votes={"help": "LOT-1=pour,LOT-2=contre,LOT-3=abstention"}, recorded_by={})
    cmd(g, "tally", c.ag_tally, key={}, item={})
    cmd(g, "close", c.ag_close, key={}, approved_by={})
    cmd(g, "minutes", c.ag_minutes, key={})
    cmd(g, "validate-minutes", c.ag_validate_minutes, key={}, approved_by={})

    g = groups.add_parser("documents").add_subparsers(dest="cmd", required=True)
    cmd(g, "search", c.doc_search, query={"required": False}, folder={"required": False}, sha256={"required": False})
    cmd(g, "to-validate", c.doc_to_validate); cmd(g, "metadata", c.doc_metadata, path={})
    cmd(g, "classify", c.doc_classify, path={"help": "pièce dans 05_HERMES/DOCUMENTS_A_VALIDER"},
        folder={"help": "ex. 04_TRAVAUX_CONTRATS/TOITURE_2026 (créé si absent)"}, approved_by={"help": "nom de l'humain qui valide"},
        type={"required": False, "default": None, "help": "ex. devis, contrat"})

    g = groups.add_parser("emails").add_subparsers(dest="cmd", required=True)
    cmd(g, "list", c.em_list, query={"required": False}, label={"required": False})
    cmd(g, "show", c.em_show, id={})
    cmd(g, "ingest", c.em_ingest, id={}, dossier={"required": False})
    cmd(g, "draft-reply", c.em_draft, id={}, body={"required": False}, body_file={"required": False})
    cmd(g, "send", c.em_send, correlation={}, approved_by={"help": "nom de la personne qui valide"})

    g = groups.add_parser("followup").add_subparsers(dest="cmd", required=True)
    cmd(g, "list", c.fu_list); cmd(g, "overdue", c.fu_overdue); cmd(g, "anomalies", c.fu_anomalies)
    cmd(g, "complete", c.fu_complete, key={}, by={"help": "nom de la personne"})
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    ctx = None
    try:
        ctx = c.Ctx(a.data_dir)
        out = a.fn(ctx, a)
        if out is not None:
            print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return 0
    except (c.CliError, config.ConfigError, accounting.AccountingError, db.DatabaseError, KeyError, ValueError,
            PermissionError, RuntimeError, FileNotFoundError, json.JSONDecodeError) as e:
        print(json.dumps({"error": type(e).__name__, "message": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        if ctx: ctx.close()


if __name__ == "__main__":
    raise SystemExit(main())
