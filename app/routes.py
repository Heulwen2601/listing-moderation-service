import hashlib
import json
import uuid
from typing import Literal

from fastapi import APIRouter, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt, StrictStr
from psycopg.types.json import Jsonb

from app import db, rules

router = APIRouter()


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


class ListingRequest(BaseModel):
    seller_id: StrictStr = Field(min_length=1)
    title: StrictStr = Field(min_length=1, max_length=200)
    description: StrictStr = Field(max_length=5000)
    price_vnd: StrictInt = Field(ge=0)
    category_id: StrictStr = Field(min_length=1)


def _request_hash(body: ListingRequest) -> str:
    # JSON chuẩn hóa (khóa sắp xếp, không khoảng trắng) để thứ tự khóa không ảnh hưởng.
    canonical = json.dumps(
        body.model_dump(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _replay(row: dict, request_hash: str) -> JSONResponse:
    if row["request_hash"] != request_hash:
        return error(
            409,
            "idempotency_key_reuse",
            "Idempotency-Key was already used with a different request body",
        )
    # Trả status HIỆN TẠI của listing, không phải 'pending' ban đầu.
    return JSONResponse({"id": row["id"], "status": row["status"]}, status_code=200)


@router.post("/v1/listings")
def create_listing(
    body: ListingRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = (idempotency_key or "").strip()
    if not key or len(key) > 255:
        return error(
            400, "invalid_request", "Idempotency-Key header is required (1-255 chars)"
        )

    request_hash = _request_hash(body)

    with db.pool.connection() as conn:
        # 1. Key đã dùng? -> replay (200) hoặc xung đột (409).
        row = conn.execute(
            "SELECT id, status, request_hash FROM listings WHERE idempotency_key = %s",
            (key,),
        ).fetchone()
        if row:
            return _replay(row, request_hash)

        # 2. Seller / category phải tồn tại.
        if not conn.execute(
            "SELECT 1 FROM sellers WHERE id = %s", (body.seller_id,)
        ).fetchone():
            return error(422, "unknown_seller", f"seller {body.seller_id!r} does not exist")
        if not conn.execute(
            "SELECT 1 FROM categories WHERE id = %s", (body.category_id,)
        ).fetchone():
            return error(
                422, "unknown_category", f"category {body.category_id!r} does not exist"
            )

        # 3. Chèn. UNIQUE(idempotency_key) là chốt chặn cuối cùng khi có request song song.
        new_id = str(uuid.uuid4())
        row = conn.execute(
            """INSERT INTO listings
                   (id, idempotency_key, request_hash, fingerprint, seller_id, title,
                    description, price_vnd, category_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (idempotency_key) DO NOTHING
               RETURNING id, status""",
            (
                new_id,
                key,
                request_hash,
                rules.fingerprint(body.model_dump()),
                body.seller_id,
                body.title,
                body.description,
                body.price_vnd,
                body.category_id,
            ),
        ).fetchone()
        if row:
            return JSONResponse({"id": row["id"], "status": row["status"]}, status_code=202)

        # 4. Thua cuộc đua: request khác vừa chèn cùng key -> coi như replay.
        row = conn.execute(
            "SELECT id, status, request_hash FROM listings WHERE idempotency_key = %s",
            (key,),
        ).fetchone()
        return _replay(row, request_hash)
    
# ---------------------------------------------------------------------------
# Đọc và quyết định của người duyệt
# ---------------------------------------------------------------------------

STATUSES = {
    "pending", "auto_approved", "auto_rejected",
    "needs_human", "published", "rejected", "expired",
}


def _iso(dt):
    return dt.isoformat() if dt else None


def serialize(row: dict) -> dict:
    out = {
        "id": row["id"],
        "seller_id": row["seller_id"],
        "title": row["title"],
        "description": row["description"],
        "price_vnd": row["price_vnd"],
        "category_id": row["category_id"],
        "status": row["status"],
        "created_at": _iso(row["created_at"]),
        "decided_at": _iso(row["decided_at"]),
        "decision": None,
    }
    if row["outcome"]:
        out["decision"] = {"outcome": row["outcome"], "reasons": row["reasons"]}
    return out


@router.get("/v1/listings/{listing_id}")
def get_listing(listing_id: str):
    with db.pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM listings WHERE id = %s", (listing_id,)
        ).fetchone()
    if not row:
        return error(404, "not_found", f"listing {listing_id!r} does not exist")
    return serialize(row)


@router.get("/v1/listings")
def list_listings(
    seller_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
):
    if status is not None and status not in STATUSES:
        return error(400, "invalid_request", f"unknown status {status!r}")
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT * FROM listings
                WHERE (%s::text IS NULL OR seller_id = %s)
                  AND (%s::text IS NULL OR status = %s)
                ORDER BY created_at DESC, id DESC
                LIMIT %s""",
            (seller_id, seller_id, status, status, limit),
        ).fetchall()
    return {"items": [serialize(r) for r in rows]}


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    moderator_id: StrictStr = Field(min_length=1)
    note: StrictStr | None = None


HUMAN_SQL = """
UPDATE listings
   SET status = %s, outcome = %s, reasons = %s, decided_at = now(),
       moderator_id = %s, moderator_note = %s
 WHERE id = %s AND status = 'needs_human'
RETURNING *
"""


@router.post("/v1/listings/{listing_id}/decision")
def decide_listing(listing_id: str, body: DecisionRequest):
    approve = body.decision == "approve"
    reasons = [
        {
            "rule_id": "HUMAN",
            "message": f"moderator {body.moderator_id} {'approved' if approve else 'rejected'} the listing"
            + (f": {body.note}" if body.note else ""),
            "detail": {"moderator_id": body.moderator_id, "note": body.note},
        }
    ]
    with db.pool.connection() as conn:
        # Chỉ một request thắng: UPDATE có điều kiện trên status.
        row = conn.execute(
            HUMAN_SQL,
            (
                "published" if approve else "rejected",
                "approved" if approve else "rejected",
                Jsonb(reasons),
                body.moderator_id,
                body.note,
                listing_id,
            ),
        ).fetchone()
        if row:
            return serialize(row)
        exists = conn.execute(
            "SELECT 1 FROM listings WHERE id = %s", (listing_id,)
        ).fetchone()
    if not exists:
        return error(404, "not_found", f"listing {listing_id!r} does not exist")
    return error(409, "not_awaiting_review", "listing is not in needs_human")
