"""agent.trace_summary: what it reads out of a traces file, rule by rule.

Most tests write a small traces file by hand under ``tmp_path``, with durations chosen so
that every figure can be worked out by eye. Three read a file the real exporter wrote, two
of them through the service as ``tests/test_agent_service.py`` builds it, with a scripted
model and canned tools, so that the summary is checked against the span names and
attributes the service writes, and not only against lines made up here. No server, no
network, no key.
"""

import json

import pytest

from agent import llm, trace_summary, traces
from tests.test_agent_service import ANSWERED, FakeTools, Service, describe, query, rows, submit
from univ3_indexer import config

A, B, C = "a" * 32, "b" * 32, "c" * 32


def span(trace_id, name, seconds, parent="root", **attributes):
    """One line as ``traces.span_to_dict`` shapes it, with the fields the summary reads."""
    return {
        "name": name,
        "trace_id": trace_id,
        "span_id": "0" * 16,
        "parent_id": parent,
        "start": None,
        "end": None,
        "seconds": seconds,
        "status": "UNSET",
        "attributes": attributes,
        "events": [],
    }


def root(trace_id, seconds, status="answered"):
    return span(trace_id, "agent.ask", seconds, parent=None, **{"agent.status": status})


def write(path, *lines):
    """Dicts are written as JSON, strings as they are."""
    text = "".join((ln if isinstance(ln, str) else json.dumps(ln)) + "\n" for ln in lines)
    path.write_text(text, encoding="utf-8")
    return path


# Two finished questions, and a third whose root never reached the file.
SYNTHETIC = [
    span(A, "llm.complete", 0.4),
    span(A, "tool.describe_schema", 0.1),
    span(A, "llm.complete", 0.6),
    span(A, "tool.run_sql", 2.0),
    span(A, "llm.complete", 0.5),
    root(A, 4.0),
    span(B, "llm.complete", 0.3),
    span(C, "llm.complete", 0.9),
    span(C, "tool.run_sql", 0.2),
    root(B, 1.0, status="refused"),
]


def test_a_question_has_its_status_duration_calls_and_slowest_span(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *SYNTHETIC))
    first, second, _ = summary.questions
    assert first == trace_summary.Question(
        trace_id=A,
        has_root=True,
        status="answered",
        seconds=4.0,
        model_calls=3,
        tool_calls=2,
        slowest=("tool.run_sql", 2.0),
    )
    assert second == trace_summary.Question(
        trace_id=B,
        has_root=True,
        status="refused",
        seconds=1.0,
        model_calls=1,
        tool_calls=0,
        slowest=("llm.complete", 0.3),
    )
    assert summary.spans == 10 and summary.malformed == 0


def test_traces_come_in_the_order_of_their_first_span_whatever_is_between(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *SYNTHETIC))
    assert [q.trace_id for q in summary.questions] == [A, B, C]


def test_a_trace_with_no_root_span_is_listed_with_no_status_and_no_duration(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *SYNTHETIC))
    assert summary.questions[2] == trace_summary.Question(
        trace_id=C,
        has_root=False,
        status=None,
        seconds=None,
        model_calls=1,
        tool_calls=1,
        slowest=("llm.complete", 0.9),
    )


def test_a_root_without_the_status_attribute_has_no_status_and_keeps_its_duration(tmp_path):
    lines = [span(A, "llm.complete", 0.2), span(A, "agent.ask", 0.5, parent=None)]
    (question,) = trace_summary.summarize(write(tmp_path / "traces.jsonl", *lines)).questions
    assert question.has_root and question.status is None and question.seconds == 0.5


def test_the_root_is_the_first_span_with_no_parent_whatever_its_name(tmp_path):
    lines = [
        span(A, "agent.ask", 0.2),  # has a parent, so it is not the root
        span(A, "outer", 1.0, parent=None, **{"agent.status": "answered"}),
        span(A, "late", 3.0, parent=None),
    ]
    (question,) = trace_summary.summarize(write(tmp_path / "traces.jsonl", *lines)).questions
    assert (question.status, question.seconds) == ("answered", 1.0)
    assert question.slowest == ("late", 3.0)


