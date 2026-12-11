import asyncio

import pytest

from blast_radius.db.repo import Repository
from blast_radius.errors import ReadOnlyViolation


def test_ensure_schema_and_counts_on_empty_file_store(tmp_path):
    async def scenario():
        repo = await Repository.open(str(tmp_path / "s.rl"))
        try:
            await repo.ensure_schema()
            await repo.ensure_schema()
            counts = await repo.counts()
            assert counts.total_nodes == 0
            assert counts.total_relationships == 0
            assert await repo.dump() == []
        finally:
            await repo.close()

    asyncio.run(scenario())


def test_run_write_dump_and_reset(tmp_path):
    async def scenario():
        repo = await Repository.open(str(tmp_path / "s.rl"))
        try:
            await repo.ensure_schema()

            def write(conn):
                conn.cursor().execute(
                    "CREATE (:Service {name: $n})-[:USES {via: $n}]->"
                    "(:PackageVersion {key: $k, version: '1'})",
                    {"n": "api", "k": "npm:x@1"},
                )

            await repo.run(write, write=True)
            counts = await repo.counts()
            assert counts.nodes == {"PackageVersion": 1, "Service": 1}
            assert counts.relationships == {"USES": 1}
            assert len(await repo.dump()) == 3
            await repo.reset_store_contents()
            assert (await repo.counts()).total_nodes == 0
        finally:
            await repo.close()

    asyncio.run(scenario())


def test_read_only_repository_rejects_writes(tmp_path):
    path = str(tmp_path / "s.rl")

    async def scenario():
        repo = await Repository.open(path)
        await repo.ensure_schema()
        await repo.close()
        ro = await Repository.open(path, read_only=True)
        try:
            assert (await ro.counts()).total_nodes == 0
            with pytest.raises(ReadOnlyViolation):
                await ro.reset_store_contents()
        finally:
            await ro.close()

    asyncio.run(scenario())
