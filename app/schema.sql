CREATE TABLE IF NOT EXISTS categories (
    id               TEXT PRIMARY KEY,
    name             TEXT   NOT NULL,
    median_price_vnd BIGINT NOT NULL CHECK (median_price_vnd > 0)
);

CREATE TABLE IF NOT EXISTS sellers (
    id          TEXT PRIMARY KEY,
    name        TEXT    NOT NULL,
    trust_score INTEGER NOT NULL,
    verified    BOOLEAN NOT NULL,
    note        TEXT
);

CREATE TABLE IF NOT EXISTS banned_keywords (
    term TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS listings (
    id              TEXT PRIMARY KEY,
    idempotency_key TEXT        NOT NULL UNIQUE,
    request_hash    TEXT        NOT NULL,
    fingerprint     TEXT        NOT NULL,
    seller_id       TEXT        NOT NULL REFERENCES sellers(id),
    title           TEXT        NOT NULL,
    description     TEXT        NOT NULL,
    price_vnd       BIGINT      NOT NULL CHECK (price_vnd >= 0),
    category_id     TEXT        NOT NULL REFERENCES categories(id),
    status          TEXT        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','auto_approved','auto_rejected',
                          'needs_human','published','rejected','expired')),
    outcome         TEXT CHECK (outcome IN ('approved','rejected','escalated')),
    reasons         JSONB       NOT NULL DEFAULT '[]'::jsonb,
    decided_at      TIMESTAMPTZ,
    moderator_id    TEXT,
    moderator_note  TEXT,
    attempts        INTEGER     NOT NULL DEFAULT 0,
    lease_until     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Worker tìm việc đang chờ
CREATE INDEX IF NOT EXISTS listings_pending_idx
    ON listings (created_at) WHERE status = 'pending';
-- GET /v1/listings?seller_id=...  (và rule trùng lặp R3)
CREATE INDEX IF NOT EXISTS listings_seller_idx
    ON listings (seller_id, created_at DESC);
-- R3: tìm tin trùng của cùng seller
CREATE INDEX IF NOT EXISTS listings_dup_idx
    ON listings (seller_id, fingerprint);