def test_a_trace_with_only_its_root_has_no_slowest_span(tmp_path):
    path = write(tmp_path / "traces.jsonl", root(A, 0.5, status="unavailable"))
    (question,) = trace_summary.summarize(path).questions
    assert question.slowest is None and question.status == "unavailable"
    assert (question.model_calls, question.tool_calls) == (0, 0)


def test_of_two_equally_slow_spans_the_first_in_the_file_is_the_slowest(tmp_path):
    lines = [span(A, "tool.run_sql", 1.5), span(A, "llm.complete", 1.5), root(A, 3.0)]
    (question,) = trace_summary.summarize(write(tmp_path / "traces.jsonl", *lines)).questions
    assert question.slowest == ("tool.run_sql", 1.5)


def test_per_span_name_the_median_and_the_95th_percentile_over_the_whole_file(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *SYNTHETIC))
    durations = {d.name: d for d in summary.durations}
    assert [d.name for d in summary.durations] == sorted(durations)
    assert sorted(durations) == [
        "agent.ask",
        "llm.complete",
        "tool.describe_schema",
        "tool.run_sql",
    ]
    # llm.complete, in order: 0.3, 0.4, 0.5, 0.6, 0.9. The median is the third; the nearest
    # rank of the 95th percentile is ceil(0.95 * 5) = 5, the last.
    assert durations["llm.complete"] == trace_summary.Durations("llm.complete", 5, 0.5, 0.9)
    # Two values: the median is their mean, and the rank is ceil(0.95 * 2) = 2.
    assert durations["tool.run_sql"].spans == 2
    assert durations["tool.run_sql"].median == pytest.approx(1.1)
    assert durations["tool.run_sql"].p95 == 2.0
    assert durations["agent.ask"] == trace_summary.Durations("agent.ask", 2, 2.5, 4.0)
    one = durations["tool.describe_schema"]
    assert (one.spans, one.median, one.p95) == (1, 0.1, 0.1)


@pytest.mark.parametrize(
    ("count", "rank"), [(1, 1), (2, 2), (19, 19), (20, 19), (21, 20), (40, 38), (100, 95)]
)
def test_the_95th_percentile_is_the_nearest_rank(count, rank):
    values = [float(n) for n in range(count, 0, -1)]  # 1.0 to count, given out of order
    assert trace_summary.percentile_95(values) == float(rank)
    at_or_below = sum(v <= rank for v in values)
    assert at_or_below / count >= 0.95 > (at_or_below - 1) / count


def test_a_malformed_line_is_left_out_and_counted_and_reading_goes_on(tmp_path):
    no_trace_id = {k: v for k, v in span(A, "llm.complete", 0.1).items() if k != "trace_id"}
    lines = [
        span(A, "llm.complete", 0.4),
        '{"name": "llm.complete", "trace_id": "' + A,  # cut short, as a line half written
        "not json",
        "[1, 2]",
        no_trace_id,
        span(A, "llm.complete", "0.4"),  # seconds is not a number
        span(A, "llm.complete", True),
        span(A, 7, 0.1),
        span(A, "llm.complete", 0.1, parent=5),
        {**span(A, "llm.complete", 0.1), "attributes": []},
        '{"name": "x", "trace_id": "y", "parent_id": null, "seconds": NaN, "attributes": {}}',
        span(A, "llm.complete", 10**400),  # an integer no float can hold
        root(A, 1.0),
    ]
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *lines))
    assert summary.malformed == 11 and summary.spans == 2
    (question,) = summary.questions
    assert question.status == "answered" and question.model_calls == 1
    assert [d.name for d in summary.durations] == ["agent.ask", "llm.complete"]


