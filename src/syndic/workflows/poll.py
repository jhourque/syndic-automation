"""Cycle périodique déterministe (déclenché par le cron de Hermes, sans LLM).

Étapes indépendantes : reprise, relève/ingestion des emails, suivi. Rien d'engageant : aucun envoi, aucune validation.
Une étape en échec n'empêche pas les suivantes ; l'échec d'un message devient une tâche ANOMALY (clé stable : pas de doublon).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from syndic.models import status as S
from syndic.services.recovery import recover
from syndic.workflows.ingest_email import ingest_message_tracked


def run_poll(state, mail, docs, query: str | None = None, max_messages: int = 50,
             today: date | None = None, now: datetime | None = None, adapters_error: str | None = None) -> dict[str, Any]:
    today = today or date.today()
    report: dict[str, Any] = {"errors": [], "ingested": [], "recovered": None}
    if adapters_error:
        report["errors"].append(f"adapters indisponibles : {adapters_error}")
    else:
        try:
            report["recovered"] = recover(state, mail, docs).__dict__
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"reprise : {type(e).__name__}: {str(e)[:200]}")
        try:
            messages = mail.list_messages(query, None)[:max_messages]
        except Exception as e:  # noqa: BLE001
            messages = []
            report["errors"].append(f"relève : {type(e).__name__}: {str(e)[:200]}")
        for m in messages:
            ev = state.get_email_event(m.message_id)
            if ev is not None and ev["status"] == S.COMPLETED:
                continue
            try:
                res = ingest_message_tracked(state, mail, docs, m.message_id, now=now)
                report["ingested"].append({"message": m.message_id, "subject": m.subject, "attachments": len(res)})
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {str(e)[:200]}"
                report["errors"].append(f"{m.message_id} : {err}")
                state.create_task(f"poll-error:{m.message_id}", f"Échec d'ingestion du message {m.message_id}", kind="ANOMALY",
                                  detail=err, priority=2, source_type="email_event", source_ref=m.message_id, now=now)
    overdue = state.list_tasks(overdue_before=today.isoformat())
    anomalies = state.list_tasks(kinds=("ANOMALY",))
    report["overdue"] = [{"key": t["idempotency_key"], "title": t["title"], "due": t["due_date"]} for t in overdue]
    report["anomalies"] = [{"key": t["idempotency_key"], "title": t["title"]} for t in anomalies]
    report["attention"] = bool(report["errors"] or report["ingested"] or overdue or anomalies)
    state.set_checkpoint("poll", "last", {"date": today.isoformat(), "ingested": len(report["ingested"]),
                                          "errors": len(report["errors"])}, now=now)
    return report
