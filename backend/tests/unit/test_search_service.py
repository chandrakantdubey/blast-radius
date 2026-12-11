import pytest

from blast_radius.errors import ApiError
from blast_radius.services.search import sanitize_query, shape_hits


def test_sanitize_keeps_allowed_tokens():
    assert sanitize_query('"@sc/pkg" (a.b_c-d) \\') == "@sc/pkg a.b_c-d"


def test_sanitize_rejects_empty():
    with pytest.raises(ApiError) as e:
        sanitize_query('"()\\')
    assert e.value.status == 422 and e.value.code == "validation_error"


def test_shape_orders_by_score_then_id_and_limits():
    rows = [
        {"kind": "package", "id": "npm:b", "eco": "npm", "name": "b", "score": 1.0},
        {"kind": "advisory", "id": "A", "summary": "s", "score": 1.0},
        {"kind": "advisory", "id": "Z", "summary": None, "score": 2.0},
    ]
    out = shape_hits(rows, 2)
    assert [h["id"] for h in out] == ["Z", "A"]
    assert out[0]["type"] == "advisory"
