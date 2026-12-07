"""Cycle d'une assemblée générale : préparation, convocations (brouillons), séance, votes, clôture, projet de PV.

Garde-fous : aucun envoi (brouillons seulement) ; la date réelle d'envoi des convocations et chaque clôture ou
validation sont déclarées par un humain nommé ; un résultat n'est qu'un calcul tant que le PV n'est pas validé.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from syndic.adapters.base import DocumentRepository, MailRepository
from syndic.models import status as S
from syndic.services import assembly as A
from syndic.services.accounting import fmt  # noqa: F401  (réservé aux montants éventuels)
from syndic.services.state import StateStore
from syndic.workflows.outbound import create_draft_tracked

MINUTES_DRAFT_DIR = "05_HERMES/RAPPORTS"
MINUTES_DIR = "02_ASSEMBLEES_GENERALES"


def _need(by: str, what: str = "action") -> None:
    if not by or not by.strip():
        raise A.AssemblyError(f"{what} : nom de l'administrateur obligatoire")


def _get(state: StateStore, key: str):
    a = state.conn.execute("SELECT * FROM assemblies WHERE key=?", (key,)).fetchone()
    if a is None:
        raise KeyError(f"assemblée introuvable : {key}")
    return a


def _phase(a, *allowed: str) -> None:
    if a["phase"] not in allowed:
        raise A.AssemblyError(f"phase « {a['phase']} » : action possible seulement en {', '.join(allowed)}")


def _iso(now: datetime | None) -> str:
    return (now or datetime.now().astimezone()).isoformat()


def _items(state: StateStore, a):
    return state.conn.execute("SELECT * FROM agenda_items WHERE assembly_id=? ORDER BY position", (a["id"],)).fetchall()


def create(state: StateStore, cfg: dict[str, Any], held_on: str, place: str | None, kind: str = "ORDINAIRE",
           now: datetime | None = None) -> dict[str, Any]:
    r = A.rules(cfg)
    day = date.fromisoformat(held_on)
    place = place or r.get("lieu_par_defaut")
    if not place or place == "A_RENSEIGNER":
        raise A.AssemblyError("lieu de l'assemblée à fournir (--place) ou à configurer (assemblee.lieu_par_defaut)")
    key = f"ag-{held_on}"
    deadline = A.convocation_deadline(day, cfg)
    with state.tx():
        cur = state.conn.execute("INSERT OR IGNORE INTO assemblies(key,kind,held_on,place,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                                 (key, kind, held_on, place, _iso(now), _iso(now)))
        if cur.rowcount == 1:
            state.audit("assembly.created", subject=key, details={"held_on": held_on, "kind": kind}, now=now)
    state.create_task(f"ag:{key}:convocations", f"Envoyer les convocations de l'AG du {held_on} au plus tard le {deadline.isoformat()}",
                      kind="FOLLOWUP", priority=2, due_date=deadline.isoformat(), source_type="assembly", source_ref=key, now=now)
    return {"assembly": key, "created": cur.rowcount == 1, "held_on": held_on, "place": place,
            "convocation_deadline": deadline.isoformat(), "phase": _get(state, key)["phase"]}


def add_item(state: StateStore, cfg: dict[str, Any], key: str, title: str, description: str | None, majority: str,
             position: int | None = None, now: datetime | None = None) -> dict[str, Any]:
    if majority not in A.rules(cfg)["majorites"]:
        raise A.AssemblyError(f"majorité inconnue : {majority} (disponibles : {', '.join(A.rules(cfg)['majorites'])})")
    a = _get(state, key); _phase(a, "PREPARATION")
    with state.tx():
        pos = position or (state.conn.execute("SELECT COALESCE(MAX(position),0)+1 FROM agenda_items WHERE assembly_id=?", (a["id"],)).fetchone()[0])
        state.conn.execute("INSERT INTO agenda_items(assembly_id,position,title,description,majority) VALUES(?,?,?,?,?)",
                           (a["id"], pos, title, description, majority))
        state.audit("assembly.agenda_added", subject=key, details={"position": pos, "title": title, "majority": majority}, now=now)
    return {"assembly": key, "position": pos, "title": title, "majority": majority}


def prepare_convocations(state: StateStore, mail: MailRepository, copro: dict[str, Any], cfg: dict[str, Any], key: str,
                         today: date, even_if_late: bool = False, now: datetime | None = None) -> dict[str, Any]:
    a = _get(state, key); _phase(a, "PREPARATION", "CONVOCATIONS_PREPAREES")
    items = _items(state, a)
    if not items:
        raise A.AssemblyError("ordre du jour vide : ajouter au moins une résolution (ag agenda-add)")
    held = date.fromisoformat(a["held_on"]); deadline = A.convocation_deadline(held, cfg)
    if today > deadline and not even_if_late:
        raise A.AssemblyError(f"délai de convocation dépassé (limite {deadline.isoformat()}, aujourd'hui {today.isoformat()}) : "
                              "reporter l'AG ; --even-if-late pour préparer quand même les brouillons")
    agenda = "\n".join(f"  {i['position']}. {i['title']} (majorité : {A.rules(cfg)['majorites'][i['majority']].get('libelle', i['majority'])})"
                       + (f"\n     {i['description']}" if i["description"] else "") for i in items)
    drafts, skipped = [], []
    for lot in copro["lots"]:
        email = lot.get("email")
        if not email or email == "A_RENSEIGNER":
            skipped.append({"lot": lot["id"], "reason": "adresse email non renseignée"}); continue
        body = (f"Bonjour,\n\nVous êtes convoqué(e) à l'assemblée générale {a['kind'].lower()} de la copropriété "
                f"{copro.get('nom', '')}\nle {a['held_on']}, lieu : {a['place']} (lot {lot['id']}).\n\nOrdre du jour :\n{agenda}\n\n"
                "Les documents préparatoires (comptes, budget, devis) sont joints ou disponibles sur demande.\n"
                "Ce message est un brouillon préparé pour validation par le syndic ; il n'a pas été envoyé.\n")
        d = create_draft_tracked(state, mail, f"convoc-{key}-{lot['id']}", [email],
                                 f"Convocation à l'assemblée générale du {a['held_on']}", body, now=now)
        drafts.append({"lot": lot["id"], "draft_id": d.draft_id})
    with state.tx():
        state.conn.execute("UPDATE assemblies SET phase='CONVOCATIONS_PREPAREES', updated_at=? WHERE id=?", (_iso(now), a["id"]))
        state.audit("assembly.convocations_prepared", subject=key, details={"drafts": len(drafts), "late": today > deadline}, now=now)
    return {"assembly": key, "drafts": drafts, "skipped": skipped, "sent": 0, "deadline": deadline.isoformat(),
            "late": today > deadline, "next": "VALIDATION HUMAINE : envoyer vous-même, puis déclarer la date avec `ag mark-convoked`."}


def mark_convoked(state: StateStore, cfg: dict[str, Any], key: str, convoked_on: str, by: str,
                  now: datetime | None = None) -> dict[str, Any]:
    _need(by, "mark-convoked")
    a = _get(state, key); _phase(a, "CONVOCATIONS_PREPAREES")
    sent = date.fromisoformat(convoked_on); held = date.fromisoformat(a["held_on"])
    if not A.convocation_regular(held, sent, cfg):
        raise A.AssemblyError(f"convocation irrégulière : envoyée le {convoked_on}, limite "
                              f"{A.convocation_deadline(held, cfg).isoformat()} : l'AG doit être reportée")
    with state.tx():
        state.conn.execute("UPDATE assemblies SET phase='CONVOQUEE', convoked_on=?, convoked_by=?, updated_at=? WHERE id=?",
                           (convoked_on, by, _iso(now), a["id"]))
        state.audit("assembly.convoked", actor=by, subject=key, details={"convoked_on": convoked_on}, now=now)
    t = state.get_task(f"ag:{key}:convocations")
    if t is not None and t["status"] != S.COMPLETED:
        state.complete_followup(f"ag:{key}:convocations", by, now=now)
    return {"assembly": key, "phase": "CONVOQUEE", "convoked_on": convoked_on}


def open_session(state: StateStore, key: str, by: str, now: datetime | None = None) -> dict[str, Any]:
    _need(by, "open")
    a = _get(state, key); _phase(a, "CONVOQUEE")
    with state.tx():
        state.conn.execute("UPDATE assemblies SET phase='SEANCE', opened_by=?, updated_at=? WHERE id=?", (by, _iso(now), a["id"]))
        state.audit("assembly.opened", actor=by, subject=key, now=now)
    return {"assembly": key, "phase": "SEANCE"}


def record_attendance(state: StateStore, copro: dict[str, Any], key: str, lot: str, mode: str, attendee: str | None,
                      by: str, now: datetime | None = None) -> dict[str, Any]:
    _need(by, "attendance")
    a = _get(state, key); _phase(a, "SEANCE")
    mode = mode.upper()
    if mode not in ("PRESENT", "REPRESENTE", "ABSENT"):
        raise A.AssemblyError("mode : present, represente ou absent")
    if lot not in {l["id"] for l in copro["lots"]}:
        raise A.AssemblyError(f"lot inconnu : {lot}")
    if mode in ("PRESENT", "REPRESENTE") and not (attendee and attendee.strip()):
        raise A.AssemblyError("nom de la personne présente ou du mandataire obligatoire (--attendee)")
    with state.tx():
        voted = state.conn.execute("SELECT COUNT(*) FROM votes v JOIN agenda_items i ON i.id=v.agenda_item_id "
                                   "WHERE i.assembly_id=? AND v.lot_id=?", (a["id"], lot)).fetchone()[0]
        if voted and mode == "ABSENT":
            raise A.AssemblyError(f"{lot} a déjà voté : présence non modifiable")
        state.conn.execute("INSERT INTO attendance(assembly_id,lot_id,mode,attendee,recorded_by,recorded_at) VALUES(?,?,?,?,?,?) "
                           "ON CONFLICT(assembly_id,lot_id) DO UPDATE SET mode=excluded.mode, attendee=excluded.attendee, "
                           "recorded_by=excluded.recorded_by, recorded_at=excluded.recorded_at",
                           (a["id"], lot, mode, attendee, by, _iso(now)))
        state.audit("assembly.attendance", actor=by, subject=key, details={"lot": lot, "mode": mode, "attendee": attendee}, now=now)
    return {"assembly": key, "lot": lot, "mode": mode, "attendee": attendee}


def _present(state: StateStore, a) -> set[str]:
    return {r["lot_id"] for r in state.conn.execute(
        "SELECT lot_id FROM attendance WHERE assembly_id=? AND mode IN ('PRESENT','REPRESENTE')", (a["id"],))}


def record_votes(state: StateStore, key: str, position: int, votes: dict[str, str], by: str,
                 now: datetime | None = None) -> dict[str, Any]:
    _need(by, "vote")
    a = _get(state, key); _phase(a, "SEANCE")
    item = state.conn.execute("SELECT * FROM agenda_items WHERE assembly_id=? AND position=?", (a["id"], position)).fetchone()
    if item is None:
        raise KeyError(f"résolution {position} introuvable")
    present = _present(state, a)
    clean = {}
    for lot, v in votes.items():
        v = v.upper()
        if v not in A.VOTES:
            raise A.AssemblyError(f"vote invalide pour {lot} : {v} (pour, contre, abstention)")
        if lot not in present:
            raise A.AssemblyError(f"{lot} n'est pas déclaré présent ou représenté : enregistrer la présence d'abord")
        clean[lot] = v
    with state.tx():
        for lot, v in clean.items():
            prior = state.conn.execute("SELECT vote FROM votes WHERE agenda_item_id=? AND lot_id=?", (item["id"], lot)).fetchone()
            if prior is not None:
                if prior["vote"] != v:
                    raise A.AssemblyError(f"{lot} a déjà voté {prior['vote']} sur la résolution {position} : aucune modification silencieuse")
                continue
            state.conn.execute("INSERT INTO votes(agenda_item_id,lot_id,vote,recorded_by,recorded_at) VALUES(?,?,?,?,?)",
                               (item["id"], lot, v, by, _iso(now)))
        state.audit("assembly.votes", actor=by, subject=key, details={"position": position, "votes": clean}, now=now)
    return {"assembly": key, "position": position, "recorded": clean}


def _votes_of(state: StateStore, item_id: int) -> dict[str, str]:
    return {r["lot_id"]: r["vote"] for r in state.conn.execute("SELECT lot_id,vote FROM votes WHERE agenda_item_id=?", (item_id,))}


def tally(state: StateStore, copro: dict[str, Any], cfg: dict[str, Any], key: str, position: int) -> dict[str, Any]:
    a = _get(state, key)
    item = state.conn.execute("SELECT * FROM agenda_items WHERE assembly_id=? AND position=?", (a["id"], position)).fetchone()
    if item is None:
        raise KeyError(f"résolution {position} introuvable")
    voix = A.tantiemes(copro); votes = _votes_of(state, item["id"])
    missing = sorted(_present(state, a) - set(votes))
    res = A.evaluate(item["majority"], votes, voix, cfg)
    return {"assembly": key, "position": position, "title": item["title"], "provisional": bool(missing),
            "missing_votes": missing, **res, "note": "Résultat calculé, non validé : décision seulement après validation du PV par l'administrateur."}


def close_session(state: StateStore, copro: dict[str, Any], cfg: dict[str, Any], key: str, by: str,
                  now: datetime | None = None) -> dict[str, Any]:
    _need(by, "close")
    a = _get(state, key); _phase(a, "SEANCE")
    voix = A.tantiemes(copro)
    if {l["id"] for l in copro["lots"]} - {r["lot_id"] for r in state.conn.execute("SELECT lot_id FROM attendance WHERE assembly_id=?", (a["id"],))}:
        raise A.AssemblyError("présence non renseignée pour tous les lots (utiliser « absent » pour les absents)")
    present = _present(state, a)
    q = A.quorum(sum(voix[l] for l in present), sum(voix.values()), cfg)
    if not q["reached"]:
        raise A.AssemblyError(f"quorum non atteint : {q}")
    results = []
    for it in _items(state, a):
        missing = sorted(present - set(_votes_of(state, it["id"])))
        if missing:
            raise A.AssemblyError(f"résolution {it['position']} : votes manquants pour {', '.join(missing)} (saisir « abstention » si besoin)")
        results.append((it, A.evaluate(it["majority"], _votes_of(state, it["id"]), voix, cfg)))
    with state.tx():
        for it, res in results:
            state.conn.execute("UPDATE agenda_items SET result=? WHERE id=?", (json.dumps(res, ensure_ascii=False, sort_keys=True), it["id"]))
        state.conn.execute("UPDATE assemblies SET phase='CLOTUREE', closed_by=?, updated_at=? WHERE id=?", (by, _iso(now), a["id"]))
        state.audit("assembly.closed", actor=by, subject=key, details={"quorum": q}, now=now)
    for it, res in results:
        if res["adopted"]:
            state.create_task(f"ag:{key}:suivi:{it['position']}", f"AG {a['held_on']} : suivre la résolution {it['position']} « {it['title']} » (résultat à valider via le PV)",
                              kind="FOLLOWUP", priority=1, source_type="assembly", source_ref=key, now=now)
    return {"assembly": key, "phase": "CLOTUREE", "quorum": q,
            "results": [{"position": it["position"], "title": it["title"], **res} for it, res in results],
            "next": "Générer le projet de PV (`ag minutes`), le relire, puis le valider (`ag validate-minutes`)."}


def build_minutes(state: StateStore, copro: dict[str, Any], cfg: dict[str, Any], a) -> str:
    voix = A.tantiemes(copro)
    att = {r["lot_id"]: r for r in state.conn.execute("SELECT * FROM attendance WHERE assembly_id=?", (a["id"],))}
    present = _present(state, a); q = A.quorum(sum(voix[l] for l in present), sum(voix.values()), cfg)
    lines = [f"# PROJET de procès-verbal de l'assemblée générale {a['kind'].lower()} du {a['held_on']}", "",
             f"Copropriété : {copro.get('nom', '')} — lieu : {a['place']}",
             f"Convocations envoyées le : {a['convoked_on']} (déclaré par {a['convoked_by']})", "",
             "> PROJET généré automatiquement à partir des présences et des votes saisis. À relire, corriger et faire signer",
             "> (président de séance, secrétaire, scrutateurs) avant toute valeur de décision.", "", "## Présences", "",
             "| Lot | Présence | Personne | Tantièmes |", "|---|---|---|---|"]
    for l in copro["lots"]:
        r = att[l["id"]]
        lines.append(f"| {l['id']} | {r['mode']} | {r['attendee'] or '-'} | {voix[l['id']]} |")
    lines += ["", f"Voix présentes ou représentées : {q['present_voix']} / {q['total_voix']}"
              f" (quorum minimum configuré : {q['required_percent']} % — atteint : {'oui' if q['reached'] else 'non'})", "", "## Résolutions"]
    for it in _items(state, a):
        res = json.loads(it["result"])
        lines += ["", f"### Résolution {it['position']} : {it['title']}", ""]
        if it["description"]:
            lines += [it["description"], ""]
        lines += [f"Règle de majorité : {res['label']}",
                  f"Pour : {res['pour_voix']} — Contre : {res['contre_voix']} — Abstentions : {res['abstention_voix']} (sur {res['total_voix']} voix au total)",
                  f"**Résultat calculé : {'ADOPTÉE' if res['adopted'] else 'REJETÉE'}**"]
    lines += ["", f"_Règles juridiques appliquées : voir CONFIG.json `assemblee` (à confirmer par l'administrateur)._", ""]
    return "\n".join(lines)


def make_minutes(state: StateStore, docs: DocumentRepository, copro: dict[str, Any], cfg: dict[str, Any], key: str,
                 now: datetime | None = None) -> dict[str, Any]:
    a = _get(state, key); _phase(a, "CLOTUREE")
    text = build_minutes(state, copro, cfg, a)
    path = f"{MINUTES_DRAFT_DIR}/PV_PROJET_AG_{a['held_on']}.md"
    docs.write_file(path, text.encode("utf-8"), {"source": "syndic", "category": "pv_projet", "definitive": False})
    state.audit("assembly.minutes_drafted", subject=key, details={"path": path}, now=now)
    return {"assembly": key, "draft_path": path, "chars": len(text), "next": "Relire le projet puis `ag validate-minutes --approved-by`."}


def validate_minutes(state: StateStore, docs: DocumentRepository, key: str, by: str, now: datetime | None = None) -> dict[str, Any]:
    _need(by, "validate-minutes")
    a = _get(state, key); _phase(a, "CLOTUREE")
    src = f"{MINUTES_DRAFT_DIR}/PV_PROJET_AG_{a['held_on']}.md"
    if not docs.exists(src):
        raise A.AssemblyError("projet de PV absent : lancer `ag minutes` d'abord")
    dest = f"{MINUTES_DIR}/{a['held_on'][:4]}/PV_AG_{a['held_on']}.md"
    if docs.exists(dest):
        raise A.AssemblyError(f"PV déjà présent, rien n'est écrasé : {dest}")
    meta = docs.copy_file(src, dest)
    state.register_document(dest, dest, meta.sha256, "pv_ag", None, now=now)
    with state.tx():
        state.conn.execute("UPDATE assemblies SET phase='PV_VALIDE', minutes_path=?, minutes_by=?, updated_at=? WHERE id=?",
                           (dest, by, _iso(now), a["id"]))
        state.audit("assembly.minutes_validated", actor=by, subject=key, details={"path": dest}, now=now)
    return {"assembly": key, "phase": "PV_VALIDE", "minutes_path": dest, "validated_by": by}


def show(state: StateStore, key: str) -> dict[str, Any]:
    a = _get(state, key)
    return {"assembly": dict(a),
            "agenda": [{**{k: i[k] for k in ("position", "title", "majority")}, "result": json.loads(i["result"]) if i["result"] else None} for i in _items(state, a)],
            "attendance": [dict(r) for r in state.conn.execute("SELECT lot_id,mode,attendee FROM attendance WHERE assembly_id=? ORDER BY lot_id", (a["id"],))]}
