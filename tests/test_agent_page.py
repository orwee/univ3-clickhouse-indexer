"""The page of the agent's answers, docs/agent.html, checked as it is committed.

`scripts/build_agent_page.py` writes the page from the `dev` cases of one committed results
file. These tests hold it to that file: the committed page is the one the script writes,
every question, statement and answer on it is in the `dev` records of the file it names, and
nothing of a `test` case is read to build it. No server, no network, no key, no model. Run
`make agent-page` after changing the script, the results file it names or the default agent.

The tests read the results file themselves, apart from the script, and of a `test` case they
read the split and of a `test` record the id, nothing else.
"""

import copy
import html
import itertools
import json
import re
import sys

import pytest

from evalkit import score
from tests.test_dashboard import parse
from univ3_indexer import addresses
from univ3_indexer.config import REPO_ROOT
from univ3_indexer.pools import load_pools

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import build_agent_page  # noqa: E402

PAGE = REPO_ROOT / "docs" / "agent.html"
OVERVIEW = REPO_ROOT / "docs" / "overview.html"
REPO = "https://github.com/orwee/univ3-clickhouse-indexer"
PAGES = "https://orwee.github.io/univ3-clickhouse-indexer/"
RESULTS_PATH = "evals/results/" + build_agent_page.RESULTS.name

FAKE_ADDRESS = "0x" + "ab" * 20


@pytest.fixture(scope="module")
def page() -> str:
    assert PAGE.exists(), f"{PAGE} is missing: run `make agent-page`"
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def results() -> dict:
    return json.loads(build_agent_page.RESULTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def dev(results) -> tuple[dict, dict]:
    """The `dev` cases and the `dev` records of the file, each by case id."""
    split_of = {case_id: case["split"] for case_id, case in results["cases"].items()}
    cases = {
        case_id: results["cases"][case_id] for case_id in split_of if split_of[case_id] == "dev"
    }
    records = [record for record in results["records"] if split_of[record["id"]] == "dev"]
    assert len({record["id"] for record in records}) == len(records), "one record per case"
    return cases, {record["id"]: record for record in records}


def cards(page: str) -> dict[str, str]:
    """The markup of every question on the page, by case id."""
    found = re.findall(r'<article class="case card" id="case-([^"]+)">(.*?)</article>', page, re.S)
    assert len({case_id for case_id, _ in found}) == len(found), "a case is shown twice"
    return dict(found)


def texts(pattern: str, markup: str) -> list[str]:
    return [html.unescape(text) for text in re.findall(pattern, markup, re.S)]


def text_of(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup)))


# --------------------------------------------------------------------------- the committed page


def test_the_committed_page_is_the_one_the_script_writes(page):
    assert page == build_agent_page.page(), (
        "docs/agent.html is not what scripts/build_agent_page.py writes from the results file "
        "and the default agent of today: run `make agent-page` and commit the page"
    )


def test_the_page_names_its_results_file_and_links_to_it(page):
    assert build_agent_page.RESULTS.is_file()
    assert RESULTS_PATH in text_of(page)
    assert f'href="{REPO}/blob/main/{RESULTS_PATH}"' in page


def test_six_questions_are_shown_two_of_each_group(page, dev):
    cases, records = dev
    shown = cards(page)
    assert len(shown) == 6
    groups = [build_agent_page.group_of(records[case_id]) for case_id in shown]
    assert groups == ["right", "right", "refused", "refused", "wrong", "wrong"]
    families = [cases[case_id]["family"] for case_id in shown]
    assert all(a != b for a, b in zip(families[::2], families[1::2], strict=True))


def test_no_case_on_the_page_is_a_test_case(page, results):
    for case_id in cards(page):
        assert results["cases"][case_id]["split"] == "dev", case_id
    for case_id in re.findall(r'<code class="id">([^<]+)</code>', page):
        assert results["cases"][case_id]["split"] == "dev", case_id