def test_bytes_that_are_not_text_are_a_malformed_line(tmp_path):
    path = tmp_path / "traces.jsonl"
    good = json.dumps(root(A, 1.0)).encode()
    path.write_bytes(good + b"\n" + good[:20] + b"\xff\xfe\n" + good + b"\n")
    summary = trace_summary.summarize(path)
    assert summary.malformed == 1 and summary.spans == 2


def test_an_empty_line_is_skipped_and_not_counted(tmp_path):
    path = write(tmp_path / "traces.jsonl", "", root(A, 1.0), "   ", "")
    summary = trace_summary.summarize(path)
    assert summary.malformed == 0 and summary.spans == 1


def test_an_empty_file_has_no_traces_and_no_durations(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl"))
    assert summary == trace_summary.Summary(questions=[], durations=[], spans=0, malformed=0)


def test_a_span_with_no_duration_is_a_call_and_is_in_no_duration(tmp_path):
    lines = [span(A, "llm.complete", None), span(A, "tool.run_sql", 0.2), root(A, None)]
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *lines))
    (question,) = summary.questions
    assert question.model_calls == 1 and question.slowest == ("tool.run_sql", 0.2)
    assert question.has_root and question.seconds is None
    assert [d.name for d in summary.durations] == ["tool.run_sql"]


def test_a_line_break_that_is_not_a_newline_stays_inside_its_span(tmp_path):
    """The exporter writes U+2028 as it is, and it must not cut the line in two."""
    path = tmp_path / "traces.jsonl"
    tracer = traces.tracer_provider(path).get_tracer("test")
    with tracer.start_as_current_span("agent.ask") as asked:
        asked.set_attribute("agent.question", "one\u2028two")
    assert "\u2028" in path.read_text(encoding="utf-8")
    summary = trace_summary.summarize(path)
    assert summary.spans == 1 and summary.malformed == 0


def test_the_summary_of_a_file_the_service_wrote(tmp_path):
    """Six questions through the service, each with an ending of its own."""
    refusal = submit(type="refusal", refusal_reason="The data has no prices.")
    limited = llm.LLMError("rate limited", status_code=429, retry_after=0)

    class Refused(Exception):
        code = 516

    app = Service(
        tmp_path,
        [ANSWERED, [describe(), refusal], [RuntimeError("lost")], [limited, refusal], [query()]],
        [FakeTools(rows(42)), FakeTools(), FakeTools(), FakeTools(), Refused(), FakeTools()],
    )
    answered = app.ask(question="How many rows does t have?").json()
    refused = app.ask(question="What will the price be tomorrow?").json()
    failed = app.ask(question="How many?").json()
    resent = app.ask(question="And tomorrow?").json()
    unavailable = app.ask(question="How many?")
    with pytest.raises(IndexError):  # the canned tools have no result for this query
        app.ask(question="How many?")
    assert (failed["status"], resent["status"]) == ("error", "refused")
    assert resent["iterations"] == 1 and unavailable.status_code == 503

    summary = trace_summary.summarize(app.traces_file)
    assert summary.malformed == 0 and summary.spans == len(app.spans()) == 19
    by_id = {q.trace_id: q for q in summary.questions}
    assert list(by_id)[:4] == [r["trace_id"] for r in (answered, refused, failed, resent)]
    assert list(by_id)[4] == unavailable.headers["x-trace-id"]
    assert all(q.has_root for q in summary.questions)
    assert [(q.status, q.model_calls, q.tool_calls) for q in summary.questions] == [
        ("answered", 3, 2),  # describe_schema and run_sql; submit_answer is not a span
        ("refused", 2, 1),
        ("error", 1, 0),  # the call that raised is a span
        ("refused", 2, 0),  # one iteration, sent twice
        ("unavailable", 0, 0),
        (None, 1, 1),  # the tool raised: the root has no agent.status
    ]
    assert answered["iterations"] == 3 and refused["iterations"] == 2
    roots = {s["trace_id"]: s for s in app.spans() if s["parent_id"] is None}
    assert {s["name"] for s in roots.values()} == {"agent.ask"}
    for question in summary.questions:
        assert question.seconds == roots[question.trace_id]["seconds"]
        own = [s for s in app.spans() if s["trace_id"] == question.trace_id]
        children = [s for s in own if s["parent_id"] is not None]
        if not children:
            assert question.slowest is None
            continue
        name, seconds = question.slowest
        assert seconds == max(s["seconds"] for s in children)
        assert name in {s["name"] for s in children if s["seconds"] == seconds}
    durations = {d.name: d for d in summary.durations}
    assert {name: d.spans for name, d in durations.items()} == {
        "agent.ask": 6,
        "llm.complete": 9,
        "tool.describe_schema": 2,
        "tool.run_sql": 2,
    }
    for d in summary.durations:
        assert 0 <= d.median <= d.p95


