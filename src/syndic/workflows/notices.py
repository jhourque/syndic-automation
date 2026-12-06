"""Préparation des avis d'appel de fonds : un brouillon par lot, jamais envoyé automatiquement."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from syndic.adapters.base import MailRepository
from syndic.services.accounting import fmt
from syndic.services.state import StateStore
from syndic.workflows.outbound import create_draft_tracked


def prepare_notices(state: StateStore, mail: MailRepository, operation_key: str, copro: dict[str, Any],
                    label: str, due_date: str, now: datetime | None = None) -> dict[str, Any]:
    op = state.get_operation(operation_key)
    if op is None:
        raise KeyError(f"opération introuvable : {operation_key}")
    shares = json.loads(op["payload"])["shares_cents"]
    drafts, skipped = [], []
    for lot in copro["lots"]:
        email = lot.get("email")
        if not email or email == "A_RENSEIGNER":
            skipped.append({"lot": lot["id"], "reason": "adresse email non renseignée"})
            continue
        body = (f"Bonjour,\n\nAppel de fonds « {label} » pour le lot {lot['id']}.\n"
                f"Montant à régler : {fmt(shares[lot['id']])} €\nDate limite : {due_date}\n\n"
                "Ce message est un brouillon préparé pour validation par le syndic.\n")
        d = create_draft_tracked(state, mail, f"notice-{operation_key}-{lot['id']}", [email],
                                 f"Appel de fonds - {label}", body, now=now)
        drafts.append({"lot": lot["id"], "draft_id": d.draft_id, "amount": fmt(shares[lot["id"]])})
    state.audit("notices.prepared", subject=operation_key, details={"drafts": len(drafts), "skipped": len(skipped)}, now=now)
    return {"operation": operation_key, "drafts": drafts, "skipped": skipped, "sent": 0}
