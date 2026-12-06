-- schema.sql : instantané du schéma après toutes les migrations (généré à la main ; un test vérifie l'équivalence).
-- 0001 : schéma initial de l'état opérationnel (CLAUDE.md §8). Dates en ISO 8601 UTC (texte).
-- Statuts normalisés : NEW, IN_PROGRESS, WAITING_APPROVAL, WAITING_EXTERNAL, RETRYABLE_ERROR, FAILED, COMPLETED, CANCELLED.

CREATE TABLE schema_migrations (
    version    INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE email_events (            -- messages Gmail découverts ; Gmail reste la source de vérité du contenu
    id               INTEGER PRIMARY KEY,
    gmail_message_id TEXT NOT NULL UNIQUE,   -- clé d'idempotence : un message = un seul événement
    gmail_thread_id  TEXT NOT NULL,
    received_at      TEXT,
    status           TEXT NOT NULL DEFAULT 'NEW'
        CHECK (status IN ('NEW','IN_PROGRESS','WAITING_APPROVAL','WAITING_EXTERNAL','RETRYABLE_ERROR','FAILED','COMPLETED','CANCELLED')),
    category         TEXT,
    summary          TEXT,                    -- résumé utile, jamais le contenu intégral
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_error       TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE tasks (
    id               INTEGER PRIMARY KEY,
    idempotency_key  TEXT NOT NULL UNIQUE,
    kind             TEXT NOT NULL DEFAULT 'FOLLOWUP' CHECK (kind IN ('PROCESSING','FOLLOWUP','ANOMALY')),
    title            TEXT NOT NULL,
    detail           TEXT,
    status           TEXT NOT NULL DEFAULT 'NEW'
        CHECK (status IN ('NEW','IN_PROGRESS','WAITING_APPROVAL','WAITING_EXTERNAL','RETRYABLE_ERROR','FAILED','COMPLETED','CANCELLED')),
    priority         INTEGER NOT NULL DEFAULT 0,       -- plus grand = plus urgent
    due_date         TEXT,
    source_type      TEXT,                              -- ex. 'email_event', 'document', 'outbox'
    source_ref       TEXT,
    lease_owner      TEXT,
    lease_expires_at TEXT,
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_error       TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_tasks_status ON tasks(status, kind, priority);

CREATE TABLE operations (              -- opérations métier (appel de fonds, rapprochement...)
    id              INTEGER PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    kind            TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'NEW'
        CHECK (status IN ('NEW','IN_PROGRESS','WAITING_APPROVAL','WAITING_EXTERNAL','RETRYABLE_ERROR','FAILED','COMPLETED','CANCELLED')),
    payload         TEXT NOT NULL DEFAULT '{}',        -- JSON
    result          TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE documents (               -- références Drive ; les originaux restent dans Drive
    id               INTEGER PRIMARY KEY,
    drive_file_id    TEXT NOT NULL,
    path             TEXT NOT NULL,
    sha256           TEXT NOT NULL UNIQUE,              -- détection de doublon
    doc_type         TEXT,
    source_message_id TEXT,                             -- id Gmail d'origine
    email_event_id   INTEGER REFERENCES email_events(id),
    status           TEXT NOT NULL DEFAULT 'COMPLETED'
        CHECK (status IN ('NEW','IN_PROGRESS','WAITING_APPROVAL','WAITING_EXTERNAL','RETRYABLE_ERROR','FAILED','COMPLETED','CANCELLED')),
    created_at       TEXT NOT NULL
);

CREATE TABLE checkpoints (             -- progression des workflows, en petites étapes persistées
    workflow   TEXT NOT NULL,
    key        TEXT NOT NULL,
    state      TEXT NOT NULL,                           -- JSON
    updated_at TEXT NOT NULL,
    PRIMARY KEY (workflow, key)
);

CREATE TABLE audit_log (               -- append-only (voir triggers)
    id         INTEGER PRIMARY KEY,
    at         TEXT NOT NULL,
    actor      TEXT NOT NULL,
    event      TEXT NOT NULL,
    subject    TEXT,
    details    TEXT                                      -- JSON, sans donnée sensible
);
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log est append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log est append-only'); END;

CREATE TABLE outbox (                  -- actions externes : intention enregistrée AVANT l'appel (§8.4)
    id              INTEGER PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    correlation_id  TEXT NOT NULL UNIQUE,               -- retrouvable côté service distant
    kind            TEXT NOT NULL CHECK (kind IN ('gmail_draft','gmail_send','gmail_label','drive_write')),
    payload         TEXT NOT NULL DEFAULT '{}',         -- JSON
    requires_approval INTEGER NOT NULL DEFAULT 0 CHECK (requires_approval IN (0,1)),
    status          TEXT NOT NULL DEFAULT 'NEW'
        CHECK (status IN ('NEW','IN_PROGRESS','WAITING_APPROVAL','WAITING_EXTERNAL','RETRYABLE_ERROR','FAILED','COMPLETED','CANCELLED')),
    external_id     TEXT,
    last_error      TEXT,
    started_at      TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE approvals (               -- validations humaines horodatées
    id          INTEGER PRIMARY KEY,
    outbox_id   INTEGER REFERENCES outbox(id),
    scope       TEXT NOT NULL,                          -- ex. 'send:<draft_id>'
    decision    TEXT NOT NULL CHECK (decision IN ('APPROVED','REJECTED')),
    approved_by TEXT NOT NULL CHECK (length(trim(approved_by)) > 0),
    approved_at TEXT NOT NULL
);
