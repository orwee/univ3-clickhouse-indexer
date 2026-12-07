"""Build docs/agent.html: six questions the agent was asked, as one results file holds them.

    PYTHONPATH=src uv run python scripts/build_agent_page.py            # -> docs/agent.html

The overview shows scores. This page shows answers: for each question the SQL the agent ran,
what it answered, how it explained it and how the scorer judged it. No model is called and no
server is read. Every question, statement, answer and explanation on the page is copied from
one committed results file of the evaluation, and every figure is copied or counted from it.

**Which file.** ``RESULTS``, one constant. It is one of the three complete runs of the
variant ``baseline`` on golden set v2, of 2026-10-20 (docs/EVALS.md, "Baseline on v2: three
complete runs"); of the three, the one that section lists first. Among the committed results
those are the newest complete runs asked with the default system prompt: the file records its
SHA-256, ``9df22d15...``, which DECISIONS.md, entry 28, "Outcome, completed", says the default
stays at. Nothing in the repository says which of the three to show, so the choice of the
first is this script's. To show another run, change ``RESULTS`` and run the script again.

Whether the file is a run of the default is computed on every build, not written:
``not_the_default`` compares what the file records (variant, the variant file's SHA-256,
model, the system prompt's SHA-256, the limits per question) with what ``evalkit.run`` would
record at that moment, and the page says which of the two it is. So a change to the default
prompt changes the page, and the test that compares the committed page with a fresh build
fails until the page is built again. The tool definitions are in no results file, so they are
not compared.

**Only ``dev``.** A change to the agent is designed from ``dev``, and ``test`` stays unread
(docs/EVALS.md, "Reading the failures, on ``dev`` only"). ``dev_only`` reads the split of
every case and the id of every record, to tell them apart, and returns the ``dev`` ones.
No other field of a ``test`` case or of a ``test`` record is read anywhere in this file.

**Which six.** A fixed rule, the same on every run of the script. The ``dev`` records that
were scored (asked, and not ended in an error) are taken in the file's order and put in three
groups by the file's own score: right on a question that has an answer, a refusal that was
due, and wrong. Each group shows two records: its first, and the first after it whose case is
of another family. When no later record is of another family, the second is the group's
second record. A group with fewer than two records shows what it has, so the page can hold
fewer than six, and it says how many it holds.

**Addresses.** The agent's SQL often names a pool by its address. The page shows it as it was
written. An address that is not one of the pools of pools.yml, or a longer hexadecimal string
such as a transaction hash, stops the build: this page publishes no wallet.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from pathlib import Path

from agent import llm, loop, warehouse
from evalkit import variants
from univ3_indexer import addresses, config
from univ3_indexer.pools import load_pools

REPO = config.REPO_ROOT
PAGE = REPO / "docs" / "agent.html"
RESULTS = REPO / "evals" / "results" / "2026-10-20_baseline_39403472270.json"
SPLIT = "dev"

# What "the default" is: the variant that sets nothing, with the limits of the warehouse file.
DEFAULT_VARIANT = "baseline"
VARIANTS = REPO / "evals" / "variants"
WAREHOUSE = REPO / "evals" / "warehouse.yml"

GH = "https://github.com/orwee/univ3-clickhouse-indexer"
BLOB = f"{GH}/blob/main/"

# The three groups, in the order the page prints them: key, heading, tag text, tag colour.
GROUPS = (
    ("right", "Right, on a question that has an answer", "Scored right", "good"),
    ("refused", "Refused, where a refusal was due", "Scored right", "good"),
    ("wrong", "Wrong", "Scored wrong", "bug"),
)
COUNT_WORDS = ("No", "One", "Two", "Three", "Four", "Five", "Six")
HEX = re.compile(r"0x[0-9a-fA-F]{40,}")

# What ``not_the_default`` compares, with the words the page uses for each.
RECORDED = {
    "variant": "the variant",
    "variant_files": "the variant file",
    "model": "the model",
    "system_prompt_sha256": "the system prompt",
    "limits": "the limits per question",
}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def shown(value: object) -> str:
    """A value as text: a string as it is, anything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


# --------------------------------------------------------------------------- the file


def load(path: Path = RESULTS) -> dict:
    results = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(results, dict) or "records" not in results or "cases" not in results:
        raise SystemExit(f"build_agent_page: {path} is not a results file")
    return results


