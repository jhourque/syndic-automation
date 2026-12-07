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

CREATE TABLE assemblies (
    id               INTEGER PRIMARY KEY,
    key              TEXT NOT NULL UNIQUE,              -- ex. 'ag-2026-05-16'
    kind             TEXT NOT NULL DEFAULT 'ORDINAIRE' CHECK (kind IN ('ORDINAIRE','EXTRAORDINAIRE')),
    held_on          TEXT NOT NULL,                     -- date prévue de la séance (AAAA-MM-JJ)
    place            TEXT NOT NULL,
    phase            TEXT NOT NULL DEFAULT 'PREPARATION'
        CHECK (phase IN ('PREPARATION','CONVOCATIONS_PREPAREES','CONVOQUEE','SEANCE','CLOTUREE','PV_VALIDE','CANCELLED')),
    convoked_on      TEXT,                              -- date réelle d'envoi des convocations, déclarée par l'humain
    convoked_by      TEXT,
    opened_by        TEXT,
    closed_by        TEXT,
    minutes_path     TEXT,                              -- PV validé (chemin Drive)
    minutes_by       TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE agenda_items (
    id              INTEGER PRIMARY KEY,
    assembly_id     INTEGER NOT NULL REFERENCES assemblies(id),
    position        INTEGER NOT NULL CHECK (position > 0),
    title           TEXT NOT NULL,
    description     TEXT,
    majority        TEXT NOT NULL,                      -- clé de CONFIG.json assemblee.majorites (ex. 'art24')
    result          TEXT,                               -- JSON : décompte et issue calculés à la clôture
    UNIQUE (assembly_id, position)
);

CREATE TABLE attendance (
    id           INTEGER PRIMARY KEY,
    assembly_id  INTEGER NOT NULL REFERENCES assemblies(id),
    lot_id       TEXT NOT NULL,
    mode         TEXT NOT NULL CHECK (mode IN ('PRESENT','REPRESENTE','ABSENT')),
    attendee     TEXT,                                  -- personne présente ou mandataire
    recorded_by  TEXT NOT NULL CHECK (length(trim(recorded_by)) > 0),
    recorded_at  TEXT NOT NULL,
    UNIQUE (assembly_id, lot_id)
);

CREATE TABLE votes (
    id             INTEGER PRIMARY KEY,
    agenda_item_id INTEGER NOT NULL REFERENCES agenda_items(id),
    lot_id         TEXT NOT NULL,
    vote           TEXT NOT NULL CHECK (vote IN ('POUR','CONTRE','ABSTENTION')),
    recorded_by    TEXT NOT NULL CHECK (length(trim(recorded_by)) > 0),
    recorded_at    TEXT NOT NULL,
    UNIQUE (agenda_item_id, lot_id)
);
