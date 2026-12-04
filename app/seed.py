import json
import os
from pathlib import Path

from app import db

SEED_DIR = Path(
    os.environ.get("SEED_DIR", Path(__file__).resolve().parent.parent / "seed")
)
SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"

# Khóa advisory: nếu nhiều process cùng khởi động, chỉ một process chạy schema/seed mỗi lúc.
_LOCK_KEY = 726001


def _read(name: str):
    with open(SEED_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def load_seed_files() -> dict:
    """Đọc và kiểm tra cơ bản các file seed. Không cần DB nên dễ test."""
    categories = _read("categories.json")
    sellers = _read("sellers.json")
    keywords = _read("banned_keywords.json")

    for c in categories:
        if c["median_price_vnd"] <= 0:
            raise ValueError(f"median_price_vnd phải > 0: {c['id']}")
    return {"categories": categories, "sellers": sellers, "keywords": keywords}


def apply_schema_and_seed() -> None:
    data = load_seed_files()
    with db.pool.connection() as conn:  # một transaction duy nhất
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

        for c in data["categories"]:
            conn.execute(
                """INSERT INTO categories (id, name, median_price_vnd)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (id) DO UPDATE
                   SET name = EXCLUDED.name,
                       median_price_vnd = EXCLUDED.median_price_vnd""",
                (c["id"], c["name"], c["median_price_vnd"]),
            )
        for s in data["sellers"]:
            conn.execute(
                """INSERT INTO sellers (id, name, trust_score, verified, note)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE
                   SET name = EXCLUDED.name,
                       trust_score = EXCLUDED.trust_score,
                       verified = EXCLUDED.verified,
                       note = EXCLUDED.note""",
                (s["id"], s["name"], s["trust_score"], s["verified"], s.get("note")),
            )
        for term in data["keywords"]:
            conn.execute(
                "INSERT INTO banned_keywords (term) VALUES (%s) ON CONFLICT DO NOTHING",
                (term,),
            )