def test_every_question_on_the_page_is_the_one_of_its_dev_case(page, dev):
    cases, records = dev
    for case_id, markup in cards(page).items():
        (question,) = texts(r'<h3 class="q">(.*?)</h3>', markup)
        assert question == cases[case_id]["question"] == records[case_id]["result"]["question"]


def test_every_statement_on_the_page_ran_for_that_question_in_the_file(page, dev):
    _, records = dev
    for case_id, markup in cards(page).items():
        ran = [query["sql"] for query in records[case_id]["result"]["queries"]]
        shown = texts(r'<pre class="sql">(.*?)</pre>', markup)
        assert shown, f"{case_id} shows no SQL"
        assert shown[0] == records[case_id]["result"]["final_sql"] == ran[-1]
        assert shown[1:] == ran[:-1]
    assert len(re.findall(r"<pre", page)) == len(re.findall(r'<pre class="sql">', page))


def test_every_answer_on_the_page_is_the_one_the_file_holds(page, dev):
    _, records = dev
    for case_id, markup in cards(page).items():
        result = records[case_id]["result"]
        answer = result["answer"]
        values = texts(r'<b class="value">(.*?)</b>', markup)
        reasons = texts(r'<p class="reason">(.*?)</p>', markup)
        if result["status"] == "refused":
            assert not values and reasons == [answer["refusal_reason"]]
        else:
            assert result["status"] == "answered" and not reasons
            assert [json.loads(value) for value in values] == [answer["value"]]
            assert texts(r'<span class="unit">(.*?)</span>', markup) == [answer["unit"]]
        explanations = texts(r'<p class="explanation">(.*?)</p>', markup)
        assert explanations == ([answer["explanation"]] if answer["explanation"] else [])


def test_every_score_on_the_page_is_the_files(page, dev):
    cases, records = dev
    for case_id, markup in cards(page).items():
        case, scored = cases[case_id], records[case_id]["score"]
        said = text_of(markup)
        assert ("Scored right" in said) == scored["correct"]
        assert ("Scored wrong" in said) != scored["correct"]
        assert build_agent_page.verdict(scored) in said
        assert build_agent_page.verdict(scored).startswith(
            "Right" if scored["correct"] else "Wrong"
        )
        assert build_agent_page.expected(case) in said
        assert " ".join(case["notes"].split()) in said
        if case["answer_type"] == "refusal":
            assert "expects a refusal" in said
        else:
            assert f"expects {case['expected']} {case['unit']}" in said
        assert f"{records[case_id]['result']['usd']} USD" in said


def test_the_counts_of_the_groups_are_counted_from_the_dev_records(page, dev):
    _, records = dev
    groups = [build_agent_page.group_of(record) for record in records.values()]
    said = text_of(page)
    assert f"Read for this page: {len(records)} records of the design questions" in said
    assert f"Right on a question that has an answer: {groups.count('right')}." in said
    assert f"Refusals that were due: {groups.count('refused')}." in said
    assert f"Wrong: {groups.count('wrong')}." in said
    assert f"ended in an error: {groups.count(None)}." in said


def test_every_address_on_the_page_is_a_pool_of_pools_yml(page):
    pools = {pool.key for pool in load_pools()}
    for found in re.findall(r"0x[0-9a-fA-F]{40,}", page):
        assert len(found) == 42 and addresses.normalize(found) in pools, found


# --------------------------------------------------------------------------- the test split


class Sealed(dict):
    """A case or a record of the `test` split: reading anything but the one field that tells
    which split it is raises, and it never prints what it holds."""

    def __init__(self, allowed: str, fields: dict) -> None:
        super().__init__(fields)
        self.allowed = allowed

    def __getitem__(self, key):
        if key != self.allowed:
            raise AssertionError(f"{key!r} of a test case was read")
        return super().__getitem__(key)

    def _refuse(self, *args, **kwargs):
        raise AssertionError("a test case was read whole")

    get = items = values = keys = __iter__ = __contains__ = _refuse

    def __repr__(self) -> str:
        return "<sealed>"