def test_the_table_has_a_row_per_question_and_a_row_per_span_name(tmp_path):
    summary = trace_summary.summarize(write(tmp_path / "traces.jsonl", *SYNTHETIC, "not json"))
    assert trace_summary.render(summary).splitlines() == [
        "Traces: 3. Spans: 10.",
        "Malformed lines left out: 1.",
        "",
        "Per question:",
        "",
        "trace_id                          status        seconds  model calls  tool calls  "
        "slowest span",
        "--------------------------------  ------------  -------  -----------  ----------  "
        "------------------",
        f"{A}  answered      4.000    3            2           tool.run_sql 2.000",
        f"{B}  refused       1.000    1            0           llm.complete 0.300",
        f"{C}  no root span  -        1            1           llm.complete 0.900",
        "",
        "Per span name, seconds:",
        "",
        "span                  spans  median  95th percentile",
        "--------------------  -----  ------  ---------------",
        "agent.ask             2      2.500   4.000",
        "llm.complete          5      0.500   0.900",
        "tool.describe_schema  1      0.100   0.100",
        "tool.run_sql          2      1.100   2.000",
    ]


def test_a_root_with_no_status_is_a_dash_in_the_table_and_no_line_about_malformed(tmp_path):
    path = write(tmp_path / "traces.jsonl", span(A, "agent.ask", 0.5, parent=None))
    text = trace_summary.render(trace_summary.summarize(path))
    assert "malformed" not in text
    assert f"{A}  -       0.500    0            0           -" in text.splitlines()


def test_the_command_prints_the_table_of_the_file_it_is_given(tmp_path, capsys):
    path = write(tmp_path / "traces.jsonl", *SYNTHETIC)
    assert trace_summary.main([str(path)]) == 0
    printed = capsys.readouterr()
    table = trace_summary.render(trace_summary.summarize(path))
    assert printed.out == f"Traces file: {path}\n{table}\n"
    assert printed.err == ""


def test_without_a_file_the_command_reads_the_one_the_service_writes(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv(config.DATA_DIR_POINTER, str(tmp_path / "data"))
    app = Service(tmp_path, [ANSWERED], [FakeTools(rows(42))])
    trace_id = app.ask(question="How many rows does t have?").json()["trace_id"]
    assert app.traces_file == traces.default_traces_file()
    assert trace_summary.main([]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"Traces file: {app.traces_file}\nTraces: 1. Spans: 6.\n")
    assert f"\n{trace_id}  answered  " in out


def test_a_file_that_cannot_be_read_is_exit_code_2_and_a_line_on_stderr(tmp_path, capsys):
    absent = tmp_path / "absent.jsonl"
    assert trace_summary.main([str(absent)]) == 2
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err == f"Could not read the traces file {absent}: No such file or directory\n"


def test_a_data_directory_inside_the_repo_is_exit_code_2(capsys, monkeypatch):
    monkeypatch.setenv(config.DATA_DIR_POINTER, str(config.REPO_ROOT / "traces"))
    assert trace_summary.main([]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "inside the working copy" in printed.err
