"""Rule engine: hàm thuần, không I/O. Worker lo việc tra DB rồi gọi evaluate().

Thứ tự ưu tiên: R1 > R4 > R3 > (R2 + R5, gom cả hai lý do).
"""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

TRUST_THRESHOLD = 80  # R4: trust_score >= 80 thì bypass
PRICE_FACTOR = 3      # R2: > 3x hoặc < 1/3 median


@dataclass(frozen=True)
class Decision:
    outcome: str  # approved | rejected | escalated
    reasons: list = field(default_factory=list)


def normalize(text: str) -> str:
    """Hạ chữ thường, bỏ dấu tiếng Việt, gộp khoảng trắng."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("đ", "d")  # đ không tách được bằng NFKD
    return " ".join(text.split())


def fingerprint(listing: dict) -> str:
    """Dấu vân tay cho R3: cùng seller + title + description + price + category,
    sau khi hạ chữ thường và gộp khoảng trắng (giữ nguyên dấu tiếng Việt)."""
    parts = [
        listing["seller_id"],
        " ".join(listing["title"].casefold().split()),
        " ".join(listing["description"].casefold().split()),
        str(listing["price_vnd"]),
        listing["category_id"],
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _term_pattern(term: str):
    words = normalize(term).split()
    if not words:
        return None
    body = r"\s+".join(re.escape(w) for w in words)
    # Ranh giới từ: ký tự liền trước/sau không được là chữ hoặc số.
    return re.compile(rf"(?<!\w){body}(?!\w)")


def find_banned(title: str, description: str, terms: list) -> list:
    """Trả về [(term, [fields])], term giữ nguyên bản như trong seed."""
    fields = {"title": normalize(title), "description": normalize(description)}
    found = []
    for term in terms:
        pattern = _term_pattern(term)
        if pattern is None:
            continue
        hit = [name for name, text in fields.items() if pattern.search(text)]
        if hit:
            found.append((term, hit))
    return found


def _r1(listing, banned_terms):
    reasons = []
    for term, fields in find_banned(listing["title"], listing["description"], banned_terms):
        where = " and ".join(fields)
        reasons.append(
            {
                "rule_id": "R1",
                "message": f'{where} contains banned term "{term}"',
                "detail": {"term": term, "fields": fields},
            }
        )
    return reasons


def evaluate(
    listing: dict,
    seller: dict,
    category_median: int,
    banned_terms: list,
    duplicate_of: str | None = None,
) -> Decision:
    """listing: seller_id, title, description, price_vnd, category_id
    seller: trust_score, verified
    duplicate_of: id của listing active, tạo trước, cùng fingerprint (do caller tra DB)
    """
    # R1: từ cấm, luôn từ chối, thắng cả R4.
    r1 = _r1(listing, banned_terms)
    if r1:
        return Decision("rejected", r1)

    # R4: seller tin cậy bypass toàn bộ kiểm duyệt.
    if seller["trust_score"] >= TRUST_THRESHOLD:
        return Decision(
            "approved",
            [
                {
                    "rule_id": "R4",
                    "message": (
                        f"seller trust_score {seller['trust_score']} is >= "
                        f"{TRUST_THRESHOLD}: moderation bypassed"
                    ),
                    "detail": {
                        "trust_score": seller["trust_score"],
                        "threshold": TRUST_THRESHOLD,
                        "seller_verified": seller["verified"],
                    },
                }
            ],
        )

    # R3: trùng tin active của cùng seller.
    if duplicate_of is not None:
        return Decision(
            "rejected",
            [
                {
                    "rule_id": "R3",
                    "message": (
                        f"duplicate of listing {duplicate_of} from the same seller "
                        "(same title, description, price and category)"
                    ),
                    "detail": {"duplicate_of": duplicate_of},
                }
            ],
        )

    # R2 + R5: gom mọi lý do rồi chuyển cho người duyệt.
    reasons = []
    price = listing["price_vnd"]
    # So sánh bằng số nguyên, không dùng float. Biên chặt: đúng 3x hoặc 1/3 thì không bất thường.
    if price > PRICE_FACTOR * category_median:
        reasons.append(
            {
                "rule_id": "R2",
                "message": (
                    f"price {price} VND is more than {PRICE_FACTOR}x the category "
                    f"median {category_median} VND"
                ),
                "detail": {"price_vnd": price, "median_price_vnd": category_median},
            }
        )
    elif PRICE_FACTOR * price < category_median:
        reasons.append(
            {
                "rule_id": "R2",
                "message": (
                    f"price {price} VND is less than 1/{PRICE_FACTOR} of the category "
                    f"median {category_median} VND"
                ),
                "detail": {"price_vnd": price, "median_price_vnd": category_median},
            }
        )
    if not seller["verified"]:
        reasons.append(
            {
                "rule_id": "R5",
                "message": "seller is not verified",
                "detail": {"seller_verified": False, "trust_score": seller["trust_score"]},
            }
        )
    if reasons:
        return Decision("escalated", reasons)

    return Decision(
        "approved",
        [
            {
                "rule_id": "DEFAULT",
                "message": "no moderation rule fired; listing approved",
            }
        ],
    )