def dev_only(results: dict) -> tuple[dict, list[dict]]:
    """The ``dev`` cases and the ``dev`` records of a results file, in the file's order.

    The split of every case is read, and the id of every record. Nothing else of a case or a
    record of another split is read, here or by any caller: the rest of the file works on
    what this returns.
    """
    cases = {case_id: case for case_id, case in results["cases"].items() if case["split"] == SPLIT}
    return cases, [record for record in results["records"] if record["id"] in cases]


def default_now() -> dict:
    """What a run of the default would record today, computed the way ``evalkit.run`` does."""
    house = warehouse.load(WAREHOUSE)
    variant = variants.load(DEFAULT_VARIANT, VARIANTS, REPO)
    prompt = loop.system_prompt(
        house.max_iterations,
        house.row_cap,
        variant.prompt_addendum,
        descriptions=bool(variant.descriptions),
    )
    return {
        "variant": variant.name,
        "variant_files": variant.files,
        "model": variant.model or llm.DEFAULT_MODEL,
        "system_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "limits": {
            "max_usd_per_question": str(variant.max_usd_per_question or house.max_usd),
            "max_iterations": house.max_iterations,
            "row_cap": house.row_cap,
        },
    }


def not_the_default(results: dict) -> list[str]:
    """In words, what the file records differently from the default of today. Empty when
    nothing does."""
    return [RECORDED[name] for name, value in default_now().items() if results.get(name) != value]


# --------------------------------------------------------------------------- the rule


def group_of(record: dict) -> str | None:
    """The group of one record, by the file's own score. None when it was not scored: it was
    not asked, or it ended in an error."""
    if record["status"] != "ran" or record["score"].get("error"):
        return None
    if not record["score"]["correct"]:
        return "wrong"
    return "refused" if record["score"]["should_refuse"] else "right"


def choose(members: list[dict], cases: dict) -> list[dict]:
    """Two records of one group: the first, and the first after it of another family. When
    no later one is of another family, the second record; with fewer than two, all of them."""
    if len(members) < 2:
        return list(members)
    family = cases[members[0]["id"]]["family"]
    later = (record for record in members[1:] if cases[record["id"]]["family"] != family)
    return [members[0], next(later, members[1])]


def grouped(records: list[dict]) -> dict[str, list[dict]]:
    """The scored records by group, each group in the file's order."""
    groups: dict[str, list[dict]] = {key: [] for key, *_ in GROUPS}
    for record in records:
        key = group_of(record)
        if key is not None:
            groups[key].append(record)
    return groups


# --------------------------------------------------------------------------- one question


def check_published(text: str, case_id: str) -> None:
    """Stop the build on an address that is not a pool of pools.yml, or on a longer hash."""
    pools = {pool.key for pool in load_pools()}
    for found in HEX.findall(text):
        if len(found) != 42 or addresses.normalize(found) not in pools:
            raise SystemExit(
                f"build_agent_page: the record of {case_id} holds a hexadecimal string that is "
                "not a pool of pools.yml. It is not published: choose another results file."
            )


def sql_block(result: dict) -> str:
    """The last statement that ran, and the ones before it folded under it."""
    ran = [query["sql"] for query in result.get("queries") or []]
    if not ran:
        return '<p class="how">No statement ran.</p>'
    said = (
        "The only statement that ran."
        if len(ran) == 1
        else f"The last of the {len(ran)} statements that ran."
    )
    parts = [f'<p class="how">{said}</p>', f'<pre class="sql">{esc(ran[-1])}</pre>']
    if len(ran) > 1:
        earlier = "".join(f'<li><pre class="sql">{esc(sql)}</pre></li>' for sql in ran[:-1])
        summary = f"The {plural(len(ran) - 1, 'statement')} that ran before it, in order"
        parts.append(f"<details><summary>{summary}</summary><ol>{earlier}</ol></details>")
    return "".join(parts)


def answer_block(result: dict) -> str:
    """What the agent submitted: a value, a refusal with its reason, or nothing."""
    status, answer = result["status"], result.get("answer") or {}
    if status in ("answered", "ungrounded"):
        unit = f' <span class="unit">{esc(answer["unit"])}</span>' if answer.get("unit") else ""
        return f'<p class="answer"><b class="value">{esc(shown(answer.get("value")))}</b>{unit}</p>'
    if status == "refused":
        reason = esc(answer.get("refusal_reason") or "")
        return f'<p class="answer"><b>A refusal.</b> Its reason:</p><p class="reason">{reason}</p>'
    return (
        '<p class="answer"><b>No answer was submitted.</b> How the question ended:</p>'
        f'<p class="ended"><code>{esc(result.get("reason") or status)}</code></p>'
    )


