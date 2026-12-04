import pytest

from app import rules

MEDIAN = 6_000_000
TERMS = ["replica", "fake", "counterfeit", "stolen", "hang gia", "hang nhai"]

ORDINARY = {"trust_score": 64, "verified": True}
TRUSTED = {"trust_score": 92, "verified": True}
TRUSTED_UNVERIFIED = {"trust_score": 88, "verified": False}
AT_THRESHOLD = {"trust_score": 80, "verified": True}
BELOW_THRESHOLD = {"trust_score": 79, "verified": True}
UNVERIFIED = {"trust_score": 70, "verified": False}
BRAND_NEW = {"trust_score": 0, "verified": False}


def listing(**over):
    b = {
        "seller_id": "s-x",
        "title": "iPhone 12 64GB",
        "description": "Còn bảo hành",
        "price_vnd": 6_000_000,
        "category_id": "c-phones",
    }
    b.update(over)
    return b


def run(l=None, seller=ORDINARY, median=MEDIAN, terms=TERMS, dup=None):
    return rules.evaluate(l or listing(), seller, median, terms, dup)


def ids(decision):
    return [r["rule_id"] for r in decision.reasons]


# --- chuẩn hóa ---------------------------------------------------------------

def test_normalize_strips_accents_case_and_spaces():
    assert rules.normalize("  Hàng   GIẢ  ") == "hang gia"
    assert rules.normalize("Đồng hồ") == "dong ho"


# --- R1 ----------------------------------------------------------------------

@pytest.mark.parametrize(
    "title,should_match",
    [
        ("Fake Rolex", True),
        ("this is FAKE!", True),
        ("replica-style bag", True),
        ("stolen", True),
        ("Hàng giả 100%", True),      # có dấu vẫn khớp "hang gia"
        ("HÀNG   NHÁI", True),        # nhiều khoảng trắng, hoa thường
        ("fakery goods", False),      # ranh giới từ: "fakery" không khớp "fake"
        ("unfake", False),
        ("counterfeiting", False),
        ("iPhone 12", False),
    ],
)
def test_r1_word_boundary(title, should_match):
    d = run(listing(title=title))
    assert (d.outcome == "rejected") is should_match
    if should_match:
        assert ids(d) == ["R1"]


def test_r1_message_contains_term_verbatim():
    d = run(listing(title="Cheap REPLICA watch"))
    msg = d.reasons[0]["message"]
    assert 'replica' in msg.lower()
    assert "title" in msg


def test_r1_matches_description_and_reports_field():
    d = run(listing(description="it is fake"))
    assert d.outcome == "rejected"
    assert "description" in d.reasons[0]["message"]


def test_r1_both_fields():
    d = run(listing(title="fake bag", description="really fake"))
    assert "title and description" in d.reasons[0]["message"]


def test_r1_beats_r4():
    d = run(listing(title="replica watch"), seller=TRUSTED)
    assert d.outcome == "rejected"
    assert ids(d) == ["R1"]


def test_r1_beats_r2_and_r5():
    d = run(listing(title="fake", price_vnd=999_000_000), seller=UNVERIFIED)
    assert ids(d) == ["R1"]


# --- R4 ----------------------------------------------------------------------

def test_r4_trusted_bypasses():
    d = run(seller=TRUSTED)
    assert d.outcome == "approved"
    assert ids(d) == ["R4"]


def test_r4_beats_r5():
    d = run(seller=TRUSTED_UNVERIFIED)
    assert d.outcome == "approved"
    assert ids(d) == ["R4"]


def test_r4_exactly_at_threshold_bypasses():
    assert ids(run(seller=AT_THRESHOLD)) == ["R4"]


def test_r4_one_below_threshold_does_not_bypass():
    d = run(seller=BELOW_THRESHOLD)
    assert d.outcome == "approved"
    assert ids(d) == ["DEFAULT"]


def test_r4_beats_r2():
    d = run(listing(price_vnd=100_000_000), seller=TRUSTED)
    assert ids(d) == ["R4"]


def test_r4_beats_r3():
    d = run(seller=TRUSTED, dup="other-id")
    assert d.outcome == "approved"
    assert ids(d) == ["R4"]


# --- R5 ----------------------------------------------------------------------

@pytest.mark.parametrize("seller", [UNVERIFIED, BRAND_NEW])
def test_r5_unverified_escalates(seller):
    d = run(seller=seller)
    assert d.outcome == "escalated"
    assert ids(d) == ["R5"]


# --- R2 (biên chặt) ----------------------------------------------------------

@pytest.mark.parametrize(
    "price,anomalous",
    [
        (6_000_000, False),
        (18_000_000, False),   # đúng 3x: không bất thường
        (18_000_001, True),
        (2_000_000, False),    # đúng 1/3: không bất thường
        (1_999_999, True),
        (0, True),
    ],
)
def test_r2_boundaries(price, anomalous):
    d = run(listing(price_vnd=price))
    assert (d.outcome == "escalated") is anomalous
    if anomalous:
        assert ids(d) == ["R2"]


def test_r2_and_r5_both_reported():
    d = run(listing(price_vnd=100_000_000), seller=UNVERIFIED)
    assert d.outcome == "escalated"
    assert sorted(ids(d)) == ["R2", "R5"]


# --- R3 ----------------------------------------------------------------------

def test_r3_duplicate_rejected():
    d = run(dup="abc")
    assert d.outcome == "rejected"
    assert ids(d) == ["R3"]
    assert d.reasons[0]["detail"]["duplicate_of"] == "abc"


def test_r3_beats_r5():
    d = run(seller=UNVERIFIED, dup="abc")
    assert d.outcome == "rejected"
    assert ids(d) == ["R3"]


# --- fingerprint -------------------------------------------------------------

def test_fingerprint_ignores_case_and_whitespace():
    a = rules.fingerprint(listing(title="iPhone  12", description="Còn  bảo hành"))
    b = rules.fingerprint(listing(title="IPHONE 12", description="còn bảo hành"))
    assert a == b


def test_fingerprint_differs_on_price_seller_category():
    base = rules.fingerprint(listing())
    assert base != rules.fingerprint(listing(price_vnd=6_000_001))
    assert base != rules.fingerprint(listing(seller_id="s-y"))
    assert base != rules.fingerprint(listing(category_id="c-laptops"))


# --- cấu trúc lý do ----------------------------------------------------------

@pytest.mark.parametrize(
    "d",
    [
        run(listing(title="fake")),
        run(seller=TRUSTED),
        run(dup="x"),
        run(seller=UNVERIFIED),
        run(),
    ],
)
def test_every_reason_has_rule_id_and_message(d):
    assert d.reasons
    for r in d.reasons:
        assert r["rule_id"] and r["message"]
