# The agent: one question, answered with SQL

`python -m agent` gives a model three tools, lets it write SQL against the dbt marts, and
prints an answer that the last result supports, a refusal, or nothing. It lives in
[`src/agent/`](../src/agent/__init__.py), a package that knows nothing about this
warehouse: the database, the tables and the limits come from
[`evals/warehouse.yml`](../evals/warehouse.yml), and column names and types from the
database itself.

**Status on 2026-10-11: the agent has never answered a real question.** There is no model
key on this server, and the real server has no read-only user
([AGENT_ACCESS.md](AGENT_ACCESS.md)). Everything below is what the code does, checked by
tests that drive it with a scripted model. How well a real model follows the prompt is not
known yet.

## Running it

```sh
PYTHONPATH=src uv run --group agent python -m agent "How many rows does the largest table have?" \
    [--config evals/warehouse.yml] [--max-usd 0.25] [--json] [--model claude-haiku-5-5]
```

It needs two things, and stops with exit code 2 when either is missing:

- **The read-only ClickHouse user**, through `agent-reader.env` or the `AGENT_READER_*`
  variables ([AGENT_ACCESS.md](AGENT_ACCESS.md)). It connects as that user and as nobody
  else. There is no fallback to `indexer`: the code to connect as another user is not in
  the package, and a test keeps it that way.
- **`ANTHROPIC_API_KEY`**, read through `config.require_api_key`. A variable in the
  environment wins over `api-keys.env`. No key is stored on the server that holds the data.

It prints the answer, the SQL that produced it and the cost; `--json` prints the whole
result, every tool call included. Exit code 0 for an answer or a refusal, 1 when there is
no answer or the answer is not grounded, 2 when the command could not run.

The model is `claude-haiku-5-5` unless `--model` names another one that has a line in
`PRICES` ([`src/agent/llm.py`](../src/agent/llm.py)). A model without a recorded price is
refused: its cost could be neither bounded nor computed.

## Serving it over HTTP, with a trace per question

[`src/agent/service.py`](../src/agent/service.py) puts the same loop behind one endpoint.
The owner starts it by hand, on his machine:

```sh
PYTHONPATH=src uv run --group agent uvicorn agent.service:app_from_env --factory \
    --host 127.0.0.1 --port 8000
curl -s localhost:8000/ask -H 'content-type: application/json' \
    -d '{"question": "How many rows does the largest table have?"}'
```

- `POST /ask` takes `question` and, optionally, `max_usd`, which may lower the warehouse
  file's limit and never raise it. It answers 200 for every ending of the question, with
  `status`, `answer`, `unit`, `sql`, `explanation`, `refusal_reason`, `usd`, `iterations`,
  `model` and `trace_id`. A request that is not valid is a 422. When the read-only user does
  not connect it is a 503 whose reason names no host, user or password.
- It needs what the command needs, and checks both before it serves anything: the
  read-only user and the model key. Without either it does not start. There is no fallback.
- Every question is one trace: a span `agent.ask`, and under it one `llm.complete` per
  model call and one `tool.describe_schema` or `tool.run_sql` per tool call, with the SQL,
  the tokens and the status. The spans go to `<data dir>/agent/traces.jsonl`, one JSON line
  each, through the exporter in [`src/agent/traces.py`](../src/agent/traces.py): no
  collector and no backend. `grep` on a response's `trace_id` gives the whole question.
- Spending goes to the same ledger as the command, one scope per question.

The tests ([`tests/test_agent_service.py`](../tests/test_agent_service.py)) build the app
with a scripted model and canned tools and call it through FastAPI's `TestClient`: no
server is started, and they need no key and no network.

To read the traces file as a table instead of with `grep`
([`src/agent/trace_summary.py`](../src/agent/trace_summary.py)):

```sh
PYTHONPATH=src uv run python -m agent.trace_summary
```

