"""The status file and the history line a run of the daily DAG leaves (ROADMAP R24).

Synthetic inputs only: a reconciliation CSV written here, and a client that answers the one
query with made-up counts. No server, no network.
"""

import csv
import datetime as dt
import json
import os
import re

import pytest

from univ3_indexer import config, reconcile, run_status

DAY = dt.date(2026, 10, 1)
FINISHED = dt.datetime(2026, 10, 2, 0, 41, 7, tzinfo=dt.UTC)
BUSY, QUIET = "0x" + "ab" * 20, "0x" + "cd" * 20
WRITTEN = dt.datetime(2026, 10, 2, 0, 40, 0, tzinfo=dt.UTC)
COLUMNS = ["pool_address", "date", "presence", "over_threshold", "excluded_reason"]
ROWS = [
    (BUSY, "2026-09-29", "both", "0", ""),
    (BUSY, "2026-09-30", "both", "1", ""),
    (QUIET, "2026-09-30", "both", "0", ""),
    (BUSY, "2026-10-01", "both", "0", reconcile.OPEN_CANDLE),  # left out, so not compared
    (QUIET, "2026-10-01", "only_ours", "0", ""),  # one side only, so not compared
]


def reconciliation_csv(path, rows=ROWS, columns=COLUMNS):
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
    os.utime(path, (WRITTEN.timestamp(), WRITTEN.timestamp()))
    return path


VERDICT = {
    "pool_days_compared": 3,
    "pool_days_flagged": 1,
    "report_written_at": "2026-10-02T00:40:00+00:00",
}
ENTRY = {
    "dag": "univ3_daily",
    "logical_date": "2026-10-01",
    "finished_at": "2026-10-02T00:41:07+00:00",
    "swaps_loaded": {BUSY: 900, QUIET: 0},
    "reconciliation": VERDICT,
}


def test_compared_and_flagged_are_counted_from_the_reconciliation_csv(tmp_path):
    assert run_status.reconciliation_verdict(reconciliation_csv(tmp_path / "r.csv")) == VERDICT


def test_the_counts_of_a_committed_csv_are_the_ones_its_report_states():
    """The CSV and the report `make reconcile` wrote on 2026-09-25, both committed."""
    evidence = config.REPO_ROOT / "docs" / "evidence" / "2026-09-25"
    said = re.search(
        r"(\d+) compared, \*\*(\d+) beyond both thresholds\*\*",
        (evidence / "reconciliation.md").read_text(),
    )
    verdict = run_status.reconciliation_verdict(evidence / "reconciliation.csv")
    assert (verdict["pool_days_compared"], verdict["pool_days_flagged"]) == (
        int(said.group(1)),
        int(said.group(2)),
    )
    assert verdict["pool_days_compared"] > verdict["pool_days_flagged"] > 0


def test_the_columns_read_are_columns_reconcile_writes():
    assert {"presence", "excluded_reason", "over_threshold"} <= set(reconcile.CSV_COLUMNS)


@pytest.mark.parametrize(
    "rows, columns", [([], COLUMNS), ([(BUSY, "2026-09-29", "both")], COLUMNS[:3])]
)
def test_a_csv_with_no_rows_or_without_the_columns_is_refused(tmp_path, rows, columns):
    with pytest.raises(ValueError, match="no rows, or no column"):
        run_status.reconciliation_verdict(reconciliation_csv(tmp_path / "r.csv", rows, columns))


def test_a_missing_reconciliation_csv_is_an_error_and_not_a_zero(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_status.reconciliation_verdict(tmp_path / "never-written.csv")


def test_the_entry_has_the_day_the_finish_time_in_utc_the_counts_and_the_verdict():
    madrid = dt.timezone(dt.timedelta(hours=2))
    entry = run_status.record(DAY, FINISHED.astimezone(madrid), {BUSY: 900, QUIET: 0}, VERDICT)
    assert entry == ENTRY
    with pytest.raises(ValueError, match="no time zone"):
        run_status.record(DAY, FINISHED.replace(tzinfo=None), {}, VERDICT)


def test_the_status_file_is_the_last_run_and_the_history_has_one_line_per_run(tmp_path):
    directory = tmp_path / "status"
    later = dict(ENTRY, logical_date="2026-10-02", finished_at="2026-10-03T00:39:00+00:00")
    status, history = run_status.write(directory, ENTRY)
    assert (status, history) == (directory / "univ3_daily.json", directory / "univ3_daily.jsonl")
    assert json.loads(status.read_text()) == ENTRY
    run_status.write(directory, later)
    assert json.loads(status.read_text()) == later
    assert [json.loads(line) for line in history.read_text().splitlines()] == [ENTRY, later]
    assert sorted(path.name for path in directory.iterdir()) == [
        "univ3_daily.json",
        "univ3_daily.jsonl",
    ]


class FakeClient:
    """Answers the one query `day_check.read` makes with the rows it was given."""

    def __init__(self, rows):
        self.rows = rows

    def query(self, sql, parameters=None):
        return type("Result", (), {"result_rows": self.rows})()


def test_the_command_writes_both_files_under_the_data_directory(monkeypatch, tmp_path, capsys):
    pools = [type("Pool", (), {"key": key})() for key in (BUSY, QUIET)]
    rows = [(BUSY, 900, int(dt.datetime(2026, 10, 1, 23, 59, tzinfo=dt.UTC).timestamp()))]
    monkeypatch.setenv(config.DATA_DIR_POINTER, str(tmp_path / "data"))
    monkeypatch.setattr(run_status, "load_pools", lambda: pools)
    monkeypatch.setattr(run_status.ch, "connect", lambda database=None: FakeClient(rows))
    before = dt.datetime.now(dt.UTC).replace(microsecond=0)

    code = run_status.main([
        "--date", DAY.isoformat(), "--database", "test_x",
        "--reconciliation", str(reconciliation_csv(tmp_path / "reconciliation.csv")),
    ])  # fmt: skip

    directory = (tmp_path / "data" / "status").resolve()
    written = json.loads((directory / "univ3_daily.json").read_text())
    assert code == 0
    assert dt.datetime.fromisoformat(written.pop("finished_at")) >= before
    assert written == {k: v for k, v in ENTRY.items() if k != "finished_at"}
    lines = (directory / "univ3_daily.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["logical_date"] == "2026-10-01"
    assert f"status : {directory / 'univ3_daily.json'}" in capsys.readouterr().out


def test_the_files_are_never_inside_the_working_copy(monkeypatch):
    monkeypatch.setenv(config.DATA_DIR_POINTER, str(config.REPO_ROOT / "status-here"))
    with pytest.raises(config.ConfigError, match="inside the working copy"):
        run_status.status_dir()


def test_the_default_csv_is_the_one_reconcile_writes():
    assert run_status.RECONCILIATION_CSV == reconcile.REPORTS / "reconciliation.csv"
