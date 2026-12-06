# État SQLite et reprise (phase 3)

Schéma : `database/migrations/0001_initial.sql` (9 tables du §8.2), instantané dans `database/schema.sql`
(un test vérifie l'équivalence). Migrations : `NNNN_nom.sql`, contiguës, chacune dans sa transaction ;
une base plus récente que le code est refusée. WAL, clés étrangères, `synchronous=FULL`.

## Tables
| Table | Rôle | Contraintes clés |
|---|---|---|
| `email_events` | message Gmail découvert + état (pas le contenu) | `gmail_message_id` UNIQUE |
| `tasks` | `PROCESSING` (automatique), `FOLLOWUP` (humain), `ANOMALY` | `idempotency_key` UNIQUE, bail (`lease_*`) |
| `operations` | opérations métier (appels de fonds…) — non encore utilisée | `idempotency_key` UNIQUE |
| `documents` | référence Drive, hash, type, message source | `sha256` UNIQUE |
| `checkpoints` | progression des workflows | PK (workflow, key) |
| `audit_log` | journal append-only | triggers refusant UPDATE/DELETE |
| `outbox` | intention d'action externe avant l'appel | `idempotency_key` et `correlation_id` UNIQUE |
| `approvals` | validation humaine nominative et horodatée | `approved_by` non vide |

Statuts : uniquement le vocabulaire de `models/status.py` (contrainte CHECK en base).

## Actions externes (outbox)
1. `outbox_enqueue` (intention) → 2. `outbox_begin` (`IN_PROGRESS`, refusé si approbation requise et absente)
→ 3. appel externe → 4. `outbox_confirm` (identifiant externe). Brouillon : `workflows/outbound.create_reply_draft`.
Envoi : `send_draft` exige une approbation nominative ; l'adaptateur la revérifie.

## Reprise (`services/recovery.recover`, sous `InstanceLock`)
Intégrité → migrations → tâches `IN_PROGRESS` remises en file (ou `FAILED` au-delà de `max_attempts`) →
outbox `IN_PROGRESS` réconciliées auprès du service (`find_draft`, `find_sent`, existence Drive) →
événements email interrompus relancés, nouveaux messages découverts.
- Action retrouvée côté distant : marquée `COMPLETED`, jamais refaite.
- Action prouvée non exécutée (`sent_lookup_is_authoritative`, vrai seulement pour le mock) : remise en file ;
  si elle est engageante → `WAITING_APPROVAL` : **une nouvelle validation humaine est exigée**.
- Résultat non établissable (Gmail réel) : `WAITING_EXTERNAL` + tâche `ANOMALY` ; **jamais de renvoi automatique**.

## Limites connues
- `operations` n'est pas encore alimentée (calculs financiers : phases 4/accounting).
- L'idempotence Gmail réel repose sur un en-tête de corrélation à poser et à rechercher : à concevoir en phase 6.
- Pas de cron/boucle de polling : le déclenchement périodique reste à décider (D1).
- Tests de reprise exécutés sur la machine de développement avec adaptateurs mock ; « suppression/recréation du conteneur » et
  « reconstruction sur une autre machine » restent à démontrer en phases 5 et 7 (ici : seule la persistance du fichier SQLite est testée).
