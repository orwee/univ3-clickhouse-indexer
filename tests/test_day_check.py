"""The check of the day the daily DAG has just loaded (ROADMAP R18).

The verdict is a pure function and is tested with made-up counts. Reading the counts needs
ClickHouse: those tests fill a throw-away `test_*` database and skip without a server.
"""

import datetime as dt
import re
from collections import defaultdict

import pytest

from evalkit import fixture
from univ3_indexer import clickhouse as ch
from univ3_indexer import day_check

DAY = dt.date(2026, 10, 1)
BUSY, QUIET, EMPTY = "0x" + "ab" * 20, "0x" + "cd" * 20, "0x" + "ef" * 20
NOT_LISTED = "0x" + "12" * 20


def at(clock: str, day: dt.date = DAY) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.fromisoformat(clock), dt.UTC)


# --- the verdict (no server needed) ----------------------------------------------------


def test_a_day_with_swaps_until_its_last_hour_is_complete():
    got = day_check.verdict(DAY, {BUSY: 900, QUIET: 3}, at("23:59:47"))
    assert got.complete
    assert got.reason == (
        "903 swaps on 2026-10-01 in 2 of 2 listed pools, the latest at 23:59:47 UTC"
    )
    assert got.without_swaps == ()


def test_a_day_with_no_swap_in_any_listed_pool_is_incomplete():
    got = day_check.verdict(DAY, {BUSY: 0, QUIET: 0}, None)
    assert not got.complete
    assert got.reason == "no swap of any of the 2 listed pools on 2026-10-01"
    assert got.without_swaps == (BUSY, QUIET)


def test_a_day_whose_latest_swap_is_more_than_the_margin_before_its_end_is_incomplete():
    got = day_check.verdict(DAY, {BUSY: 400, QUIET: 1}, at("16:40:11"))
    assert not got.complete
    assert got.reason == (
        "the latest swap of 2026-10-01 is at 16:40:11 UTC, more than 1:00:00 before the day's end"
    )


def test_the_margin_is_one_hour_and_exactly_one_hour_still_passes():
    assert day_check.MARGIN == dt.timedelta(hours=1)
    assert day_check.verdict(DAY, {BUSY: 1}, at("23:00:00")).complete
    assert not day_check.verdict(DAY, {BUSY: 1}, at("22:59:59")).complete
    assert day_check.verdict(DAY, {BUSY: 1}, at("12:00:00"), dt.timedelta(hours=12)).complete


def test_a_listed_pool_with_no_swap_is_reported_and_not_failed_on():
    got = day_check.verdict(DAY, {BUSY: 500, EMPTY: 0, QUIET: 2}, at("23:58:00"))
    assert got.complete
    assert got.without_swaps == (EMPTY,)
    assert "in 2 of 3 listed pools" in got.reason


@pytest.mark.parametrize(
    "latest",
    [
        None,
        at("00:00:00", DAY + dt.timedelta(days=1)),
        at("23:59:59", DAY.replace(day=30, month=9)),
    ],
)
def test_swaps_with_a_latest_swap_that_is_not_of_that_day_are_a_mistake(latest):
    with pytest.raises(ValueError, match="swaps on 2026-10-01"):
        day_check.verdict(DAY, {BUSY: 5}, latest)


def test_the_figures_the_docstring_gives_for_the_margin_are_the_fixtures():
    """The quietest whole day of the committed marts, counted here and not copied."""
    table = fixture.read_table("fct_pool_daily")
    per_day = defaultdict(int)
    for date, swaps in zip(table.column("block_date"), table.column("swaps"), strict=True):
        per_day[date] += int(swaps)
    whole = sorted(per_day)[1:-1]  # the first and the last day of the data are partial
    quietest = min(whole, key=per_day.get)
    said = re.search(
        r"(\d{4}-\d\d-\d\d), ([\d,]+) swaps in the listed pools\) there is a\s+"
        r"swap every ([\d.]+) seconds",
        day_check.__doc__,
    )
    assert said.groups() == (
        quietest,
        f"{per_day[quietest]:,}",
        f"{86400 / per_day[quietest]:.1f}",
    )


# --- reading the day (needs a server) --------------------------------------------------


def put(clickhouse, database, pool, clock, block, day=DAY):
    stamp = at(clock, day).strftime("%Y-%m-%d %H:%M:%S")
    clickhouse.command(
        f"INSERT INTO {ch.qualified(database)} (pool_address, block_number, block_timestamp, "
        f"log_index) VALUES ('{pool}', {block}, '{stamp}', 0)"
    )