def sealed(results: dict) -> dict:
    """The same file, with every `test` case and every `test` record sealed."""
    out = {name: value for name, value in results.items() if name not in ("cases", "records")}
    held_out = {case_id for case_id, case in results["cases"].items() if case["split"] != "dev"}
    out["cases"] = {
        case_id: Sealed("split", case) if case_id in held_out else case
        for case_id, case in results["cases"].items()
    }
    out["records"] = [
        Sealed("id", record) if record["id"] in held_out else record
        for record in results["records"]
    ]
    return out


def test_the_real_page_is_built_without_reading_a_test_case(page, results):
    """Of a `test` case only the split is read, and of a `test` record only the id."""
    closed = sealed(results)
    assert sum(isinstance(case, Sealed) for case in closed["cases"].values()) > 0
    rebuilt = build_agent_page.build(
        closed, build_agent_page.RESULTS.name, build_agent_page.not_the_default(closed)
    )
    assert rebuilt == page


def test_the_seal_does_raise_when_a_test_case_is_read():
    case = Sealed("split", {"split": "test", "question": "never shown"})
    assert case["split"] == "test"
    for read in (lambda: case["question"], lambda: case.get("question"), lambda: list(case)):
        with pytest.raises(AssertionError):
            read()
    assert "never shown" not in repr(case)


# --------------------------------------------------------------------------- a file made here


def a_case(case_id: str, family: str, split: str = "dev", expected: str | None = "5") -> dict:
    refusal = expected is None
    return {
        "id": case_id,
        "question": f"The question of {case_id}?",
        "kind": "unanswerable" if refusal else "template",
        "family": family,
        "split": split,
        "answer_type": "refusal" if refusal else "number",
        "expected": expected,
        "accepted": [],
        "unit": None if refusal else "swaps",
        "tolerance": None if refusal else {"abs": "0", "rel": "0"},
        "reference_sql": None,
        "notes": f"The note of {case_id}.",
    }


def a_record(case: dict, status: str = "answered", value: object = 5, sql: str = "") -> dict:
    """One record as a run writes it, scored by the scorer itself."""
    sql = sql or f"SELECT '{case['id']}'"
    answer = {
        "type": "refusal" if status == "refused" else "number",
        "value": None if status == "refused" else value,
        "unit": None if status == "refused" else "swaps",
        "sql": sql,
        "explanation": f"The explanation of {case['id']}.",
        "refusal_reason": f"The reason of {case['id']}." if status == "refused" else None,
    }
    result = {
        "question": case["question"],
        "status": status,
        "reason": "iteration_cap: 6 model calls without an answer" if status == "no_answer" else "",
        "answer": None if status in ("no_answer", "error") else answer,
        "final_sql": sql,
        "tool_calls": [{"name": "run_sql", "summary": {"ok": True}}],
        "queries": [{"sql": sql}],
        "iterations": 2,
        "usd": "0.001",
        "seconds": 1.5,
    }
    return {
        "id": case["id"],
        "repetition": 1,
        "status": "ran",
        "result": result,
        "score": score.score_case(case, result),
    }


def a_file(pairs: list[tuple[dict, dict]]) -> dict:
    """A results file of the default agent of today, holding these cases and records."""
    return {
        **build_agent_page.default_now(),
        "started": "2026-01-01T00:00:00+00:00",
        "commit": "0" * 40,
        "golden_file": "made_here.jsonl",
        "cases": {case["id"]: case for case, _ in pairs},
        "records": [record for _, record in pairs],
    }


def built(pairs: list[tuple[dict, dict]]) -> str:
    return build_agent_page.build(a_file(pairs), "made_here.json", [])


def pair(case: dict, **how) -> tuple[dict, dict]:
    return case, a_record(case, **how)


