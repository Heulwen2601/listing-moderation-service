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
