"""A summary of a traces file: one row per question, and the durations per span name.

    PYTHONPATH=src uv run python -m agent.trace_summary [FILE]

``FILE`` is a file ``agent.traces`` wrote; without it, the one the service writes,
``<data dir>/agent/traces.jsonl``. It prints the path of the file, the counts and two
tables, and exits 0. When the file cannot be read, or the data directory is one
``config.data_dir`` refuses, it says so on standard error and exits 2. It reads the file
and nothing else: no key, no network, no database.

What is read from a span is what ``agent.traces`` writes for every span (``name``,
``trace_id``, ``parent_id``, ``seconds``, ``attributes``) and, from the attributes, the
``agent.status`` that ``agent.service`` sets on the span of the question. The rules:

- A trace is the spans that share a ``trace_id``. Traces come in the order in which their
  first span appears in the file.
- The root of a trace is its first span with no parent; the service names it
  ``agent.ask``. The status of the question is the root's ``agent.status``, and its total
  duration the root's ``seconds``. A root without that attribute, which is what a question
  leaves when it ends in an exception the service does not handle, has no status.
- A trace with no root span is still listed, marked as having none, with no status and no
  total duration: the exporter writes a span when it ends and the root ends last, so a
  question that is still running, or whose process stopped, has the calls it finished in
  the file and not its root. Its calls and its slowest span are those of the spans that are
  there.
- Model calls are the spans named ``llm.complete``. The service writes one around every
  call to the model, one that raises included, so a request sent again after a 429 is
  counted each time. Tool calls are the spans whose name starts with ``tool.``: the
  service writes one for every ``describe_schema`` and ``run_sql``. ``submit_answer`` is
  not a span, so it is in neither count.
- The slowest span is the one with the largest ``seconds`` among the spans that are not
  the root, the first of them in the file when two are equal. A trace with nothing but its
  root has none.
- Per span name, over every trace of the file and with the roots included: how many spans
  have a duration, their median (the middle value, or the mean of the two middle ones) and
  their 95th percentile by nearest rank (the smallest duration with at least 95% of them at
  or below it). Names come sorted.
- A span whose ``seconds`` is null still counts as a call and has no duration: it is never
  the slowest, it is in no median or percentile, and as a root it gives no total duration.
- A line that does not parse as a JSON object with those five fields (``name`` and
  ``trace_id`` strings, ``parent_id`` a string or null, ``seconds`` a finite number or
  null, ``attributes`` an object) is malformed: it is left out, counted, and the count is
  printed. Reading does not stop at it. A line of nothing but white space is skipped and
  not counted.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

from agent import traces
from univ3_indexer import config

MODEL_CALL = "llm.complete"
TOOL_PREFIX = "tool."
STATUS = "agent.status"
FIELDS = ("name", "trace_id", "parent_id", "seconds", "attributes")
NO_ROOT = "no root span"
DASH = "-"
UNREADABLE = 2


@dataclass(frozen=True)
class Question:
    """One trace. ``status`` and ``seconds`` are None when no root gives them."""

    trace_id: str
    has_root: bool
    status: str | None
    seconds: float | None
    model_calls: int
    tool_calls: int
    slowest: tuple[str, float] | None  # the name of the span and its seconds


@dataclass(frozen=True)
class Durations:
    """The spans of one name that have a duration: how many, the median and the p95."""

    name: str
    spans: int
    median: float
    p95: float


@dataclass(frozen=True)
class Summary:
    """``spans`` counts the lines that are spans; ``malformed`` the lines left out."""

    questions: list[Question]
    durations: list[Durations]
    spans: int
    malformed: int


def _is_duration(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer too large to be a float
        return False


def parse_line(line: bytes | str) -> dict | None:
    """The span one line holds, or None when the line is malformed."""
    try:
        span = json.loads(line)
    except ValueError:  # not JSON, or bytes that are not text
        return None
    if not isinstance(span, dict) or any(field not in span for field in FIELDS):
        return None
    well_formed = (
        isinstance(span["name"], str)
        and isinstance(span["trace_id"], str)
        and (span["parent_id"] is None or isinstance(span["parent_id"], str))
        and _is_duration(span["seconds"])
        and isinstance(span["attributes"], dict)
    )
    return span if well_formed else None


def read_spans(path: Path) -> tuple[list[dict], int]:
    """The spans of a traces file, in its order, and the number of malformed lines.

    A line ends at a newline and nowhere else, so text inside a span that holds another
    kind of line break stays in its line.
    """
    spans, malformed = [], 0
    with Path(path).open("rb") as lines:
        for line in lines:
            if not line.strip():
                continue
            span = parse_line(line)
            if span is None:
                malformed += 1
            else:
                spans.append(span)
    return spans, malformed


def percentile_95(values: list[float]) -> float:
    """The smallest value with at least 95% of ``values``, which is not empty, at or below it."""
    ordered = sorted(values)
    return ordered[math.ceil(95 * len(ordered) / 100) - 1]


def _question(trace_id: str, spans: list[dict]) -> Question:
    root = next((span for span in spans if span["parent_id"] is None), None)
    timed = [span for span in spans if span is not root and span["seconds"] is not None]
    slowest = max(timed, key=lambda span: span["seconds"], default=None)
    status = None if root is None else root["attributes"].get(STATUS)
    return Question(
        trace_id=trace_id,
        has_root=root is not None,
        status=status if isinstance(status, str) else None,
        seconds=None if root is None else root["seconds"],
        model_calls=sum(span["name"] == MODEL_CALL for span in spans),
        tool_calls=sum(span["name"].startswith(TOOL_PREFIX) for span in spans),
        slowest=None if slowest is None else (slowest["name"], slowest["seconds"]),
    )


def summarize(path: Path) -> Summary:
    """The summary of the traces file at ``path``, by the rules of the module's docstring.

    Raises ``OSError`` when the file cannot be read.
    """
    spans, malformed = read_spans(path)
    by_trace: dict[str, list[dict]] = {}
    by_name: dict[str, list[float]] = {}
    for span in spans:
        by_trace.setdefault(span["trace_id"], []).append(span)
        if span["seconds"] is not None:
            by_name.setdefault(span["name"], []).append(span["seconds"])
    return Summary(
        questions=[_question(trace_id, own) for trace_id, own in by_trace.items()],
        durations=[
            Durations(name, len(values), statistics.median(values), percentile_95(values))
            for name, values in sorted(by_name.items())
        ],
        spans=len(spans),
        malformed=malformed,
    )


def _seconds(value: float | None) -> str:
    return DASH if value is None else f"{value:.3f}"


def _table(header: list[str], rows: list[list[object]]) -> list[str]:
    """Columns as wide as their widest cell, the header underlined with dashes."""
    cells = [header, *([str(cell) for cell in row] for row in rows)]
    widths = [max(len(row[column]) for row in cells) for column in range(len(header))]
    rule = ["-" * width for width in widths]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        for row in (header, rule, *cells[1:])
    ]


def render(summary: Summary) -> str:
    """The two tables as text. Durations are in seconds, to the millisecond."""
    lines = [f"Traces: {len(summary.questions)}. Spans: {summary.spans}."]
    if summary.malformed:
        lines.append(f"Malformed lines left out: {summary.malformed}.")
    questions = [
        [
            q.trace_id,
            (q.status or DASH) if q.has_root else NO_ROOT,
            _seconds(q.seconds),
            q.model_calls,
            q.tool_calls,
            f"{q.slowest[0]} {_seconds(q.slowest[1])}" if q.slowest else DASH,
        ]
        for q in summary.questions
    ]
    durations = [[d.name, d.spans, _seconds(d.median), _seconds(d.p95)] for d in summary.durations]
    lines += ["", "Per question:", ""]
    lines += _table(
        ["trace_id", "status", "seconds", "model calls", "tool calls", "slowest span"], questions
    )
    lines += ["", "Per span name, seconds:", ""]
    lines += _table(["span", "spans", "median", "95th percentile"], durations)
    return "\n".join(line.rstrip() for line in lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agent.trace_summary", description=__doc__.split("\n")[0]
    )
    parser.add_argument(
        "file", nargs="?", type=Path, help="a traces file; by default the one the service writes"
    )
    args = parser.parse_args(argv)
    try:
        path = args.file or traces.default_traces_file()
    except config.ConfigError as problem:
        print(problem, file=sys.stderr)
        return UNREADABLE
    try:
        summary = summarize(path)
    except OSError as problem:
        reason = problem.strerror or type(problem).__name__
        print(f"Could not read the traces file {path}: {reason}", file=sys.stderr)
        return UNREADABLE
    print(f"Traces file: {path}")
    print(render(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