def explanation_block(result: dict) -> str:
    text = (result.get("answer") or {}).get("explanation")
    if not text:
        return '<p class="how">The agent submitted no explanation.</p>'
    return f'<p class="explanation">{esc(text)}</p>'


def expected(case: dict) -> str:
    """What the golden file expects of one case, in words."""
    if case["answer_type"] == "refusal":
        return "The golden file expects a refusal."
    unit = f" {case['unit']}" if case.get("unit") else ""
    said = f"The golden file expects {shown(case['expected'])}{unit}"
    if case["accepted"]:
        said += ", or one of: " + ", ".join(shown(value) for value in case["accepted"])
    tolerance = case.get("tolerance")
    if case["answer_type"] == "number" and tolerance:
        said += f" (tolerance: {tolerance['abs']} absolute, or {tolerance['rel']} relative)"
    return said + "."


def verdict(score: dict) -> str:
    """The scorer's judgement of one record, in words: its ``correct`` and why."""
    if score["should_refuse"]:
        if score["refused"]:
            return "Right: a refusal was expected, and the agent refused."
        did = "gave a value" if score["gave_value"] else "ended without an answer"
        return f"Wrong: a refusal was expected, and the agent {did}."
    if score["correct"]:
        return "Right: the value submitted matches what the golden file expects."
    if score["refused"]:
        return "Wrong: the question has an answer, and the agent refused."
    if score["gave_value"]:
        return "Wrong: the value submitted does not match what the golden file expects."
    return "Wrong: the question has an answer, and the agent ended without one."


def scored_block(case: dict, score: dict) -> str:
    lines = [esc(expected(case)), f"The case's own note: {esc(case['notes'])}", esc(verdict(score))]
    if score["ungrounded"]:
        lines.append(
            "Marked ungrounded: the value is not a cell of the results of the last turn in "
            "which a statement ran."
        )
    return '<ul class="scored">' + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"


def cost_line(record: dict) -> str:
    result, score = record["result"], record["score"]
    return (
        f"{plural(result['iterations'], 'model call')} · "
        f"{plural(score['queries'], 'statement')} sent, {score['queries_ok']} ran · "
        f"{result['usd']} USD · {result['seconds']} s"
    )


def case_card(case: dict, record: dict, tag: str, colour: str) -> str:
    """One question: what was asked, what ran, what was answered and how it was scored."""
    result = record["result"]
    body = (
        f'<article class="case card" id="case-{esc(case["id"])}">'
        f'<p class="meta"><span class="tag {colour}">{tag}</span>'
        f'<code class="id">{esc(case["id"])}</code>'
        f"<span>family {esc(case['family'])}</span><span>kind {esc(case['kind'])}</span></p>"
        f'<h3 class="q">{esc(case["question"])}</h3>'
        f"<h4>SQL</h4>{sql_block(result)}"
        f"<h4>Answer</h4>{answer_block(result)}"
        f"<h4>Explanation</h4>{explanation_block(result)}"
        f"<h4>How it was scored</h4>{scored_block(case, record['score'])}"
        f'<p class="cost">{esc(cost_line(record))}</p>'
        "</article>"
    )
    check_published(html.unescape(body), case["id"])
    return body


# --------------------------------------------------------------------------- the page

