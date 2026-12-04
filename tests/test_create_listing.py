import uuid
from concurrent.futures import ThreadPoolExecutor

from app import db


def body(**over):
    b = {
        "seller_id": "s-1002",
        "title": "iPhone 12 64GB",
        "description": "Còn bảo hành",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    b.update(over)
    return b


def post(client, b, key=None):
    return client.post(
        "/v1/listings", json=b, headers={"Idempotency-Key": key or uuid.uuid4().hex}
    )


def test_create_returns_202_pending(client):
    r = post(client, body())
    assert r.status_code == 202
    assert r.json()["status"] == "pending"
    assert r.json()["id"]


def test_replay_same_key_same_body_returns_200_same_id(client):
    key = uuid.uuid4().hex
    first = post(client, body(), key)
    second = post(client, body(), key)
    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]


def test_same_key_different_body_returns_409(client):
    key = uuid.uuid4().hex
    post(client, body(), key)
    r = post(client, body(price_vnd=7_000_000), key)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "idempotency_key_reuse"


def test_missing_idempotency_key_returns_400(client):
    r = client.post("/v1/listings", json=body())
    assert r.status_code == 400
    assert "error" in r.json()


def test_invalid_body_returns_400(client):
    assert post(client, body(title="")).status_code == 400
    assert post(client, body(price_vnd=-1)).status_code == 400
    assert post(client, body(price_vnd="abc")).status_code == 400
    assert post(client, {"title": "x"}).status_code == 400


def test_unknown_seller_or_category_returns_422(client):
    assert post(client, body(seller_id="s-nope")).status_code == 422
    assert post(client, body(category_id="c-nope")).status_code == 422


def test_concurrent_same_key_creates_exactly_one_listing(client):
    key = uuid.uuid4().hex
    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(lambda _: post(client, body(), key), range(20)))

    codes = [r.status_code for r in results]
    assert codes.count(202) == 1
    assert codes.count(200) == 19
    assert len({r.json()["id"] for r in results}) == 1

    with db.pool.connection() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM listings WHERE idempotency_key = %s", (key,)
        ).fetchone()["n"]
    assert n == 1
