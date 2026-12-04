"""Worker kiểm duyệt tự động.

- Lấy việc bằng FOR UPDATE SKIP LOCKED + lease (an toàn với nhiều worker/process).
- Commit kết quả bằng UPDATE có điều kiện status='pending': chỉ một kết quả thắng.
- Việc dang dở được lấy lại khi lease hết hạn; quá MAX_ATTEMPTS thì chuyển cho người duyệt.
- Ngoài DB không có tác động nào khác, nên retry luôn an toàn.
"""
import logging
import os
import threading

from psycopg.types.json import Jsonb

from app import db, rules

log = logging.getLogger("worker")

LEASE_SECONDS = int(os.environ.get("WORKER_LEASE_SECONDS", "60"))
MAX_ATTEMPTS = int(os.environ.get("WORKER_MAX_ATTEMPTS", "5"))
POLL_SECONDS = float(os.environ.get("WORKER_POLL_SECONDS", "0.3"))
WORKER_COUNT = int(os.environ.get("WORKER_COUNT", "2"))

ACTIVE_STATUSES = ["pending", "auto_approved", "needs_human", "published"]
STATUS_FOR = {
    "approved": "auto_approved",
    "rejected": "auto_rejected",
    "escalated": "needs_human",
}

CLAIM_SQL = """
UPDATE listings
   SET attempts = attempts + 1,
       lease_until = now() + %s::float8 * interval '1 second'
 WHERE id = (
        SELECT id FROM listings
         WHERE status = 'pending'
           AND attempts < %s
           AND (lease_until IS NULL OR lease_until < now())
         ORDER BY created_at
         FOR UPDATE SKIP LOCKED
         LIMIT 1)
RETURNING *
"""

COMMIT_SQL = """
UPDATE listings
   SET status = %s, outcome = %s, reasons = %s, decided_at = now()
 WHERE id = %s AND status = 'pending'
RETURNING id
"""

DUP_SQL = """
SELECT id FROM listings
 WHERE seller_id = %s AND fingerprint = %s AND id <> %s
   AND status = ANY(%s)
   AND (created_at, id) < (%s, %s)
 ORDER BY created_at, id
 LIMIT 1
"""

EXHAUST_SQL = """
UPDATE listings
   SET status = 'needs_human', outcome = 'escalated', reasons = %s, decided_at = now()
 WHERE status = 'pending' AND attempts >= %s
   AND (lease_until IS NULL OR lease_until < now())
"""


def decide(row: dict) -> rules.Decision:
    """Tra dữ liệu tham chiếu rồi gọi rule engine. Chỉ đọc, không ghi."""
    with db.pool.connection() as conn:
        seller = conn.execute(
            "SELECT trust_score, verified FROM sellers WHERE id = %s", (row["seller_id"],)
        ).fetchone()
        median = conn.execute(
            "SELECT median_price_vnd FROM categories WHERE id = %s", (row["category_id"],)
        ).fetchone()["median_price_vnd"]
        terms = [r["term"] for r in conn.execute("SELECT term FROM banned_keywords")]
        dup = conn.execute(
            DUP_SQL,
            (
                row["seller_id"],
                row["fingerprint"],
                row["id"],
                ACTIVE_STATUSES,
                row["created_at"],
                row["id"],
            ),
        ).fetchone()
    return rules.evaluate(row, seller, median, terms, dup["id"] if dup else None)


def commit_decision(listing_id: str, decision: rules.Decision) -> bool:
    """Ghi kết quả tự động. True nếu thắng, False nếu đã có kết quả trước đó."""
    with db.pool.connection() as conn:
        row = conn.execute(
            COMMIT_SQL,
            (
                STATUS_FOR[decision.outcome],
                decision.outcome,
                Jsonb(decision.reasons),
                listing_id,
            ),
        ).fetchone()
    return row is not None


def escalate_exhausted() -> None:
    reasons = [
        {
            "rule_id": "SYSTEM",
            "message": (
                f"automated moderation failed {MAX_ATTEMPTS} times; "
                "escalated for manual review"
            ),
            "detail": {"max_attempts": MAX_ATTEMPTS},
        }
    ]
    with db.pool.connection() as conn:
        n = conn.execute(EXHAUST_SQL, (Jsonb(reasons), MAX_ATTEMPTS)).rowcount
    if n:
        log.warning("escalated %d listing(s) after %d failed attempts", n, MAX_ATTEMPTS)


def publish_approved() -> None:
    """auto_approved -> published. Là thay đổi vòng đời, không phải pha kiểm duyệt."""
    with db.pool.connection() as conn:
        conn.execute("UPDATE listings SET status = 'published' WHERE status = 'auto_approved'")


def process_one() -> bool:
    """Lấy và xử lý một tin. Trả False nếu không có việc."""
    with db.pool.connection() as conn:
        row = conn.execute(CLAIM_SQL, (LEASE_SECONDS, MAX_ATTEMPTS)).fetchone()
    if row is None:
        return False
    try:
        decision = decide(row)
        if not commit_decision(row["id"], decision):
            log.info("listing %s already decided; discarding stale result", row["id"])
    except Exception:
        # Không giải phóng lease: tin sẽ được thử lại sau khi lease hết hạn.
        log.exception("attempt %s failed for listing %s", row["attempts"], row["id"])
    return True


def tick() -> bool:
    escalate_exhausted()
    busy = process_one()
    publish_approved()
    return busy


def run_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            busy = tick()
        except Exception:
            log.exception("worker tick failed")
            busy = False
        if not busy:
            stop.wait(POLL_SECONDS)


_stop = threading.Event()
_threads: list[threading.Thread] = []


def start() -> None:
    _stop.clear()
    for i in range(WORKER_COUNT):
        t = threading.Thread(target=run_loop, args=(_stop,), name=f"worker-{i}", daemon=True)
        t.start()
        _threads.append(t)


def stop() -> None:
    _stop.set()
    for t in _threads:
        t.join(timeout=5)
    _threads.clear()