@pytest.fixture
def raw(clickhouse, temp_database):
    ch.apply_ddl(clickhouse, temp_database)
    put(clickhouse, temp_database, BUSY, "00:00:05", 1)
    put(clickhouse, temp_database, BUSY, "23:59:59", 3)
    put(clickhouse, temp_database, QUIET, "11:30:00", 2)
    put(clickhouse, temp_database, NOT_LISTED, "23:59:58", 3)
    put(clickhouse, temp_database, BUSY, "23:59:59", 0, DAY - dt.timedelta(days=1))
    put(clickhouse, temp_database, EMPTY, "00:00:00", 4, DAY + dt.timedelta(days=1))
    return temp_database


def test_the_counts_and_the_latest_swap_are_of_that_utc_day_and_of_the_listed_pools(
    clickhouse, raw
):
    swaps, latest = day_check.read(clickhouse, raw, DAY, [BUSY, QUIET, EMPTY])
    assert swaps == {BUSY: 2, QUIET: 1, EMPTY: 0}
    assert latest == at("23:59:59")
    assert day_check.verdict(DAY, swaps, latest).complete


def test_a_pool_that_is_not_listed_does_not_make_the_day_look_whole(clickhouse, raw):
    swaps, latest = day_check.read(clickhouse, raw, DAY, [QUIET, EMPTY])
    assert swaps == {QUIET: 1, EMPTY: 0}
    assert latest == at("11:30:00")
    assert not day_check.verdict(DAY, swaps, latest).complete


def test_a_day_with_nothing_loaded_reads_as_zeros_and_no_latest_swap(clickhouse, raw):
    swaps, latest = day_check.read(clickhouse, raw, DAY + dt.timedelta(days=5), [BUSY, QUIET])
    assert (swaps, latest) == ({BUSY: 0, QUIET: 0}, None)
    assert not day_check.verdict(DAY + dt.timedelta(days=5), swaps, latest).complete


# --- the command -----------------------------------------------------------------------


class FakeClient:
    """Answers the one query `read` makes with the rows it was given."""

    def __init__(self, rows):
        self.rows = rows
        self.asked: list[tuple[str, dict]] = []

    def query(self, sql, parameters=None):
        self.asked.append((sql, parameters))
        return type("Result", (), {"result_rows": self.rows})()


def run(monkeypatch, rows, labels=None):
    labels = labels or {BUSY: "AAA/BBB 0.05%", QUIET: "CCC/BBB 0.3%"}
    pools = [type("Pool", (), {"key": key, "label": label})() for key, label in labels.items()]
    client = FakeClient(rows)
    monkeypatch.setattr(day_check, "load_pools", lambda: pools)
    monkeypatch.setattr(day_check.ch, "connect", lambda database=None: client)
    code = day_check.main(["--date", DAY.isoformat(), "--database", "test_x"])
    return code, client


def test_the_command_exits_zero_on_a_whole_day_and_names_the_pool_without_swaps(
    monkeypatch, capsys
):
    code, client = run(monkeypatch, [(BUSY, 7, int(at("23:59:30").timestamp()))])
    out = capsys.readouterr().out
    assert code == 0
    assert "complete: 7 swaps on 2026-10-01 in 1 of 2 listed pools" in out
    assert f"no swap on 2026-10-01: CCC/BBB 0.3% ({QUIET}). Reported, not a failure" in out
    ((sql, parameters),) = client.asked
    assert "test_x.raw_swaps" in sql and parameters == {"day": "2026-10-01"}


def test_the_command_exits_non_zero_with_the_reason_on_a_day_cut_short(monkeypatch, capsys):
    code, _ = run(monkeypatch, [(BUSY, 7, int(at("09:15:00").timestamp()))])
    assert code == 1
    assert "INCOMPLETE: the latest swap of 2026-10-01 is at 09:15:00 UTC" in capsys.readouterr().out


def test_the_command_exits_non_zero_on_a_day_with_no_rows(monkeypatch, capsys):
    code, _ = run(monkeypatch, [])
    assert code == 1
    assert (
        "INCOMPLETE: no swap of any of the 2 listed pools on 2026-10-01" in capsys.readouterr().out
    )


def test_the_command_needs_a_date():
    with pytest.raises(SystemExit):
        day_check.main([])