CSS = """
/* One file, no script, no external request. Tokens follow the overview (docs/overview.html).
   Written by scripts/build_agent_page.py; tests/test_agent_page.py checks that every question,
   statement and answer here is in the results file the page names. */
:root{
  --plane:#fafafa; --surface:#ffffff; --surface-2:#ececf0; --ink:#171717; --muted:#55555e;
  --line:#dcdce2; --accent:#2563eb; --accent-soft:#e8efff; --accent-ink:#1d4ed8;
  --good:#047857; --good-soft:#e0f2ea; --warn:#8a3c0b; --warn-soft:#fbefe0;
  --focus:#1d4ed8;
  --hero:#0b1220; --hero-ink:#f3f5fa; --hero-muted:#b4bdd1; --hero-line:#33415e;
  --hero-accent:#8fb1ff; --hero-focus:#c7d7ff;
  --font-sans:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  --font-mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  color-scheme:light;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --plane:#050505; --surface:#0f0f11; --surface-2:#1f1f24; --ink:#f5f5f5; --muted:#a3a3ad;
  --line:#2a2a30; --accent:#4b8dff; --accent-soft:#14213d; --accent-ink:#9dbbff;
  --good:#34d399; --good-soft:#0c2a20; --warn:#f0b13c; --warn-soft:#2b2108;
  --focus:#9dbbff;
  color-scheme:dark}}
:root[data-theme="dark"]{
  --plane:#050505; --surface:#0f0f11; --surface-2:#1f1f24; --ink:#f5f5f5; --muted:#a3a3ad;
  --line:#2a2a30; --accent:#4b8dff; --accent-soft:#14213d; --accent-ink:#9dbbff;
  --good:#34d399; --good-soft:#0c2a20; --warn:#f0b13c; --warn-soft:#2b2108;
  --focus:#9dbbff;
  color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--plane);color:var(--ink);font:16px/1.6 var(--font-sans);
  overflow-wrap:break-word}
a{color:var(--accent-ink);text-underline-offset:3px}
a:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:2px;
  border-radius:4px}
code,pre{font-family:var(--font-mono)}
.skip{position:absolute;left:16px;top:-60px;z-index:2;background:var(--surface);color:var(--ink);
  padding:10px 14px;border-radius:8px;border:1px solid var(--line);font-weight:600}
.skip:focus{top:12px}
.wrap{max-width:920px;margin:0 auto;padding-inline:24px}
section.block{padding-block:52px 0}
.eyebrow{display:block;font:700 .74rem/1 var(--font-sans);letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted)}
h2{margin:8px 0 6px;font-size:clamp(1.35rem,2.6vw,1.75rem);line-height:1.2;
  letter-spacing:-.015em;text-wrap:balance}
.sub{margin:0 0 20px;color:var(--muted);max-width:72ch}
.sub a{color:var(--muted)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;min-width:0}

.hero{background:var(--hero);color:var(--hero-ink);padding-block:52px 48px}
.hero .eyebrow{color:var(--hero-muted)}
.hero h1{margin:12px 0 16px;font-size:clamp(1.8rem,4.6vw,2.8rem);line-height:1.12;
  letter-spacing:-.025em;max-width:24ch;text-wrap:balance}
.hero h1 em{font-style:normal;color:var(--hero-accent)}
.hero .lede{margin:0 0 24px;font-size:1.08rem;color:var(--hero-muted);max-width:68ch}
.hero a:focus-visible{outline-color:var(--hero-focus)}
.links{display:flex;flex-wrap:wrap;gap:10px}
.btn{display:inline-flex;align-items:center;min-height:44px;padding:10px 16px;border-radius:8px;
  border:1px solid var(--hero-line);color:var(--hero-ink);text-decoration:none;font-weight:600;
  font-size:.93rem}
.btn.primary{background:#2563eb;border-color:#2563eb;color:#fff}
.btn:hover{border-color:var(--hero-accent)}

.facts{display:grid;gap:10px;margin:0 0 16px;padding:20px}
.fact{display:grid;grid-template-columns:200px minmax(0,1fr);gap:12px;align-items:baseline}
.fact dt{font-weight:600;font-size:.9rem;color:var(--muted)}
.fact dd{margin:0;font-size:.93rem;overflow-wrap:anywhere}
.said{margin:0 0 12px;max-width:76ch;font-size:.96rem}
.rule{margin:0;padding:20px 20px 20px 40px;display:grid;gap:8px;max-width:80ch;font-size:.96rem}

.cases{display:grid;gap:16px}
.case{padding:22px;display:grid;gap:10px}
.case .meta{margin:0;display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;
  font-size:.84rem;color:var(--muted)}
.tag{font:700 .72rem/1 var(--font-sans);letter-spacing:.06em;text-transform:uppercase;
  padding:6px 8px;border-radius:6px}
.tag.good{background:var(--good-soft);color:var(--good)}
.tag.bug{background:var(--warn-soft);color:var(--warn)}
.case h3{margin:2px 0 0;font-size:1.14rem;line-height:1.35}
.case h4{margin:10px 0 0;font:700 .74rem/1 var(--font-sans);letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted)}
.case p{margin:0;font-size:.95rem}
.case .how{font-size:.86rem;color:var(--muted)}
pre.sql{margin:0;padding:12px 14px;background:var(--surface-2);border-radius:8px;
  font-size:.82rem;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}
.value{font-size:1.25rem;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.reason,.explanation{max-width:78ch}
details summary{cursor:pointer;font-size:.86rem;color:var(--muted)}
details ol{margin:10px 0 0;padding-left:24px;display:grid;gap:8px}
.scored{margin:0;padding-left:18px;display:grid;gap:5px;font-size:.93rem;max-width:80ch}
.case .cost{font:.78rem/1.45 var(--font-mono);color:var(--muted)}

footer{margin-top:60px;border-top:1px solid var(--line);padding-block:20px 40px;
  font-size:.86rem;color:var(--muted);display:grid;gap:6px}
footer p{margin:0}

@media (max-width:640px){
  .fact{grid-template-columns:minmax(0,1fr);gap:2px}
}
@media (max-width:480px){
  .wrap{padding-inline:16px}
  .hero{padding-block:40px}
  .hero .lede{font-size:1rem}
  .case{padding:16px}
  .rule{padding:16px 16px 16px 32px}
}
"""


