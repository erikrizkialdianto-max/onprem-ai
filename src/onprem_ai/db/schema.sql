-- Skema PostgreSQL untuk onprem-ai.
-- Idempoten: aman dijalankan berulang.

CREATE TABLE IF NOT EXISTS document (
    source_file    TEXT NOT NULL,
    title          TEXT NOT NULL,
    access_tier    TEXT NOT NULL CHECK (access_tier IN ('public', 'restricted')),
    owner          TEXT NOT NULL,
    classification TEXT NOT NULL,
    tenant_id      TEXT NOT NULL DEFAULT 'default',
    valid_until    DATE,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, source_file)
);

-- Riwayat perubahan tier dokumen. Sengaja terpisah dari audit_event karena
-- outcome audit_event dibatasi ke answered/not_found/blocked.
CREATE TABLE IF NOT EXISTS schema_migration (
    version    TEXT PRIMARY KEY,
    checksum   TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_tier_change (
    id           BIGSERIAL PRIMARY KEY,
    ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
    source_file  TEXT NOT NULL,
    tier_lama    TEXT NOT NULL CHECK (tier_lama IN ('public', 'restricted')),
    tier_baru    TEXT NOT NULL CHECK (tier_baru IN ('public', 'restricted')),
    changed_by   TEXT,
    role         TEXT,
    titik_qdrant INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_document_tier_change_ts
    ON document_tier_change (ts DESC);

CREATE TABLE IF NOT EXISTS app_user (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('public', 'restricted', 'approver', 'admin')),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    tenant_id     TEXT NOT NULL DEFAULT 'default',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_session (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    tenant_id  TEXT NOT NULL DEFAULT 'default',
    token_hash TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ,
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
    channel    TEXT NOT NULL DEFAULT 'api',
    tenant_id  TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_audit_event_ts ON audit_event (ts DESC);

-- --- Kepatuhan SOP ---------------------------------------------------------
-- Satu pemeriksaan = satu laporan yang dievaluasi terhadap aturan yang
-- disetujui manusia. Temuan disimpan terpisah supaya bisa ditindaklanjuti.

CREATE TABLE IF NOT EXISTS compliance_check (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_email     TEXT,
    role           TEXT,
    laporan        TEXT NOT NULL,
    engine         TEXT NOT NULL DEFAULT 'rule'
                   CHECK (engine IN ('rule', 'llm')),
    jumlah_temuan  INTEGER NOT NULL DEFAULT 0,
    latency_ms     INTEGER,
    channel        TEXT NOT NULL DEFAULT 'api',
    tenant_id      TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_compliance_check_ts
    ON compliance_check (ts DESC);

CREATE TABLE IF NOT EXISTS compliance_finding (
    id            BIGSERIAL PRIMARY KEY,
    check_id      BIGINT NOT NULL
                  REFERENCES compliance_check (id) ON DELETE CASCADE,
    rule_id       TEXT NOT NULL,
    status        TEXT NOT NULL
                  CHECK (status IN ('compliant', 'violation', 'unclear')),
    severity      TEXT NOT NULL
                  CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    source_file   TEXT,
    section_title TEXT,
    evidence      TEXT,
    reason        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    tenant_id     TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_compliance_finding_check
    ON compliance_finding (check_id);
CREATE INDEX IF NOT EXISTS idx_compliance_finding_status
    ON compliance_finding (status);

-- --- Deviasi & tindak lanjut ----------------------------------------------

CREATE TABLE IF NOT EXISTS deviation (
    id              BIGSERIAL PRIMARY KEY,
    finding_id      BIGINT NOT NULL UNIQUE
                    REFERENCES compliance_finding (id) ON DELETE CASCADE,
    owner_email     TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'acknowledged', 'resolved')),
    due_date        DATE,
    created_by      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    resolution_note TEXT,
    tenant_id       TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_deviation_status ON deviation (status);
CREATE INDEX IF NOT EXISTS idx_deviation_owner ON deviation (owner_email);

CREATE TABLE IF NOT EXISTS deviation_follow_up (
    id           BIGSERIAL PRIMARY KEY,
    deviation_id BIGINT NOT NULL
                 REFERENCES deviation (id) ON DELETE CASCADE,
    ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
    author_email TEXT,
    note         TEXT NOT NULL,
    status_from  TEXT,
    status_to    TEXT
);

CREATE INDEX IF NOT EXISTS idx_deviation_follow_up_deviation
    ON deviation_follow_up (deviation_id);

-- --- Aksi yang butuh persetujuan manusia -----------------------------------
-- Action request TIDAK dieksekusi saat dibuat. Status 'approved' hanya bisa
-- diberikan oleh admin yang berbeda dari pemohon. Aksi deterministik yang
-- dikenal (mis. tutup_deviasi) dieksekusi di transaksi yang sama.

CREATE TABLE IF NOT EXISTS action_request (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    requested_by   TEXT NOT NULL,
    action_type    TEXT NOT NULL,
    payload        JSONB NOT NULL DEFAULT '{}'::jsonb,
    reason         TEXT,
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'approved', 'rejected')),
    decided_by     TEXT,
    decided_at     TIMESTAMPTZ,
    decision_note  TEXT,
    executed_at    TIMESTAMPTZ,
    execution_note TEXT,
    tenant_id      TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_action_request_status
    ON action_request (status);

CREATE TABLE IF NOT EXISTS approval_event (
    id          BIGSERIAL PRIMARY KEY,
    action_id   BIGINT NOT NULL
                REFERENCES action_request (id) ON DELETE CASCADE,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_email TEXT NOT NULL,
    actor_role  TEXT NOT NULL,
    decision    TEXT NOT NULL
                CHECK (decision IN ('approved', 'rejected')),
    note        TEXT,
    tenant_id   TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_approval_event_action
    ON approval_event (action_id);

-- --- Artefak aksi outbound ---------------------------------------------------
-- Dibuat hanya setelah admin menyetujui. Satu aksi = satu artefak, sehingga
-- retry idempoten dan tidak menggandakan dokumen/jadwal.

CREATE TABLE IF NOT EXISTS quotation (
    id               BIGSERIAL PRIMARY KEY,
    action_id        BIGINT NOT NULL UNIQUE
                     REFERENCES action_request (id) ON DELETE CASCADE,
    ts               TIMESTAMPTZ NOT NULL DEFAULT now(),
    nomor            TEXT NOT NULL UNIQUE,
    pelanggan_nama   TEXT NOT NULL,
    pelanggan_kontak TEXT,
    items            JSONB NOT NULL,
    subtotal         BIGINT NOT NULL CHECK (subtotal >= 0),
    diskon           BIGINT NOT NULL DEFAULT 0 CHECK (diskon >= 0),
    total            BIGINT NOT NULL CHECK (total >= 0),
    file_path        TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    created_by       TEXT,
    tenant_id        TEXT NOT NULL DEFAULT 'default'
);

CREATE TABLE IF NOT EXISTS appointment (
    id               BIGSERIAL PRIMARY KEY,
    action_id        BIGINT NOT NULL UNIQUE
                     REFERENCES action_request (id) ON DELETE CASCADE,
    ts               TIMESTAMPTZ NOT NULL DEFAULT now(),
    pelanggan_nama   TEXT NOT NULL,
    pelanggan_kontak TEXT,
    mulai            TIMESTAMPTZ NOT NULL UNIQUE,
    selesai          TIMESTAMPTZ NOT NULL,
    lokasi           TEXT,
    catatan          TEXT,
    ics_path         TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    created_by       TEXT,
    CHECK (selesai > mulai),
    tenant_id        TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_appointment_mulai ON appointment (mulai);

CREATE TABLE IF NOT EXISTS outbound_delivery (
    id              BIGSERIAL PRIMARY KEY,
    action_id       BIGINT NOT NULL UNIQUE
                    REFERENCES action_request (id) ON DELETE CASCADE,
    ts              TIMESTAMPTZ NOT NULL DEFAULT now(),
    event           TEXT NOT NULL,
    url             TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'sent', 'failed')),
    attempts        INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    response_status INTEGER,
    response_body   TEXT,
    error           TEXT,
    signature       TEXT,
    sent_at         TIMESTAMPTZ,
    tenant_id       TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_outbound_delivery_status
    ON outbound_delivery (status);

-- --- Pembatasan percobaan login ---------------------------------------------
-- Disimpan di database, bukan di memori proses: hitungan bertahan setelah
-- restart dan berlaku lintas worker. Hanya kegagalan yang dicatat; login
-- sukses menghapus riwayat IP tersebut.

CREATE TABLE IF NOT EXISTS login_failure (
    id   BIGSERIAL PRIMARY KEY,
    ip   TEXT NOT NULL,
    ts   TIMESTAMPTZ NOT NULL DEFAULT now(),
    tenant_id TEXT NOT NULL DEFAULT 'default',
    -- SHA-256 email ternormalisasi (bukan email mentah) untuk batas per akun.
    email_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_login_failure_ip_ts
    ON login_failure (ip, ts);
-- Index email_hash dibuat setelah ALTER di bawah: pada database lama kolom
-- itu belum ada saat CREATE TABLE IF NOT EXISTS dilewati.

-- --- Token bucket lintas worker (MCP / agen) --------------------------------
-- Disimpan di PostgreSQL supaya kuota berlaku lintas proses dan bertahan
-- setelah restart. `token` adalah saldo pecahan; `diperbarui` dipakai untuk
-- mengisi ulang berdasarkan waktu. Kunci berupa hash token, bukan token asli.

CREATE TABLE IF NOT EXISTS rate_limit_bucket (
    kunci      TEXT PRIMARY KEY,
    token      DOUBLE PRECISION NOT NULL,
    diperbarui TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rate_limit_bucket_diperbarui
    ON rate_limit_bucket (diperbarui);

-- --- Migrasi kolom (idempoten) ---------------------------------------------
-- `CREATE TABLE IF NOT EXISTS` tidak menambah kolom ke database yang sudah
-- ada. Tanpa blok ini, upgrade dari skema lama membuat query yang memakai
-- tenant_id gagal (UndefinedColumn) dan ingest diam-diam jatuh ke kebijakan
-- statis. ALTER ... IF NOT EXISTS aman dijalankan berulang.

ALTER TABLE document            ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';

-- Upgrade instalasi lama yang masih memakai PRIMARY KEY (source_file).
-- Aman dijalankan berulang: tabel baru sudah memakai kunci gabungan,
-- sedangkan data lama otomatis berada pada tenant 'default'.
DO $migration$
DECLARE
    pk_name TEXT;
    pk_definition TEXT;
BEGIN
    SELECT conname, pg_get_constraintdef(oid)
      INTO pk_name, pk_definition
      FROM pg_constraint
     WHERE conrelid = 'document'::regclass
       AND contype = 'p';

    IF pk_name IS NOT NULL
       AND pk_definition <> 'PRIMARY KEY (tenant_id, source_file)' THEN
        EXECUTE format('ALTER TABLE document DROP CONSTRAINT %I', pk_name);
        pk_name := NULL;
    END IF;

    IF pk_name IS NULL THEN
        ALTER TABLE document
            ADD CONSTRAINT document_pkey PRIMARY KEY (tenant_id, source_file);
    END IF;
END $migration$;

ALTER TABLE document_tier_change ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE app_user            ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';

-- Role approver terpisah dari admin. Ganti CHECK lama secara idempoten:
-- database baru sudah memakai daftar ini dari CREATE TABLE dan dilewati.
DO $$
DECLARE
    nama_constraint TEXT;
    definisi TEXT;
BEGIN
    SELECT conname, pg_get_constraintdef(oid)
      INTO nama_constraint, definisi
      FROM pg_constraint
     WHERE conrelid = 'app_user'::regclass
       AND contype = 'c'
       AND pg_get_constraintdef(oid) LIKE '%role%public%restricted%admin%'
       AND pg_get_constraintdef(oid) NOT LIKE '%approver%';

    IF nama_constraint IS NOT NULL THEN
        EXECUTE format('ALTER TABLE app_user DROP CONSTRAINT %I', nama_constraint);
        ALTER TABLE app_user
            ADD CONSTRAINT app_user_role_check
            CHECK (role IN ('public', 'restricted', 'approver', 'admin'));
    END IF;
END $$;
ALTER TABLE user_session        ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE audit_event         ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE compliance_check    ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE compliance_finding  ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE deviation           ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE deviation_follow_up ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE action_request      ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE approval_event      ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE quotation           ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE appointment         ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE outbound_delivery   ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE login_failure       ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE login_failure       ADD COLUMN IF NOT EXISTS email_hash TEXT;
CREATE INDEX IF NOT EXISTS idx_login_failure_email_ts
    ON login_failure (email_hash, ts);

-- --- Migrasi kunci unik multi-tenant ---------------------------------------
-- Satu instance boleh melayani beberapa tenant. Nama dokumen dan nomor
-- penawaran boleh sama di tenant berbeda, jadi kuncinya harus gabungan.
-- Blok DO mengecek bentuk constraint lebih dulu supaya idempoten.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        WHERE t.relname = 'document' AND c.contype = 'p'
          AND pg_get_constraintdef(c.oid) LIKE '%tenant_id%'
    ) THEN
        ALTER TABLE document DROP CONSTRAINT IF EXISTS document_pkey;
        ALTER TABLE document ADD CONSTRAINT document_pkey
            PRIMARY KEY (tenant_id, source_file);
    END IF;
END $$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        WHERE t.relname = 'quotation' AND c.contype = 'u'
          AND pg_get_constraintdef(c.oid) = 'UNIQUE (nomor)'
    ) THEN
        ALTER TABLE quotation DROP CONSTRAINT quotation_nomor_key;
        ALTER TABLE quotation ADD CONSTRAINT quotation_tenant_nomor_key
            UNIQUE (tenant_id, nomor);
    END IF;
END $$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        WHERE t.relname = 'appointment' AND c.contype = 'u'
          AND pg_get_constraintdef(c.oid) = 'UNIQUE (mulai)'
    ) THEN
        ALTER TABLE appointment DROP CONSTRAINT appointment_mulai_key;
        ALTER TABLE appointment ADD CONSTRAINT appointment_tenant_mulai_key
            UNIQUE (tenant_id, mulai);
    END IF;
END $$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        WHERE t.relname = 'outbound_delivery' AND c.contype = 'u'
          AND pg_get_constraintdef(c.oid) = 'UNIQUE (idempotency_key)'
    ) THEN
        ALTER TABLE outbound_delivery
            DROP CONSTRAINT outbound_delivery_idempotency_key_key;
        ALTER TABLE outbound_delivery
            ADD CONSTRAINT outbound_delivery_tenant_key_key
            UNIQUE (tenant_id, idempotency_key);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_document_tenant_tier
    ON document (tenant_id, access_tier);
CREATE INDEX IF NOT EXISTS idx_app_user_tenant
    ON app_user (tenant_id);
CREATE INDEX IF NOT EXISTS idx_audit_event_tenant_ts
    ON audit_event (tenant_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_compliance_check_tenant_ts
    ON compliance_check (tenant_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_action_request_tenant_status
    ON action_request (tenant_id, status);
