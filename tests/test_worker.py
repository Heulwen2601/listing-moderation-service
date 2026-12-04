import time
import uuid

from app import db, rules, worker


def post(client, seller="s-1002", **over):
    b = {
        "seller_id": seller,
        "title": f"Item {uuid.uuid4().hex[:8]}",
        "description": "Good condition",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    b.update(over)
    r = client.post("/v1/listings", json=b, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 202, r.text
    return r.json()["id"], b


def get_row(listing_id):
    with db.pool.connection() as conn:
        return conn.execute("SELECT * FROM listings WHERE id = %s", (listing_id,)).fetchone()


def wait_for(listing_id, statuses, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        row = get_row(listing_id)
        if row["status"] in statuses:
            return row
        time.sleep(0.1)
    raise AssertionError(f"timeout: status={get_row(listing_id)['status']}")


def rule_ids(row):
    return [r["rule_id"] for r in row["reasons"]]


def insert_pending(*, lease="now() + interval '1 hour'", attempts=0, **over):
    """Chèn thẳng một tin pending. Mặc định lease còn hạn nên worker sẽ bỏ qua."""
    b = {
        "seller_id": "s-1002",
        "title": f"Direct {uuid.uuid4().hex[:8]}",
        "description": "d",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    b.update(over)
    lid = str(uuid.uuid4())
    with db.pool.connection() as conn:
        conn.execute(
            f"""INSERT INTO listings (id, idempotency_key, request_hash, fingerprint,
                   seller_id, title, description, price_vnd, category_id,
                   attempts, lease_until)
                VALUES (%s, %s, 'h', %s, %s, %s, %s, %s, %s, %s, {lease})""",
            (lid, uuid.uuid4().hex, rules.fingerprint(b), b["seller_id"], b["title"],
             b["description"], b["price_vnd"], b["category_id"], attempts),
        )
    return lid


# --- end-to-end qua worker đang chạy ----------------------------------------

def test_ordinary_listing_is_approved_and_published(client):
    lid, _ = post(client)
    row = wait_for(lid, {"published"})
    assert row["outcome"] == "approved"
    assert rule_ids(row) == ["DEFAULT"]
    assert row["decided_at"] is not None


def test_banned_keyword_is_auto_rejected(client):
    lid, _ = post(client, title="Cheap replica watch")
    row = wait_for(lid, {"auto_rejected"})
    assert rule_ids(row) == ["R1"]
    assert "replica" in row["reasons"][0]["message"]


def test_trusted_seller_is_published(client):
    lid, _ = post(client, seller="s-1001")
    row = wait_for(lid, {"published"})
    assert rule_ids(row) == ["R4"]


def test_unverified_seller_needs_human(client):
    lid, _ = post(client, seller="s-1004")
    row = wait_for(lid, {"needs_human"})
    assert row["outcome"] == "escalated"
    assert rule_ids(row) == ["R5"]


def test_price_anomaly_needs_human(client):
    lid, _ = post(client, price_vnd=100_000_000)
    assert rule_ids(wait_for(lid, {"needs_human"})) == ["R2"]


def test_duplicate_from_same_seller_is_rejected(client):
    first, b = post(client)
    wait_for(first, {"published"})
    second, _ = post(client, **{k: b[k] for k in ("title", "description", "price_vnd")})
    row = wait_for(second, {"auto_rejected"})
    assert rule_ids(row) == ["R3"]
    assert row["reasons"][0]["detail"]["duplicate_of"] == first


# --- một kết quả duy nhất cho mỗi pha ---------------------------------------

def test_only_first_commit_wins(client):
    lid = insert_pending()
    won = worker.commit_decision(lid, rules.Decision("rejected", [{"rule_id": "R1", "message": "m"}]))
    lost = worker.commit_decision(lid, rules.Decision("approved", [{"rule_id": "R4", "message": "m"}]))
    assert won is True and lost is False
    row = get_row(lid)
    assert row["status"] == "auto_rejected"
    assert rule_ids(row) == ["R1"]


def test_stale_commit_cannot_overwrite_human_phase(client):
    lid = insert_pending()
    worker.commit_decision(lid, rules.Decision("escalated", [{"rule_id": "R5", "message": "m"}]))
    with db.pool.connection() as conn:  # mô phỏng moderator đã duyệt
        conn.execute("UPDATE listings SET status='published', outcome='approved' WHERE id=%s", (lid,))
    assert worker.commit_decision(lid, rules.Decision("rejected", [{"rule_id": "R1", "message": "m"}])) is False
    assert get_row(lid)["status"] == "published"


# --- retry và việc dang dở ---------------------------------------------------

def test_expired_lease_is_retried(client):
    lid = insert_pending(lease="now() - interval '1 minute'", attempts=1)
    row = wait_for(lid, {"published"})
    assert row["attempts"] == 2


def test_live_lease_is_not_taken(client):
    lid = insert_pending()  # lease còn 1 giờ
    time.sleep(1.5)
    assert get_row(lid)["status"] == "pending"


def test_exhausted_attempts_escalate_to_human(client):
    lid = insert_pending(lease="now() - interval '1 minute'", attempts=worker.MAX_ATTEMPTS)
    row = wait_for(lid, {"needs_human"})
    assert rule_ids(row) == ["SYSTEM"]