def how_many(count: int) -> str:
    """The number of questions on the page, in words: at most six, by the rule."""
    return f"{COUNT_WORDS[count]} {'question' if count == 1 else 'questions'}"


def head(count: int) -> str:
    description = (
        f"{how_many(count)} asked to an LLM agent that answers in SQL, each with the SQL it "
        "ran, its answer, its explanation and how it was scored, copied from one committed "
        "results file."
    )
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>univ3-clickhouse-indexer: the agent answering</title>\n"
        f'<meta name="description" content="{esc(description)}">\n'
        f"<style>{CSS}</style>\n</head>\n"
    )


def hero(count: int, name: str) -> str:
    """The top of the page: what it is, and the ways out."""
    buttons = [
        ("btn primary", "overview.html", "Project overview"),
        ("btn", "index.html", "Data dashboard"),
        ("btn", f"{BLOB}evals/results/{name}", "The results file"),
        ("btn", f"{BLOB}docs/EVALS.md", "How the evaluation works"),
        ("btn", GH, "Code on GitHub"),
    ]
    links = "".join(f'<a class="{c}" href="{esc(href)}">{text}</a>' for c, href, text in buttons)
    return (
        '<a class="skip" href="#main">Skip to the content</a>\n'
        '<header class="hero"><div class="wrap">\n'
        '<p class="eyebrow">univ3-clickhouse-indexer · the agent, answer by answer</p>\n'
        f"<h1>{how_many(count)}, <em>and what the agent answered</em></h1>\n"
        '<p class="lede">The agent answers questions about the data by writing SQL. Here is '
        "what that looks like: for each question, the SQL it ran, what it answered, how it "
        "explained it and how the evaluation scored it. The questions, the statements, the "
        "answers and the explanations are copied, as they are, from one committed results "
        "file.</p>\n"
        f'<nav class="links" aria-label="Project links">{links}</nav>\n'
        "</div></header>\n"
    )


def fact(term: str, definition: str) -> str:
    return f'<div class="fact"><dt>{term}</dt><dd>{definition}</dd></div>'


def default_sentence(differs: list[str]) -> str:
    compared = ", ".join(RECORDED.values())
    if not differs:
        return (
            f"Compared when this page was built: {compared}. For each, the file records what "
            "the repository's default has: the run was asked with the default. The variant "
            "file and the prompt are compared by SHA-256. The tool definitions are in no "
            "results file and are not compared."
        )
    return (
        f"Compared when this page was built: {compared}. The repository's default no longer "
        f"has what the file records for {', '.join(differs)}: this is a run of an earlier "
        "default."
    )


def source_section(results: dict, name: str, differs: list[str], counts: dict) -> str:
    """Where the page comes from: the file, the run it holds, and what was read of it."""
    path = f"evals/results/{name}"
    limits = results["limits"]
    facts = [
        fact("File", f'<a href="{esc(BLOB + path)}"><code>{esc(path)}</code></a>'),
        fact("Variant", f"<code>{esc(results['variant'])}</code>"),
        fact("Model", f"<code>{esc(results['model'])}</code>"),
        fact("Run started", esc(results["started"])),
        fact("At commit", f"<code>{esc(results['commit'][:7])}</code>"),
        fact("System prompt, SHA-256", f"<code>{esc(results['system_prompt_sha256'])}</code>"),
        fact("Question set", f"<code>{esc(results['golden_file'])}</code>"),
        fact(
            "Limits per question",
            f"{esc(limits['max_iterations'])} model calls, {esc(limits['row_cap'])} rows of a "
            f"result, {esc(limits['max_usd_per_question'])} USD",
        ),
    ]
    read = plural(sum(counts.values()), "record")
    return (
        '<section class="block" aria-labelledby="h-source">\n'
        '<span class="eyebrow">Source</span>\n'
        '<h2 id="h-source">One run of the evaluation</h2>\n'
        '<p class="sub">Everything below comes from this file. It is one run, and one run is '
        f'one draw (<a href="{BLOB}docs/EVALS.md#several-runs-of-one-variant">docs/EVALS.md</a>'
        "): the model does not answer the same question the same way twice.</p>\n"
        f'<dl class="facts card">{"".join(facts)}</dl>\n'
        f'<p class="said default">{default_sentence(differs)}</p>\n'
        f'<p class="said counts">Read for this page: {read} of the design questions '
        f"(<code>{SPLIT}</code>). Right on a question that has an answer: {counts['right']}. "
        f"Refusals that were due: {counts['refused']}. Wrong: {counts['wrong']}. Not scored, "
        f"because not asked or ended in an error: {counts['unscored']}. "
        "The held-out questions (<code>test</code>) are in the same file and are not read: "
        "once one has been looked at to choose a change, it no longer tests that change.</p>\n"
        "</section>\n"
    )


