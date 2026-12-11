"""GET /api/search against a real Relate store (Requirements 11.1 to 11.5)."""
import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.db.repo import Repository

from .test_read_queries import BUILD


@pytest.fixture
def client(tmp_path):
    store = str(tmp_path / "api.rl")

    async def build() -> None:
        repo = await Repository.open(store)
        try:
            await repo.ensure_schema()

            def job(conn: Any) -> None:
                cur = conn.cursor()
                for stmt in BUILD:
                    cur.execute(stmt)

            await repo.run(job, write=True)
        finally:
            await repo.close()

    asyncio.run(build())
    with TestClient(create_app(Settings(store_path=store)), raise_server_exceptions=False) as c:
        yield c


def test_search_returns_typed_hits_ordered_by_score(client):
    r = client.get("/api/search", params={"q": "bad", "limit": 10})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "bad"
    types = {h["type"] for h in body["hits"]}
    assert types == {"advisory", "package"}
    scores = [h["score"] for h in body["hits"]]
    assert scores == sorted(scores, reverse=True)
    pkg = next(h for h in body["hits"] if h["type"] == "package")
    assert pkg["id"] == "npm:bad" and pkg["name"] == "bad" and pkg["ecosystem"] == "npm"
    adv = next(h for h in body["hits"] if h["type"] == "advisory")
    assert adv["id"] == "ADV-1" and "summary" in adv


def test_limit_is_applied(client):
    r = client.get("/api/search", params={"q": "bad", "limit": 1})
    assert r.status_code == 200 and len(r.json()["hits"]) == 1


@pytest.mark.parametrize("q", ['"', "(", "a\\", 'bad"', "(bad", "bad\\", "foo:bar", "*", "a AND"])
def test_special_characters_never_500(client, q):
    r = client.get("/api/search", params={"q": q if len(q) >= 2 else q + q})
    assert r.status_code in (200, 422)
    if r.status_code == 422:
        assert r.json()["error"]["code"] == "validation_error"


def test_no_searchable_tokens_is_422(client):
    r = client.get("/api/search", params={"q": '"()'})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "params",
    [{"q": "a"}, {"q": "a" * 201}, {"q": "bad", "limit": 0}, {"q": "bad", "limit": 51}],
)
def test_bounds_are_422(client, params):
    r = client.get("/api/search", params=params)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_boundary_lengths_accepted(client):
    assert client.get("/api/search", params={"q": "ba"}).status_code == 200
    assert client.get("/api/search", params={"q": "a" * 200}).status_code == 200