def test_each_group_shows_its_first_record_and_the_first_after_it_of_another_family():
    cases = {name: a_case(name, family) for name, family in zip("abcd", "xxyz", strict=True)}
    members = [a_record(case) for case in cases.values()]
    assert [r["id"] for r in build_agent_page.choose(members, cases)] == ["a", "c"]
    assert [r["id"] for r in build_agent_page.choose(members[:2], cases)] == ["a", "b"]
    assert [r["id"] for r in build_agent_page.choose(members[:1], cases)] == ["a"]
    assert build_agent_page.choose([], cases) == []


def test_a_record_is_grouped_by_the_scorers_own_judgement():
    with_answer, without = a_case("a", "x"), a_case("b", "y", expected=None)
    assert build_agent_page.group_of(a_record(with_answer)) == "right"
    assert build_agent_page.group_of(a_record(with_answer, value=6)) == "wrong"
    assert build_agent_page.group_of(a_record(with_answer, status="refused")) == "wrong"
    assert build_agent_page.group_of(a_record(with_answer, status="no_answer")) == "wrong"
    assert build_agent_page.group_of(a_record(without, status="refused")) == "refused"
    assert build_agent_page.group_of(a_record(without)) == "wrong"
    assert build_agent_page.group_of(a_record(with_answer, status="error")) is None
    not_asked = {"id": "a", "repetition": 1, "status": "not_run", "why": "not reached"}
    assert build_agent_page.group_of(not_asked) is None


def test_the_verdict_says_right_exactly_when_the_scorer_does():
    with_answer, without = a_case("a", "x"), a_case("b", "y", expected=None)
    for case, how in itertools.product(
        (with_answer, without),
        (
            {},
            {"value": 6},
            {"status": "refused"},
            {"status": "no_answer"},
            {"status": "ungrounded"},
        ),
    ):
        scored = a_record(case, **how)["score"]
        said = build_agent_page.verdict(scored)
        assert said.startswith("Right:" if scored["correct"] else "Wrong:"), (case["id"], how)


def test_a_page_with_fewer_than_six_says_how_many_it_has():
    one_right = [pair(a_case("a", "x"))]
    page = built(one_right)
    assert len(cards(page)) == 1
    assert "<h1>One question, " in page
    assert "1 of 1 in this group" in page and page.count("0 of 0 in this group") == 2
    assert page.count("No record of the file is in this group.") == 2
    parser = parse(page)
    assert not parser.problems and not parser.stack


def test_a_question_that_ended_without_an_answer_shows_how_it_ended():
    page = built([pair(a_case("a", "x"), status="no_answer")])
    (markup,) = cards(page).values()
    said = text_of(markup)
    assert "No answer was submitted." in said and "iteration_cap: 6 model calls" in said
    assert "The agent submitted no explanation." in said
    assert "Wrong: the question has an answer, and the agent ended without one." in said


def test_a_test_case_that_the_rule_would_pick_first_is_not_on_the_page():
    held_out = a_case("zz-not-for-the-page", "x", split="test")
    pairs = [pair(held_out, sql="SELECT 'only the test case ran this'"), pair(a_case("a", "y"))]
    page = built(pairs)
    assert list(cards(page)) == ["a"]
    for of_the_test_case in ("zz-not-for-the-page", "only the test case ran this"):
        assert of_the_test_case not in page
    assert "Read for this page: 1 record of the design questions" in text_of(page)


def test_what_comes_from_the_file_is_escaped():
    case = a_case("a", "x")
    case["question"] = "Is 1 < 2 & <script>alert(1)</script>?"
    page = built([pair(case, sql="SELECT 1 WHERE 1 < 2 AND 'a' = \"a\"")])
    assert "<script" not in page
    (markup,) = cards(page).values()
    assert texts(r'<h3 class="q">(.*?)</h3>', markup) == [case["question"]]
    assert texts(r'<pre class="sql">(.*?)</pre>', markup) == [
        "SELECT 1 WHERE 1 < 2 AND 'a' = \"a\""
    ]


