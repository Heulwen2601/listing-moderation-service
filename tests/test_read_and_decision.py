import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from app import db, rules


def post(client, seller="s-1004", **over):
    b = {
        "seller_id": seller,
        "title": f"Item {uuid.uuid4().hex[:8]}",
        "description": "d",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    b.update(over)
    r = client.post("/v1/listings", json=b, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 202
    return r.json()["id"]


def wait_status(client, lid, status, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/v1/listings/{lid}")
        if r.json()["status"] == status:
            return r.json()
        time.sleep(0.1)
    raise AssertionError(f"timeout, last={r.json()['status']}")


def needs_human(client):
    lid = post(client)  # s-1004 chưa verified -> R5
    wait_status(client, lid, "needs_human")
    return lid


def decide(client, lid, decision="approve", mod="m-1"):
    return client.post(
        f"/v1/listings/{lid}/decision", json={"decision": decision, "moderator_id": mod}
    )


def test_get_unknown_is_404(client):
    assert client.get("/v1/listings/nope").status_code == 404


def test_get_pending_has_no_decision(client):
    listing = {
        "seller_id": "s-1002",
        "title": f"Pending {uuid.uuid4().hex[:8]}",
        "description": "d",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    listing_id = str(uuid.uuid4())
    with db.pool.connection() as conn:
        conn.execute(
            """INSERT INTO listings (id, idempotency_key, request_hash, fingerprint,
                   seller_id, title, description, price_vnd, category_id, lease_until)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                       now() + interval '1 hour')""",
            (
                listing_id,
                uuid.uuid4().hex,
                "test-request-hash",
                rules.fingerprint(listing),
                listing["seller_id"],
                listing["title"],
                listing["description"],
                listing["price_vnd"],
                listing["category_id"],
            ),
        )

    response = client.get(f"/v1/listings/{listing_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == listing_id
    assert body["status"] == "pending"
    assert body["decision"] is None
    assert body["decided_at"] is None
    assert body["created_at"]


def test_get_explains_decision(client):
    lid = needs_human(client)
    body = client.get(f"/v1/listings/{lid}").json()
    assert body["decision"]["outcome"] == "escalated"
    assert body["decision"]["reasons"][0]["rule_id"] == "R5"
    assert body["decision"]["reasons"][0]["message"]
    assert body["decided_at"]


def test_human_approve_publishes(client):
    lid = needs_human(client)
    r = decide(client, lid, "approve")
    assert r.status_code == 200
    assert r.json()["status"] == "published"
    assert r.json()["decision"]["outcome"] == "approved"
    assert r.json()["decision"]["reasons"][0]["rule_id"] == "HUMAN"


def test_human_reject(client):
    lid = needs_human(client)
    r = decide(client, lid, "reject")
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"


def test_second_decision_is_409(client):
    lid = needs_human(client)
    assert decide(client, lid).status_code == 200
    assert decide(client, lid, "reject").status_code == 409


def test_decision_on_wrong_status_is_409(client):
    lid = post(client, seller="s-1001")  # trusted -> published
    wait_status(client, lid, "published")
    assert decide(client, lid).status_code == 409


def test_decision_unknown_listing_is_404(client):
    assert decide(client, "nope").status_code == 404


def test_decision_invalid_body_is_400(client):
    lid = needs_human(client)
    r = client.post(f"/v1/listings/{lid}/decision", json={"decision": "maybe", "moderator_id": "m"})
    assert r.status_code == 400


def test_concurrent_decisions_have_one_winner(client):
    lid = needs_human(client)
    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(
            ex.map(
                lambda i: decide(client, lid, "approve" if i % 2 else "reject", f"m-{i}"),
                range(20),
            )
        )
    codes = [r.status_code for r in results]
    assert codes.count(200) == 1
    assert codes.count(409) == 19
    winner = next(r for r in results if r.status_code == 200).json()
    final = client.get(f"/v1/listings/{lid}").json()
    assert final["status"] == winner["status"]


def test_list_filters_and_limit(client):
    lid = needs_human(client)
    r = client.get("/v1/listings", params={"seller_id": "s-1004", "status": "needs_human", "limit": 100})
    assert r.status_code == 200
    items = r.json()["items"]
    assert lid in [i["id"] for i in items]
    assert all(i["seller_id"] == "s-1004" and i["status"] == "needs_human" for i in items)
    assert len(client.get("/v1/listings", params={"limit": 2}).json()["items"]) <= 2


def test_list_is_newest_first(client):
    items = client.get("/v1/listings", params={"limit": 100}).json()["items"]
    times = [i["created_at"] for i in items]
    assert times == sorted(times, reverse=True)


def test_list_bad_params_are_400(client):
    assert client.get("/v1/listings", params={"status": "bogus"}).status_code == 400
    assert client.get("/v1/listings", params={"limit": 0}).status_code == 400
    assert client.get("/v1/listings", params={"limit": 101}).status_code == 400
