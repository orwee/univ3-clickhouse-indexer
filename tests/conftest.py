"""Shared fixtures. Tests that need ClickHouse skip, loudly, when it is not reachable."""

import re
import uuid

import pytest

CREATE_DATABASE = re.compile(r"\s*CREATE\s+DATABASE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?(\w+)`?", re.I)


class OwnDatabases:
    """A client that remembers the databases it was asked to create.

    Everything is passed on to the client it wraps. A test that wants to know whether the
    code it ran dropped its throw-away database asks about these names and no others.
    Counting every `test_*` database on the server, before and after, also counts the ones
    another run of the suite is creating and dropping on the same server at that moment,
    and fails on a database that is none of this test's business (ROADMAP R11).
    """

    def __init__(self, client):
        self._client = client
        self.created: list[str] = []

    def command(self, cmd, *args, **kwargs):
        match = CREATE_DATABASE.match(cmd) if isinstance(cmd, str) else None
        if match:
            self.created.append(match.group(1))
        return self._client.command(cmd, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._client, name)

    def still_there(self) -> list[str]:
        """The databases this client created that exist now, in name order."""
        rows = self._client.query("SELECT name FROM system.databases").result_rows
        return sorted({row[0] for row in rows} & set(self.created))


@pytest.fixture(scope="session")
def clickhouse():
    from univ3_indexer import clickhouse as ch
    from univ3_indexer.config import ConfigError

    try:
        client = ch.connect(database="default")
        client.command("SELECT 1")
    except ConfigError as exc:
        pytest.skip(f"ClickHouse credentials not available: {exc}")
    except Exception as exc:  # noqa: BLE001 - any connection problem means "not available"
        pytest.skip(f"ClickHouse is not reachable: {type(exc).__name__}")
    return client


@pytest.fixture
def temp_database(clickhouse):
    """A throw-away `test_*` database, dropped even when the test fails."""
    name = f"test_{uuid.uuid4().hex[:12]}"
    clickhouse.command(f"CREATE DATABASE {name}")
    try:
        yield name
    finally:
        clickhouse.command(f"DROP DATABASE IF EXISTS {name}")


@pytest.fixture(scope="session")
def marts_database(clickhouse):
    """The marts fixture (evals/fixture) loaded into a throw-away `test_*` database."""
    from evalkit import fixture

    name = f"test_{uuid.uuid4().hex[:12]}"
    clickhouse.command(f"CREATE DATABASE {name}")
    try:
        fixture.load(clickhouse, name)
        yield name
    finally:
        clickhouse.command(f"DROP DATABASE IF EXISTS {name}")