With no argument it reads `<data dir>/agent/traces.jsonl`, found the way the service finds
it, so it is the file the service writes when both run as the same user with the same
`UNIV3_DATA_DIR`; a path as its argument reads that file instead. It reads the file and
nothing else, so it needs neither the key nor the read-only user, and the service does not
have to be running. It prints one row per question: how it ended (the `status` of the
response, `unavailable` when the read-only user did not connect, or `-` when the question
ended in an exception the service does not handle, which leaves no status), the seconds of
its `agent.ask` span, how many `llm.complete` spans and how many `tool.*` spans it has, and
the slowest of them. Then one row per span name, with the median and the 95th percentile of
its seconds over the whole file. A question whose `agent.ask` span is not in the file,
because it is still running or its process stopped, is a row that says `no root span`. A
malformed line is left out and counted, and the count is printed. The tests
([`tests/test_agent_trace_summary.py`](../tests/test_agent_trace_summary.py)) check it on
files written by hand and on one the service wrote with a scripted model; on 2026-12-07 it
has not been run on a file the service wrote with a real model.

## Asking from GitHub, with no key on any machine

The workflow [`agent`](../.github/workflows/agent.yml) asks one question on GitHub's runner.
It is started by hand and by nothing else.

1. On GitHub, open the **Actions** tab, choose the workflow **agent** in the list on the
   left, and press **Run workflow**.
2. Leave the branch on `main` and fill in the form:
   - `question`: the question, in plain words. Required.
   - `model`: empty for the default in the code, or a model id that has a price in
     `src/agent/llm.py`.
   - `max_usd`: dollars for this question, 0.25 unless changed.
3. **Approve the run.** The job runs in the `agent-eval` environment, which holds the model
   key. When that environment requires a reviewer, the run stops at "Waiting for review"
   until the owner opens it and presses **Review deployments**, then **Approve and deploy**.
   On 2026-10-11 the API showed no such rule on the environment (see the table at the end
   of [AGENTS.md](../AGENTS.md)); without it the run starts at once.
4. **Read the result** on the page of the run, under **Summary**: the question, the status,
   the answer or the refusal, the SQL, the tokens, the cost and the seconds. The whole
   result, every tool call included, is the artifact `agent-result` at the bottom of the
   same page.

The job is green when the status is `answered` or `refused`, and red for anything else: no
answer, an error, an ungrounded answer, or a command that could not run. The summary is written
either way.

What to know before pressing the button:

- **The warehouse it asks is the fixture, not the real one.** The job starts a throw-away
  ClickHouse with the read-only user and loads [`evals/fixture/`](../evals/fixture/fingerprint.json)
  into it ([`scripts/ci_warehouse.sh`](../scripts/ci_warehouse.sh)). The data ends on
  2026-09-25, and `fct_pool_daily_smart_money` is empty there, so a question about smart
  money should end in a refusal.
- **Every run is a paid request** to the model provider, up to `max_usd`.
- **It needs a secret named `ANTHROPIC_API_KEY` in the `agent-eval` environment.** The
  workflow gives it to the one step that runs the agent and to no other.
