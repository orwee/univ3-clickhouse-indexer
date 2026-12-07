"""What a run of the daily DAG leaves behind: a status file and a line of history.

    python -m univ3_indexer.run_status --date 2026-10-01

It writes, under the data directory and never inside the working copy:

    <data dir>/status/univ3_daily.json     the last run that finished, one JSON object
    <data dir>/status/univ3_daily.jsonl    the same object, one line per run, appended

The object says which UTC day the run was for (its logical date), when it finished, how
many swaps of that day the raw table holds per pool listed in pools.yml, and what the
reconciliation the run has just written says: how many pool-days it compared with the
external source and how many of them it flagged, with the time its CSV was written.

The DAG's last task, `record_run`, runs it after `reconcile`, so it runs only when every
task before it succeeded: a day with no line in the history did not finish. A day that is
run twice has two lines, and the later one is the one that counts. Without it, whether the
pipeline is up to date can only be seen in Airflow's own database and UI.

What it does not say: that the reconciliation's internal check passed is implied (the run
would have stopped at `reconcile`) and not recorded, and the counts are of the whole
reconciliation report, not of the run's day alone.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from univ3_indexer import clickhouse as ch
from univ3_indexer import config, day_check, reconcile
from univ3_indexer.pools import load_pools

DAG_ID = "univ3_daily"
RECONCILIATION_CSV = reconcile.REPORTS / "reconciliation.csv"


def status_dir() -> Path:
    return config.data_dir() / "status"


def reconciliation_verdict(path: Path) -> dict:
    """Pool-days compared and flagged, counted from the CSV `reconcile` writes.

    Compared: on both sides and with no reason to leave it out (a partial day, a candle that
    was still open). Flagged: beyond both thresholds, the column `over_threshold`. The
    file's modification time goes with them, so that figures of an older run can be told
    from this run's. A file that is missing or lacks those columns raises.
    """
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
        columns = set(rows[0]) if rows else set()
    missing = {"presence", "excluded_reason", "over_threshold"} - columns
    if missing:
        raise ValueError(f"{path}: no rows, or no column {sorted(missing)}")
    written = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC)
    return {
        "pool_days_compared": sum(
            row["presence"] == "both" and not row["excluded_reason"] for row in rows
        ),
        "pool_days_flagged": sum(row["over_threshold"] == "1" for row in rows),
        "report_written_at": written.isoformat(timespec="seconds"),
    }


def record(
    day: dt.date, finished_at: dt.datetime, swaps: Mapping[str, int], reconciliation: Mapping
) -> dict:
    """The object both files hold. `finished_at` must carry a time zone; it is stored in UTC."""
    if finished_at.tzinfo is None:
        raise ValueError("finished_at has no time zone")
    return {
        "dag": DAG_ID,
        "logical_date": day.isoformat(),
        "finished_at": finished_at.astimezone(dt.UTC).isoformat(timespec="seconds"),
        "swaps_loaded": dict(swaps),
        "reconciliation": dict(reconciliation),
    }


def write(directory: Path, entry: Mapping) -> tuple[Path, Path]:
    """Replace `<directory>/univ3_daily.json` and append one line to `univ3_daily.jsonl`.

    The status file is written next to itself and renamed over the old one, so a reader
    never sees half of it. Returns both paths.
    """
    directory.mkdir(parents=True, exist_ok=True)
    status, history = directory / f"{DAG_ID}.json", directory / f"{DAG_ID}.jsonl"
    temporary = directory / f"{DAG_ID}.json.tmp"
    temporary.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, status)
    with history.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return status, history


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m univ3_indexer.run_status", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--date", type=dt.date.fromisoformat, required=True, help="a UTC day")
    parser.add_argument("--database", help="default: CLICKHOUSE_DB")
    parser.add_argument(
        "--reconciliation", type=Path, default=RECONCILIATION_CSV, help="the CSV of `reconcile`"
    )
    args = parser.parse_args(argv)
    reconciliation = reconciliation_verdict(args.reconciliation)
    database = args.database or config.load_clickhouse_config().database
    pools = [pool.key for pool in load_pools()]
    swaps, _latest = day_check.read(ch.connect(database=database), database, args.date, pools)
    entry = record(args.date, dt.datetime.now(dt.UTC), swaps, reconciliation)
    status, history = write(status_dir(), entry)
    print(json.dumps(entry, indent=2))
    print(f"status : {status}")
    print(f"history: {history}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
