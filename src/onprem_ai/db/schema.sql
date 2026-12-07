-- Skema PostgreSQL untuk onprem-ai.
-- Idempoten: aman dijalankan berulang.

CREATE TABLE IF NOT EXISTS document (
    source_file    TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    access_tier    TEXT NOT NULL CHECK (access_tier IN ('public', 'restricted')),
    owner          TEXT NOT NULL,
    classification TEXT NOT NULL,
    valid_until    DATE,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app_user (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('public', 'restricted', 'admin')),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_session (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    ip         TEXT,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_user_session_user ON user_session (user_id);
CREATE INDEX IF NOT EXISTS idx_user_session_expires ON user_session (expires_at);

CREATE TABLE IF NOT EXISTS audit_event (
    id         BIGSERIAL PRIMARY KEY,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_email TEXT,
    role       TEXT,
    question   TEXT NOT NULL,
    outcome    TEXT NOT NULL CHECK (outcome IN ('answered', 'not_found', 'blocked')),
    reason     TEXT,
    sources    TEXT[] NOT NULL DEFAULT '{}',
    top_score  REAL,
    latency_ms INTEGER,
    channel    TEXT NOT NULL DEFAULT 'api'
);

CREATE INDEX IF NOT EXISTS idx_audit_event_ts ON audit_event (ts DESC);