- **The owner ran it twice on 2026-10-11**, and nobody else has. The first run
  ([38150273030](https://github.com/orwee/univ3-clickhouse-indexer/actions/runs/38150273030))
  ended in an error: the API rejected the request with HTTP 400 because the key was not
  scoped to a workspace, and booked nothing. The second
  ([38150882341](https://github.com/orwee/univ3-clickhouse-indexer/actions/runs/38150882341))
  answered its question in three model calls. Both figures are in the artifacts of those
  runs, not in this repository.

### A second provider

`python -m agent "..." --provider cheaperinference --model claude-sonnet-5.5` sends the
question through the CheaperInference gateway instead of Anthropic, with the key
`CHEAPERINFERENCE_API_KEY`. The default is `anthropic`. A model id is valid for one
provider only, and a run never falls back from one to the other
([decision 23](../DECISIONS.md#23-a-second-provider-only-when-a-variant-names-it)). The
result then also carries what the gateway reported: the model that answered, what it
billed, and its headers about the call. In the `agent` workflow it is the input `provider`.
**No request has been sent through it yet.**

## How a question ends

| Status | Meaning |
|---|---|
| `answered` | `submit_answer` was called and its value is a cell of a result of the last turn that ran a query |
| `refused` | The model said the data cannot answer, and why. A correct outcome |
| `ungrounded` | `submit_answer` was called and its value is **not** such a cell |
| `no_answer` | The cap on model calls was reached, or the model stopped on its own. The model's outcome |
| `error` | The API or the network failed, or the budget refused a call. Not the model's outcome |

At the cap the result is `no_answer`. The loop never builds an answer out of what it has
seen.

**One kind of request is sent again**: one the API answered with 429 (too many requests) or
529 (overloaded). Those say the request was not served, so nothing was billed, and sending
it again is not a second paid attempt. The loop waits what the `retry-after` header says,
at most 60 seconds (with no header: 10, 20 and 40 seconds), and sends the same request
again, at most three times for one call. Every wait is in the result, under `waits`, and
in the ledger as a line booked at zero. Nothing else is ever sent twice.

**When a model call fails** for any other reason, or is refused a fourth time, the question
ends there as `error`. The reason says what failed. When the API answered with an error status it reads
`llm_error: BadRequestError: HTTP 400, invalid_request_error: …`: the status code, the API's
own error type and the first 300 characters of its message, taken from the body of the
response and from nowhere else, so never the request, a header or the key. That reason is
in the plain output, in the JSON and in the workflow's summary. What the call costs depends
on what happened. A request the API rejected with a 4xx status or with 529 was not served,
so it is booked at zero, and the ledger note says so. A timeout, a lost connection and any
other 5xx may have been served and billed, so they are booked at the worst case of the call.

The result also keeps `last_result`: the column names and the first 50 rows of the last
query that ran, which is what the answer was checked against.

## Guardrails: what the server enforces and what is code

The decision and its reasons are entry
[21](../DECISIONS.md#21-the-agents-guardrails-what-the-server-enforces-and-what-is-code) of
DECISIONS.md; the read-only user is entry
[19](../DECISIONS.md#19-a-read-only-user-limited-to-the-marts-for-readers-and-agents).

**Enforced by ClickHouse**, whatever this code does, for the user `agent_reader`
([`clickhouse/users.d/agent_reader.xml`](../clickhouse/users.d/agent_reader.xml)):

- it cannot write, create, alter or drop anything (`readonly = 1`);
- it can read five tables, by name, and no others;
- it cannot change a setting, so a query stops at 10 s, at 10,000 result rows and at
  500,000,000 bytes of memory;
- it cannot read from outside the database.

**Enforced by code only**, which a bug or a later change can weaken:

- the agent connects as `agent_reader` and stops when that user is not available;
- the SQL guard ([`sql_guard.py`](../src/agent/sql_guard.py)): one statement, `SELECT`
  only, no `SETTINGS`, `FORMAT` or `INTO OUTFILE`, no table function that reads from
  outside. It gives the model a clear sentence early. It is not the security boundary;
- at most 200 rows of a result reach the model, and the same SQL is not sent twice after
  it failed;
- at most 6 model calls per question;
- a dollar budget per question, checked before every model call, with a ledger; no retry,
  except of a request the API answered with 429 or 529, which was not served;
- the answer must be a cell of a result of the last turn that ran a query, or it is marked
  `ungrounded`.

**Instructions, not enforcement.** The prompt
([`prompts/system.md`](../src/agent/prompts/system.md)) tells the model to do all
arithmetic in SQL, to copy the value from the last result, and to refuse instead of
guessing. Only the grounding check and the cap catch a model that ignores them.

## Limits

| Limit | Value | Where |
|---|---|---|
| Rows of one result handed to the model | 200 | `evals/warehouse.yml`, `row_cap` |
| Model calls per question | 6 | `evals/warehouse.yml`, `max_iterations` |
| Dollars per question | 0.25 | `evals/warehouse.yml`, `max_usd`; `--max-usd` |
| Output tokens per model call | 4,096 | `loop.DEFAULT_MAX_TOKENS` |
| Seconds per model call | 120, one attempt | `AnthropicLLM` |
| Seconds per query | 10 | the server, for `agent_reader` |
| Rows per query result | 10,000 | the server, for `agent_reader` |
| Memory per query | 500,000,000 bytes | the server, for `agent_reader` |

Every model call is written to a ledger, one JSON line each, at
`<data directory>/agent/ledger.jsonl`, outside the repository.

## Three behaviours a reader would not guess

### 1. The budget can stop a question with most of its money unspent

Before a model call is sent, the budget is asked whether the **worst case** of that call
still fits. The worst case is computed without asking anybody: every byte of the request is
counted as one input token, plus an allowance of 2,000, and the output is counted at its
cap of 4,096 tokens. A token is at least one byte, so this is a true upper bound, and it
needs no request. It is also loose: a real request has several bytes per token, so the
bound is several times the real input.

What that means depends on the price of the model. Measured by
[`tests/test_agent_budget_fit.py`](../tests/test_agent_budget_fit.py) on the marts fixture,
with a scripted model: six model calls, five of them a query returning 150 rows (about 25 kB
each) and the sixth the answer, on the default 0.25 USD.

| Model | Calls sent before the budget refused the next | Spent by then, under the assumption below |
|---|---|---|
| `claude-haiku-5-5` | 6 of 6 | about $0.01 |
| `claude-opus-5-5` | 2 of 6 | about $0.05 |
| `claude-sonnet-5-5` | 3 of 6 | about $0.06 |

How to read it:

- The number of calls is a property of the bound: it does not depend on what the model
  really uses, only on the size of the conversation and the price.
- The dollars are **not a measurement of a real model**. The scripted model reports one
  input token per four bytes and 300 output tokens per call; that is an assumption written
  in the test.
- A separate review session, with its own script and as the read-only user, got 2 of 6 for
  `claude-opus-5-5` and 4 of 6 for `claude-sonnet-5-5`, with 0.02 and 0.08 USD spent. Its
  results were smaller than the ones here; the conclusion is the same.
- With the default model the bound is not what stops a question. With the other two,
  raise `--max-usd` or expect `error` with the reason `budget:` on questions that read
  large results.

`claude-haiku-5-5` is priced by prompt length: a request whose prompt is over 100,000
tokens pays five times as much for every token of that request. The real cost uses the
prices of the call's own prompt length (all input tokens, cache reads and cache writes
included). The worst case uses the higher prices as soon as its ceiling is over 100,000,
even though the real prompt is then usually far under it.

### 2. A result over the server's row limit is an error, not a cut result

Two limits act on a result, and they behave differently.

- Up to 10,000 rows, the tool hands the model the first 200 and sets `truncated` to true.
- Over 10,000 rows, the server refuses the whole query with error 396
  (`TOO_MANY_ROWS_OR_BYTES`). The model gets no rows at all, only the error, and has to
  aggregate or add `LIMIT`. The prompt says so.

So `truncated` never means "there were more than 10,000". A test in
`tests/test_agent_tools.py` reproduces both sides with a session row limit.

### 3. An ungrounded answer is kept, and marked

When the value of `submit_answer` is not a cell of a result of the last turn in which a
query ran, the answer is not thrown away and the question is not retried. The result keeps the answer as the
model gave it, with status `ungrounded`, and the command prints `UNGROUNDED, do not trust`
and exits with 1.

What counts as the same cell: numbers are compared as numbers, so `"6.802048"`, `6.802048`
and `"6.8020480"` are one value; everything else is compared as text, exactly. For a list,
every element has to be a cell.

Two things were changed on 2026-10-12, after the first baseline showed the check marking
right answers that came straight out of a result
([EVALS.md](EVALS.md#the-grounding-check-was-too-strict)):

- **A number sent as a JSON number is compared as a double.** A `Decimal(76, 18)` cell such
  as `17961.320063199079530937` cannot travel in a JSON number: it arrives as
  `17961.32006319908`. That is the cell when the cell, read as a double, is that same
  double. A value sent as text is still compared digit for digit, and a cell that is a whole
  number is always compared exactly.
- **Every query of the last turn counts.** The model may send several queries in one turn.
  Which of them is "the last" is then the order they were written in, so all of them are
  checked. A result of an **earlier** turn still does not count: a value read, followed by
  another query, is ungrounded.

The prompt was not changed: it still asks for a cell of the last result, copied as text.

Grounded does not mean right. It shows the value came out of the data, not that the query
measures what was asked.
