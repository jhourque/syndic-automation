-- 0002 : assemblées générales (convocation, séance, votes, projet de PV). Dates en ISO 8601 (texte).
-- Un résultat de vote n'est jamais une décision : il est calculé par du code déterministe puis validé par un humain nommé.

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