@pytest.mark.parametrize("found", [FAKE_ADDRESS, "0x" + "ab" * 32], ids=["address", "hash"])
def test_an_address_that_is_not_a_pool_stops_the_build(found):
    with pytest.raises(SystemExit, match="not a pool of pools.yml"):
        built([pair(a_case("a", "x"), sql=f"SELECT 1 WHERE sender = '{found}'")])


def test_a_file_asked_with_the_default_of_today_is_said_to_be():
    assert build_agent_page.not_the_default(a_file([])) == []
    said = text_of(built([pair(a_case("a", "x"))]))
    assert "the run was asked with the default" in said and "earlier default" not in said


def test_a_file_asked_with_another_prompt_or_model_is_said_not_to_be_the_default():
    other = copy.deepcopy(a_file([pair(a_case("a", "x"))]))
    other["system_prompt_sha256"] = "0" * 64
    other["model"] = "another-model"
    differs = build_agent_page.not_the_default(other)
    assert differs == ["the model", "the system prompt"]
    said = text_of(build_agent_page.build(other, "made_here.json", differs))
    assert "no longer has what the file records for the model, the system prompt" in said
    assert "a run of an earlier default" in said and "asked with the default" not in said


# --------------------------------------------------------------------------- the page as a page


def test_the_page_is_well_formed_html(page):
    assert page.startswith("<!doctype html>")
    parser = parse(page)
    assert not parser.problems, parser.problems
    assert not parser.stack, f"never closed: {parser.stack}"
    assert parser.counts.get("h1") == 1


def test_nothing_is_loaded_from_anywhere(page):
    """One self-contained file: no script, no stylesheet, no font, no image fetched."""
    assert "<script" not in page
    assert "<link" not in page
    assert "@import" not in page and "url(" not in page and "@font-face" not in page
    for tag in ("<iframe", "<object", "<embed", "<img"):
        assert tag not in page, tag
    assert not re.findall(r'\ssrc\s*=\s*"', page)


def test_every_link_is_a_page_next_to_it_or_a_file_of_the_repository(page):
    urls = re.findall(r'href="([^"]+)"', page)
    for url in urls:
        if url.startswith("#"):
            assert f'id="{url[1:]}"' in page, url
        elif url.startswith(REPO + "/blob/main/"):
            path = url[len(REPO + "/blob/main/") :].split("#")[0]
            assert (REPO_ROOT / path).is_file(), f"{url} points at no file"
        elif url != REPO:
            assert re.fullmatch(r"[a-z]+\.html", url), f"{url} leaves the project"
            assert (PAGE.parent / url).is_file(), f"{url} is not a page of docs/"
    assert "overview.html" in urls and "#main" in urls
    section = (REPO_ROOT / "docs" / "EVALS.md").read_text(encoding="utf-8")
    assert (
        "#several-runs-of-one-variant" in page and "\n## Several runs of one variant\n" in section
    )


def test_headings_never_skip_a_level_and_every_section_is_labelled(page):
    levels = [int(n) for n in re.findall(r"<h([1-6])[\s>]", page)]
    assert levels[0] == 1
    jumps = [(a, b) for a, b in itertools.pairwise(levels) if b > a + 1]
    assert not jumps, f"heading levels skipped: {jumps}"
    labelled = re.findall(r'<section[^>]*aria-labelledby="([^"]+)"', page)
    assert len(labelled) == len(re.findall(r"<section", page))
    for label in labelled:
        assert re.search(rf'<h2[^>]*id="{label}"', page), f"{label} is not a heading"


def test_both_colour_schemes_are_defined_and_the_page_scales(page):
    assert "@media (prefers-color-scheme:dark)" in page
    assert ':root[data-theme="dark"]' in page
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in page
    assert "@media (max-width:480px)" in page


# --------------------------------------------------------------------------- the way in


def test_the_overview_links_to_the_page():
    overview = OVERVIEW.read_text(encoding="utf-8")
    assert f'href="{PAGES}agent.html"' in overview
    assert PAGE.is_file(), "GitHub Pages serves docs/, so the link is to docs/agent.html"