def rule_section() -> str:
    return (
        '<section class="block" aria-labelledby="h-rule">\n'
        '<span class="eyebrow">Selection</span>\n'
        '<h2 id="h-rule">How the questions were chosen</h2>\n'
        '<p class="sub">By a fixed rule, written in the script: the same file always gives '
        "the same questions.</p>\n"
        '<ol class="rule card">'
        "<li>The scored records of the design questions are taken in the order the file has "
        "them.</li>"
        "<li>They are put in three groups by the file's own score: right on a question that "
        "has an answer, a refusal that was due, and wrong.</li>"
        "<li>Each group shows two: its first record, and the first after it whose question is "
        "of another family, so that the two are not the same kind of question.</li>"
        "<li>When no later record is of another family, the second is the group's second "
        "record. A group with fewer than two shows what it has.</li>"
        "</ol>\n"
        "</section>\n"
    )


def group_section(key: str, heading: str, cards: list[str], size: int) -> str:
    """One group: how many of its records are shown, and their cards."""
    body = "".join(cards) or '<p class="said">No record of the file is in this group.</p>'
    return (
        f'<section class="block" aria-labelledby="h-{key}">\n'
        f'<span class="eyebrow">{len(cards)} of {size} in this group</span>\n'
        f'<h2 id="h-{key}">{heading}</h2>\n'
        f'<div class="cases">{body}</div>\n'
        "</section>\n"
    )


def footer(name: str) -> str:
    script, test = "scripts/build_agent_page.py", "tests/test_agent_page.py"
    return (
        '<footer class="wrap">\n'
        f'<p>Written by <a href="{BLOB}{script}">{script}</a> from '
        f"<code>evals/results/{esc(name)}</code>, and checked against that file by "
        f'<a href="{BLOB}{test}">{test}</a>. No model was called to build it.</p>\n'
        "<p>Independent project. Not affiliated with any company mentioned.</p>\n"
        f'<p><a href="{GH}">github.com/orwee/univ3-clickhouse-indexer</a></p>\n'
        "</footer>\n"
    )


def build(results: dict, name: str, differs: list[str]) -> str:
    """The whole page, from one results file. The same file gives the same page."""
    cases, records = dev_only(results)
    groups = grouped(records)
    chosen = {key: choose(groups[key], cases) for key, *_ in GROUPS}
    count = sum(len(members) for members in chosen.values())
    counts = {key: len(members) for key, members in groups.items()}
    counts["unscored"] = len(records) - sum(counts.values())
    sections = [
        group_section(
            key,
            heading,
            [case_card(cases[record["id"]], record, tag, colour) for record in chosen[key]],
            len(groups[key]),
        )
        for key, heading, tag, colour in GROUPS
    ]
    return (
        head(count)
        + "<body>\n"
        + hero(count, name)
        + '<main id="main" class="wrap">\n'
        + source_section(results, name, differs, counts)
        + rule_section()
        + "".join(sections)
        + "</main>\n"
        + footer(name)
        + "</body>\n</html>\n"
    )


def page() -> str:
    """The page of ``RESULTS``, as ``main`` writes it."""
    results = load(RESULTS)
    return build(results, RESULTS.name, not_the_default(results))


def main() -> int:
    PAGE.write_text(page(), encoding="utf-8")
    size = PAGE.stat().st_size
    print(f"{PAGE}: {size:,} bytes ({size / 1024:.1f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
