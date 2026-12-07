# univ3-clickhouse-indexer

1.24 million financial transactions from a public ledger, loaded into a database and
verified against the ledger itself and against an independent provider. On top of that data
sits an agent that answers questions about it by writing SQL, and an evaluation that measures
how often the agent is right, how often it refuses when the data cannot answer, and what each
answer costs.

The ledger is Ethereum and the transactions are trades on Uniswap v3, an exchange that runs
on it: 1,240,618 swaps in 4 pools over 48 days (2026-08-09 to 2026-09-25, up to the node's
finalized block). Three words are enough to follow the rest:

- **Token.** A currency that lives on the ledger. USDC is a dollar. WETH is ether, the
  ledger's own currency, in a form a contract can hold.
- **Pool.** A contract that holds two tokens and trades one for the other with anyone, for a
  fixed fee. `USDC/WETH 0.05%` is a pool. This repository follows four of them.
- **Swap.** One trade against a pool: some of one token in, some of the other out. Every
  swap leaves a public record, and those records are the rows here.

**[Dashboard](https://orwee.github.io/univ3-clickhouse-indexer/)**: the whole result on one page, three minutes ·
**[Project overview](https://orwee.github.io/univ3-clickhouse-indexer/overview.html)**: what the project is and what it shows, for readers who do not read code ·
**Run it with `make demo`**: Docker only, no API key, no network data ·
**[10-minute walkthrough](docs/WALKTHROUGH.md)**: what to open and in what order

## What is here

**The data.** The pipeline reads `Swap` events from an Ethereum JSON-RPC node, lands them as
raw JSONL, loads them into ClickHouse, models them with dbt into five marts and reconciles
them against an independent source.

- **The pipeline agrees with itself exactly.** A recomputation from `raw_swaps` and the
  materialized view match on all 188 pool-days, in raw integer units: 0 differences.
- **It does not agree with the outside, and the gap is measured.** Of those 188 pool-days,
  183 are compared (18 differ by more than 1% *and* 1,000 USD, 19 more by over 1% but less
  than 1,000 USD) and 5 are excluded as incomplete; 2 more exist only in the external source. Each difference
  is located to a pool, a day and usually an hour; [the findings](docs/RECONCILIATION_FINDINGS.md)
  say which are explained and which are not.
- **Main limitation:** the external source publishes no methodology, so a difference can be
  located but not settled. Closing that needs a second source with per-swap rows.

A third source, the Nansen API, adds what a Swap log cannot carry: a classification of the
account that signed the transaction. **Smart-money data: Powered by Nansen API.** The repository
publishes only totals per pool over the days fetched, derived from their classification, and
only for pools with at least five smart-money swaps: no figure per pool and day, and never an
address, a label or a transaction hash from their responses, following their
[redistribution guidelines](https://docs.nansen.ai/mcp/redistribution-guidelines.md). See
[docs/NANSEN.md](docs/NANSEN.md).

**The agent.** A loop around `claude-haiku-5-5` with three tools: describe the schema, run one
read-only `SELECT`, submit an answer that must be a cell of its last result. It reads only
the five marts, through a read-only database user with limits of its own; that user is
defined and tested, and opt-in on the real server (section "The agent and its
evaluation" below, and [docs/AGENT.md](docs/AGENT.md)).

**How it is measured.** Two golden sets whose answers are computed by SQL on a committed
copy of the marts, never typed, each split into `dev` (to design changes on) and `test` (to
measure them). Every change is pre-registered before it runs
([docs/EVAL_PREREGISTRATION.md](docs/EVAL_PREREGISTRATION.md)).

- **Golden set v1, 180 cases: too easy to measure a change.** 445 of 450 answers to cases with
  an answer are right, 98.9% over three runs
  ([`evals/results/2026-10-12_baseline-regrounded.md`](evals/results/2026-10-12_baseline-regrounded.md)).
- **Golden set v2, 240 harder cases.** On its 110 held-out cases with an answer the agent is
  right on 102 by majority of three runs, and it refuses 56 of the 60 held-out questions the
  data cannot answer
  ([`evals/results/2026-10-20_baseline_golden_v2_spread.md`](evals/results/2026-10-20_baseline_golden_v2_spread.md)).
  A question costs about 0.00189 USD and 6.66 seconds
  ([`evals/results/2026-10-20_baseline_vs_zero-day.md`](evals/results/2026-10-20_baseline_vs_zero-day.md)).
- **One change that worked, and why it is not the default.** One paragraph telling the agent
  that a pool-day with no row is 0 got 110 of 110 right, with refusals unchanged
  ([`evals/results/2026-10-20_zero-day_golden_v2_spread.md`](evals/results/2026-10-20_zero-day_golden_v2_spread.md)).
  It wrote the dates of the data, so it was rewritten to read them from the data and tried as
  the default; that version refused 54 of the 60, below the 55 its pre-registered rule asked
  for, and the default stayed as it was
  ([`evals/results/2026-10-20_baseline-coverage_golden_v2_spread.md`](evals/results/2026-10-20_baseline-coverage_golden_v2_spread.md),
  [decision 28](DECISIONS.md#28-a-pool-day-with-no-row-is-zero-by-default-and-the-dates-come-from-the-data)).

**The regression check.** A pull request that touches the agent or the evaluation asks it 30
fixed questions once, after the owner's approval, and fails on any error, any question not
asked, more than 3 wrong, or a cost half as much again as the baseline's
([docs/EVALS.md](docs/EVALS.md#the-regression-check-on-pull-requests)).

**The daily pipeline.** An Airflow DAG, `univ3_daily`, fetches, loads, checks, models, tests
and reconciles one UTC day at a time, and records the run ("Orchestration (Airflow)" below). It is opt-in, and it
has not added a day to this data: the tables still end on 2026-09-25.

**Searching the documentation.** For questions about what the data means, a variant gives the
agent a BM25 search over this README, `DECISIONS.md` and `docs/`, and, only when it asks for
them, over the dbt column descriptions. The right section is in the first five results for 27
of 29 held-out questions
([`evals/results/2026-10-20_retrieval_sources.md`](evals/results/2026-10-20_retrieval_sources.md)).

**Still open.**

- No person has labelled anything: the judge of the agent's explanations and the retrieval
  search are scored against labels a model wrote, which nobody has checked.
- The read-only user is not in force on the real server, and Airflow has not added a day.
- Refusals are the weak spot: a few questions the data cannot answer still get a number.
- The figures are of one model, `claude-haiku-5-5`; one run of a larger model on the design
  questions is not a comparison, and no other provider has completed a run.
- The difference with the external source can be located but not settled: it publishes no
  methodology.

## Architecture

```mermaid
flowchart TD
    pools["pools.yml"]
    verify["scripts/verify_pools.py"]
    rpc["src/univ3_indexer/rpc.py"]
    swap["src/univ3_indexer/swap.py"]
    backfill["src/univ3_indexer/backfill.py<br/>src/univ3_indexer/cli.py"]
    landing["src/univ3_indexer/landing.py<br/>JSONL files, one per 1,000 blocks"]
    loader["src/univ3_indexer/loader.py"]
    raw["sql/001_raw_swaps.sql<br/>raw_swaps"]
    mv["sql/mv/002_swaps_daily_mv.sql<br/>sql/mv/001_swaps_daily_agg.sql"]
    daily["sql/mv/003_swaps_daily_view.sql<br/>swaps_daily"]
    seedgen["scripts/generate_pools_seed.py"]
    seed["dbt/seeds/pools.csv"]
    stg["dbt/models/staging/stg_swaps.sql"]
    dim["dbt/models/marts/dim_pools.sql"]
    mart["dbt/models/marts/fct_pool_daily.sql"]
    legs["dbt/models/marts/fct_round_trip_legs.sql"]
    roundtrips["dbt/models/marts/fct_pool_daily_round_trips.sql"]
    ext["src/univ3_indexer/external.py"]
    exttable["sql/002_external_daily_volume.sql<br/>external_daily_volume"]
    exthourly["sql/004_external_hourly_volume.sql<br/>external_hourly_volume"]
    nansen["src/univ3_indexer/nansen.py"]
    nansentable["sql/003_nansen_smart_money_daily.sql<br/>nansen_smart_money_daily"]
    smartmart["dbt/models/marts/fct_pool_daily_smart_money.sql"]
    findings["docs/RECONCILIATION_FINDINGS.md"]
    recompute["sql/reconciliation/01_recompute_daily_raw.sql"]
    reconcile["src/univ3_indexer/reconcile.py"]
    sanity["src/univ3_indexer/sanity.py<br/>sql/sanity/"]
    fixture["evals/fixture/fingerprint.json<br/>the marts, committed"]
    reader["clickhouse/users.d/agent_reader.xml"]
    agent["src/agent/loop.py<br/>src/agent/tools.py"]
    golden["evals/golden.jsonl"]
    runner["src/evalkit/run.py<br/>src/evalkit/score.py"]

    verify --> pools
    pools --> backfill
    rpc --> backfill
    swap --> backfill
    backfill --> landing
    landing --> loader
    loader --> raw
    raw -- "insert trigger" --> mv
    mv --> daily
    pools --> seedgen --> seed
    raw --> stg
    seed --> stg
    seed --> dim
    stg --> mart
    dim --> mart
    stg --> legs
    legs --> roundtrips
    mart --> roundtrips
    ext --> exttable
    ext --> exthourly
    raw --> recompute
    recompute --> reconcile
    daily --> reconcile
    exttable --> reconcile
    exthourly -- "evidence only" --> reconcile
    reconcile --> findings
    raw -- "cross by tx_hash" --> nansen
    nansen --> nansentable
    nansentable --> smartmart
    mart --> smartmart
    raw --> sanity
    mart -- "export" --> fixture
    fixture -- "reference queries" --> golden
    fixture --> agent
    reader -- "read-only, five tables" --> agent
    golden --> runner
    agent --> runner
```

The JSONL landing zone sits between the node and the database on purpose: the backfill
costs about 22,000 provider calls, and with the raw logs on disk ClickHouse can be dropped
and reloaded as often as the schema changes without making another call. Each file is
named after its block range, which makes a repeated delivery rewrite the same file.

## The agent and its evaluation

**What the agent is.** A loop around a language model with three tools: look at the schema,
run one `SELECT`, and submit an answer ([docs/AGENT.md](docs/AGENT.md)). It is asked a
question in plain English, writes SQL for ClickHouse against the five dbt marts, reads what
comes back, and answers with one value, the query that produced it and a sentence of
explanation. The value has to be a cell of what its last queries returned. When it is not, the
answer is kept and marked as ungrounded. When the data cannot answer the question, the right
answer is a refusal that says why.

**What it cannot do.** It cannot write anything, and it cannot read the raw table or anything
else outside the five marts. It makes at most 6 model calls and spends at most 0.25 USD on a
question. It remembers nothing from one question to the next. It has never been run against
the live warehouse: the only real questions so far are two that the owner asked on GitHub's
runner, against the copy of the marts committed under
[`evals/fixture/`](evals/fixture/fingerprint.json), where the smart-money table is empty on
purpose. And it is one model from one provider.

**Which guardrails the database enforces.** The agent connects as a ClickHouse user,
`agent_reader`, defined in [one file](clickhouse/users.d/agent_reader.xml): read-only,
`SELECT` on five tables by name, and three limits it cannot change (10 seconds, 10,000 result
rows and 500 MB of memory for a query). Those hold whatever the code does. The rest is code,
and a bug can weaken it: a guard that accepts one `SELECT` statement and nothing else, at
most 200 rows of a result handed to the model, the cap on model calls, and a dollar budget
checked before every call. On the real server that user is defined and not turned on
([docs/AGENT_ACCESS.md](docs/AGENT_ACCESS.md)). On GitHub's runner it is in force, and 13
tests check there that it refuses what it should.

**How the right answers are computed.** Nobody types an answer and no model produces one.
Each of the 180 cases in [`evals/golden.jsonl`](evals/golden.jsonl) holds a question and a
reference query, and the right answer is whatever that query returns on the fixture
([docs/EVALS.md](docs/EVALS.md)). 120 cases are drawn from twelve templates, 30 are harder
ones written by hand, and 30 have no answer in the data and must be refused. 53 of the cases
are `dev`, the ones that may be looked at to improve the agent. The other 127 are `test`, and
the number that gets reported is theirs.

**What is measured.** Execution accuracy, which is right answers over the cases that have
one. Refusals: how many of the questions with no answer were refused, and how many of the
refusals were due. The hallucination rate: answers given where a refusal was due, plus
answers not grounded in a result. The share of queries that ran. The dollars and the seconds
a question costs. A question that ended because of the API or the budget is an error, counted
apart, and not a wrong answer. Every variant is run three times, because the model does not
answer the same question the same way twice, and a difference smaller than the spread between
runs is reported as no difference.

**The numbers.** Baseline and one change, three runs of the 180 cases each, on 2026-10-12,
with no question ending in an error. The metric was fixed before the change ran
([docs/EVAL_PREREGISTRATION.md](docs/EVAL_PREREGISTRATION.md)): of the 21 held-out questions
that have no answer, how many the agent refuses in at least two of its three runs.

- **Baseline: 17 of 21 = 81.0%**, 95% Wilson interval [60.0%, 92.3%].
- **After the change: 17 of 21 = 81.0%**, the same interval. The change, a paragraph telling
  the agent to refuse as soon as a result shows the data is not there, fixed 1 case and broke
  1 other. By the rule written beforehand that is **no measurable difference**, and the
  baseline stays as it is.
- **Main remaining failure: refusals.** 4 of the 21 are missed by majority with or without
  the change. Counting answers and not cases, after the change 6 of 63 gave a value where a
  refusal was due and 5 of 63 ran out of model calls without answering.

Whether the answer is right, over all cases and the three runs together: 523 of 540 = 96.9%
[94.6%, 98.7%] for the baseline and 524 of 540 = 97.0% [95.0%, 98.9%] after, with intervals
that resample cases. The set is easy for this model: on the `dev` cases it was right in 158
of 159 answers both times, and no `dev` case was wrong in two runs of three
([the analysis](evals/failures/2026-10-12_baseline_dev.md)). A set this easy, with 21
held-out questions of the kind it still gets wrong, cannot tell a gain of two or three cases
from chance. The figures are in
[`evals/results/2026-10-12_baseline_vs_refuse-early.md`](evals/results/2026-10-12_baseline_vs_refuse-early.md),
and what each run cost is in [docs/EVALS.md](docs/EVALS.md#what-a-run-costs-measured).

**A harder set, and a change it could measure.** Golden set v1 is too easy to measure a
change: 98.9% of its answerable cases are right. On
[golden set v2](docs/EVALS.md#golden-set-v2-a-harder-test-the-agent-can-fail), 240 cases
with v1 untouched, the baseline was right on 102 of the 110 held-out questions that have an
answer, by majority of three complete runs
([`evals/results/2026-10-20_baseline_golden_v2_spread.md`](evals/results/2026-10-20_baseline_golden_v2_spread.md)).
Its main failure, found on the design split only, was refusing a pool-day with no row,
where the answer is 0. One paragraph telling it so, measured under a rule written
beforehand, was right on 110 of 110: 8 fixed, none broken, and refusals of the 60 held-out
questions with no answer stayed at 56 of 60
([`evals/results/2026-10-20_zero-day_golden_v2_spread.md`](evals/results/2026-10-20_zero-day_golden_v2_spread.md),
[`evals/results/2026-10-20_baseline_vs_zero-day.md`](evals/results/2026-10-20_baseline_vs_zero-day.md)).
That paragraph writes the dates of this fixture, so it was rewritten to read them from the
data and proposed as the default, under a fifth entry written before its runs. By majority
of three runs it needed at least 109 of the 110 right, at least 55 of the 60 refused and at
most 2 refused with an answer. A first set of runs hit the model account's usage limit and decided nothing; three
complete runs replaced them (39422763149 and 39422770533 and 39422777052), each asking 240 of
240 with no error. They got 110 of 110 right and refused none with an answer, but refused only 54 of the 60:
one short of the threshold. **By the rule it is worse on refusals, and it is not the
default**: the agent keeps the prompt it had before
([docs/EVALS.md](docs/EVALS.md#the-zero-day-rule-as-the-default-not-adopted-its-refusals-fell-short)).
The gap is within what identical runs differ by, but the rule was fixed first and is kept.
The regression check on v1 passed with 30 of 30 in both pull requests that tried it.

**Cost.** What a question costs and how long it takes, from
[`evals/results/2026-10-13_cost.md`](evals/results/2026-10-13_cost.md), which names the
results file of every run behind each row. The first three rows are the 127 held-out
questions, three runs each, with `claude-haiku-5-5`.

| | USD per question (range of the runs) | USD per correct answer | Seconds per question | Right answers |
|---|---|---|---|---|
| Baseline | 0.00171 (0.00168 to 0.00173) | 0.00178 | 5.66 | 365 of 381 |
| With the refusal paragraph | 0.00177 (0.00176 to 0.00178) | 0.00184 | 5.65 | 366 of 381 |
| With prompt caching | 0.00110 (0.00109 to 0.00110) | 0.00116 | 5.89 | 361 of 381 |
| `claude-sonnet-5-5`, one run on the `dev` questions | 0.02540 | 0.02540 | 5.59 | 53 of 53 |
| The same model through a gateway, one run on `dev`, **incomplete** | 0.01897 | 0.01940 | 15.32 | 44 of 45 |

- **Prompt caching was cheaper in every run and is not adopted.** The rule was written
  first: a saving is claimed only if every cached run is cheaper than every baseline run and
  the answers hold up. The first part held. The second did not: by majority of the runs the
  agent refused 15 of the 21 held-out questions with no answer, where the rule asked for at
  least 16 and the baseline had 17. The text the model receives is the same with and without
  caching, so this may be chance, but the rule does not let me pick the reading I prefer.
  Caching stays off, and no cost reduction is claimed.
- **The last row is one run, on the questions the agent was designed on. It is not a
  measurement of that model.** On those same `dev` questions the baseline costs 0.00173 USD a
  question and was right in 158 of 159 answers over three runs. The larger model was right
  in all 53 and cost about fifteen times as much.
- **The run through a cheaper gateway is incomplete, and nothing is claimed from it.** The
  same agent was sent to the same model through CheaperInference, a gateway that lists it
  at a lower price. 8 of the 53 questions ended in an error, so the rule written beforehand
  says: incomplete, no claim. The cause is a real incompatibility and not bad luck. The
  agent sends the model's previous turn back as it came, with its signed reasoning block,
  which the direct API requires; the gateway's documentation lists that among the things it
  does not support, and when a later call landed where the signature was not accepted, the
  question died. The last row is the 45 questions that finished, and the gateway billed
  0.965549 USD for the whole run, the failed questions included. It was not retried and not
  worked around: a workaround would change what the model is sent, and a retry is not
  guaranteed to end differently.
- **Sending only the hard questions to the larger model, simulated.** Nothing was run for
  this: it replays the answers already stored, one baseline run at a time against that one
  run. A cascade that asks the larger model only when the small one ends without an answer
  or with an answer not grounded in a result would have been right on 53 of 53 at 0.00214 to
  0.00295 USD a question. A router that knew beforehand which model would be right, which no
  real router does, comes to 0.00172 to 0.00224 USD. On a set this easy there is almost
  nothing for the larger model to fix.

**Not tied to this domain.** `src/agent/` and `src/evalkit/` name no table, no column and no
token of this warehouse, and two tests keep it that way. To point them at another warehouse
you would replace what is under `evals/`: [`warehouse.yml`](evals/warehouse.yml) (the
database, the tables, the limits), the fixture and its `fixture.yml`, the templates and the
hand-written cases, and the examples in the judge's rubric. You would also grant the
read-only user its tables in `agent_reader.xml`. `make golden` then computes the answers
again. What stays tied is the SQL dialect: the guard and the prompt are written for
ClickHouse.

**What is not done.**

- **The judge is not calibrated.** A model that reads the agent's explanations and says
  whether they are faithful to the query is written
  ([`src/evalkit/judge.py`](src/evalkit/judge.py)), and so is the code that builds a sheet for
  a person to label. No person has labelled the sheet: the labels in it were written by a
  model, to test the pipeline, and agreement with them is not a calibration. The judge has
  run twice on that sheet and both times called every error planted by code unfaithful; the
  second time, shown every query of the question, it also stopped flagging explanations
  that were true ([the report](evals/calibration/2026-10-13_agree_model-labels.md)). No verdict of the judge
  is used in any figure.
- **The regression check on pull requests is new and coarse.** A pull request that touches
  the agent or the evaluation asks it 30 fixed questions once, after the owner's approval
  ([docs/EVALS.md](docs/EVALS.md#the-regression-check-on-pull-requests)). It fails on an
  agent that broke, not on one that got slightly worse: identical runs already differ by a
  couple of those questions, and the limit is set from that.
- **No other model or provider has been compared.** Every figure is `claude-haiku-5-5`, except
  one run of `claude-sonnet-5-5` on the `dev` questions, which is one run and not a comparison.
  A second provider was tried for that same model and its one run did not complete.

**Questions about the documentation.** A variant can give the agent `search_docs`, a BM25 search over this README, DECISIONS and `docs/`, and over the dbt column descriptions only when it asks for the source `dbt`; on 44 model-labelled questions the right section is in the first five results for 27 of 29 `test` cases, and the 12 model-labelled questions answered only by the dbt descriptions find their chunk first ([`evals/results/2026-10-20_retrieval_sources.md`](evals/results/2026-10-20_retrieval_sources.md), [docs/EVALS.md](docs/EVALS.md#retrieval-over-the-documentation), [decision 27](DECISIONS.md#27-questions-about-what-the-data-means-are-answered-from-the-documentation-by-search-and-with-citations)). The dbt descriptions were first added to the same index and cost the old questions ([`evals/results/2026-10-20_retrieval_dbt.md`](evals/results/2026-10-20_retrieval_dbt.md)), so they have one of their own. In one run of the agent with the search, made before the dbt source existed, 19 of 29 `test` answers had every key fact and 24 of 27 were judged supported by what they cite. The labels were written by a model and the judge is not calibrated against a person.

## How to run it

### The demo: Docker only, no API key

```
make demo
```

Runs the whole pipeline on the 242 real Swap logs committed as test fixtures, inside a
throw-away ClickHouse: land, create the materialized view, load and verify, reload twice,
`dbt build` (seed, models and every dbt test), internal reconciliation. About a minute once the images are
pulled. It removes its containers, network and volumes when it ends, and returns a
non-zero exit code if any step does not hold.

### The full path

Requirements: Docker with the compose plugin, [uv](https://docs.astral.sh/uv/), `make`.
uv downloads Python 3.12 by itself.

| Step | Command | Needs an API key? |
|---|---|---|
| Secrets files, outside the repo (names in `.env.example`) | by hand | |
| Start ClickHouse | `make up` | no |
| Check pool addresses on chain | `scripts/verify_pools.py` | **Alchemy** |
| Backfill Swap logs to the landing zone | `PYTHONPATH=src uv run python -m univ3_indexer.cli --days 30` | **Alchemy** |
| Load the landing zone, idempotent, self-verifying | `make load` | no |
| Create and backfill the materialized view, once | `make mv-setup` | no |
| Sanity queries, report in `reports/sanity.md` | `make sanity` | no |
| dbt: seed, staging, marts, tests | `make dbt-build` | no |
| Show that every dbt test can fail (breaks data in throw-away databases) | `make dbt-prove` | no |
| Daily volume from the external source | `make fetch-external` | no (public API) |
| Hourly candles, to see in which hours a day differs (optional) | `make fetch-external-hourly` | no (public API) |
| Reconcile, reports in `reports/` | `make reconcile` | no |
| Smart-money trades, 1 credit per page, cached outside the repo (optional) | `PYTHONPATH=src uv run python -m univ3_indexer.nansen --fetch-tgm USDC --from … --to …` | **Nansen** |
| Cross them with `raw_swaps`, store the aggregate (optional) | `PYTHONPATH=src uv run python -m univ3_indexer.nansen --daily USDC --from … --to …` | no |
| The agent as an HTTP service, `POST /ask`, a trace per question under the data directory ([docs/AGENT.md](docs/AGENT.md#serving-it-over-http-with-a-trace-per-question)) | `PYTHONPATH=src uv run --group agent uvicorn agent.service:app_from_env --factory --host 127.0.0.1 --port 8000` | **Anthropic** |
| Tests and lint | `make test`, `make lint` | no |
| The checks run after every pull request (lint, tests, `make load-verify`, `make sanity`, `make reconcile`), each judged by its own exit code, then a summary | `/verify` in Claude Code ([.claude/commands/verify.md](.claude/commands/verify.md)) | no |
| The evaluation as [docs/EVALS.md](docs/EVALS.md) runs it: `make eval-ci`, then it stops for the owner to start the paid runs; with their ids, fetch, `evalkit.runs` and `evalkit.compare` against the latest baseline, and a summary citing `evals/results/` | `/eval` in Claude Code ([.claude/commands/eval.md](.claude/commands/eval.md)) | no (the runs it waits for: **Anthropic**, on GitHub) |
| One entry in "Agent corrections" of [DECISIONS.md](DECISIONS.md#agent-corrections), in the format of the others, every fact in it checked | `/log-correction` in Claude Code ([.claude/commands/log-correction.md](.claude/commands/log-correction.md)) | no |

`make reconcile` compares only days that are complete on our side and closed on the
source's, and flags a pool-day beyond 1% **and** 1,000 USD; both thresholds and the day rule
are parameters (`RECONCILE_THRESHOLD`, `RECONCILE_ABS_THRESHOLD`, `RECONCILE_DAYS=all`). Its
exit code reflects the internal check only. `make load` reads the landing zone from the same
data directory the backfill writes to; when the two run as different users, pass
`LANDING=/path/to/landing`. Without a Nansen key nothing breaks: the aggregate table is
created empty and its mart builds with no rows.

`make test` needs neither the network nor a key. Tests that need ClickHouse skip with an
explicit reason when the server is not reachable.

ClickHouse listens on `127.0.0.1` only (8123 HTTP, 9000 native). `make ch-client` opens a
SQL shell; `make down` stops the server and keeps the data in a named volume.

### Claude Code: two agents and a commit hook

- [`pr-reviewer`](.claude/agents/pr-reviewer.md) reviews a pull request against the rules of
  [AGENTS.md](AGENTS.md) and every entry of "Agent corrections", and reports findings. It has
  no Edit or Write tool; it does have Bash, so that it stays read-only there is its
  instruction, not a barrier.
- [`eval-analyst`](.claude/agents/eval-analyst.md) reads `evals/results/`, compares variants
  with `evalkit` and drafts conclusions that name the file of every number. It starts no
  paid run without the owner's approval; that too is its instruction, not a barrier.
- [`.claude/settings.json`](.claude/settings.json) has a `PreToolUse` hook on Bash: a
  `git commit` runs `make lint` and `make test` first, and is blocked unless both exit 0.
  It holds only for Claude Code sessions in this repository, not for Codex, OpenCode or a
  person at a terminal, and it checks the working tree, not only what is staged.

### Orchestration (Airflow)

`univ3_daily` is a daily Airflow 3 DAG (LocalExecutor) that runs `fetch_day` (the swaps of one
UTC day, `cli --date`), `load_swaps`, `check_day` (stops the run when the day it loaded looks
cut short, `day_check --date`), `dbt_run`, `dbt_test`, `reconcile` and `record_run`, each a
command that can also be run by hand. A run that finishes leaves
`<data dir>/status/univ3_daily.json` (the day, when it finished, the swaps of that day per pool,
the pool-days the reconciliation compared and flagged) and appends the same object as a line
to `<data dir>/status/univ3_daily.jsonl`; the data directory is the one `config.data_dir()`
resolves, outside the working copy. It is opt-in: `make airflow-up` starts it next to ClickHouse from
`docker-compose.airflow.yml`, `make airflow-down` stops it. It is not in the main
dependencies. `airflow/README.md` has the steps and explains DAG, operator, scheduler,
executor, `ds`, retries, catchup and backfill.

### Backfill

```
PYTHONPATH=src uv run python -m univ3_indexer.cli --days 30 --dry-run    # the plan, nothing fetched
tmux new-session -d -s backfill \
  'PYTHONPATH=src .venv/bin/python -m univ3_indexer.cli --days 30 --rps 5 \
     --log-file /var/lib/univ3-indexer/backfill.log'
tail -f /var/lib/univ3-indexer/backfill.log
```

The provider's free tier accepts `eth_getLogs` over at most 10 blocks: 21,600 calls for 30
days, about 72 minutes at 5 calls per second. Data and checkpoint live outside the repo
(`/var/lib/univ3-indexer` as root, `~/.local/share/univ3-indexer` otherwise, or
`UNIV3_DATA_DIR`). Stop it with Ctrl-C; run the same command to resume: the block window
is fixed in `plan.json` on the first run, and the checkpoint only ever points at files that
are completely on disk. Exit codes: `0` done, `2` arguments, `3` the provider rejected the
request (not retried), `4` network, `5` too many retries (aborted to protect the quota),
`130` interrupted.

## Design decisions

One or two sentences each; the reasoning is in [DECISIONS.md](DECISIONS.md).

| Decision | In short | Measured |
|---|---|---|
| Local Docker, not ClickHouse Cloud [#1](DECISIONS.md#1-local-docker-instead-of-the-clickhouse-cloud-trial) | To watch the real MergeTree engine; one command to reproduce. | |
| RPC as the source, another source only to check [#2](DECISIONS.md#2-rpc-as-the-raw-source-the-subgraph-only-as-an-external-check) | Reconciling against what you ingested from proves nothing. | 10-block limit on `eth_getLogs`: 11 blocks is an HTTP 400, [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md) |
| Plain JSON-RPC, no web3.py [#3](DECISIONS.md#3-plain-json-rpc-over-requests-not-web3py) | Two methods; chunking, retries and signed int256 decoding under my control. | Decoding checked against protocol invariants on real logs |
| Two secrets files [#4](DECISIONS.md#4-two-secrets-files-split-by-who-is-allowed-to-read-them) | Unattended processes get database access without being able to read the API keys. | |
| Pinned ClickHouse 26.3 LTS, Python 3.12 [#5](DECISIONS.md#5-pinned-versions-clickhouse-263-lts-and-python-312) | Same behaviour next month. | |
| Hard 3 GiB memory limit, no swap [#6](DECISIONS.md#6-a-hard-3-gib-memory-limit-with-no-swap-and-what-clickhouse-does-with-it) | A database that swaps gets slow in a way that is hard to attribute. | ClickHouse derives 2.70 GiB from the cgroup |
| `dbt-adapters==1.24.5` [#7](DECISIONS.md#7-dbt-adapters-must-be-pinned-to-1245-when-dbt-is-added) | The only version dbt-core 1.12 and dbt-clickhouse 1.10.3 both accept. | |
| Pool addresses verified on chain [#8](DECISIONS.md#8-pool-addresses-come-from-orwee-and-are-trusted-only-after-on-chain-checks), fourth pool derived from the factory [#9](DECISIONS.md#9-a-fourth-pool-derived-from-the-factory-instead-of-typed) | An address is trusted after `factory()` and `getPool()` agree, never typed from memory. | 4 of 4 pools valid |
| MergeTree; deduplication belongs to the load [#10](DECISIONS.md#10-engine-mergetree-with-deduplication-left-to-the-load) | Not for the cost of `FINAL`: with the real key it kept pruning intact. Because every reader would have to remember it, and because the materialized view counts a redelivered row twice whatever the engine, so the load has to be idempotent anyway. | Unmerged and without `FINAL`, a Replacing table read a total 10.0% high and one pool-day 28,179 swaps instead of 23,961; `FINAL` read the same rows either way and cost 116 ms against 45 unmerged, 51 against 39 merged. Accepted cost: a duplicate in a MergeTree stays (988,485 rows before and after the merge). [docs/SCHEMA_EXPERIMENTS.md](docs/SCHEMA_EXPERIMENTS.md) |
| `ORDER BY (pool_address, block_timestamp, block_number, log_index)` [#11](DECISIONS.md#11-order-by-pool_address-block_timestamp-block_number-log_index-primary-key-on-the-first-two) | Chosen for filtered queries; the whole-table aggregate is a full scan with any key. | One pool, one day: 32,768 rows read against 634,211 with a key that lacks the time |
| Monthly partitions [#12](DECISIONS.md#12-partition-by-month-for-management-and-not-for-speed) | A management unit, not a speed feature. | No read changed with or without it |
| Int256 / UInt256 / UInt128, hashes in binary [#13](DECISIONS.md#13-types-lossless-integers-and-hashes-and-addresses-in-binary) | Lossless, and the largest column halved. | A real 1,136 WETH swap needs 70 bits; binary hashes made the table 30% smaller (84.8 bytes per row) |
| Only whole, closed days are compared [#15](DECISIONS.md#15-the-external-comparison-only-looks-at-days-that-are-whole-on-both-sides) | A difference that disappears by waiting a day says nothing about either source. | A candle compared while open read -2.14%; closed, -0.55% |
| Flagged means beyond 1% and beyond 1,000 USD [#16](DECISIONS.md#16-a-pool-day-is-flagged-beyond-1-and-beyond-1000-usd) | In a thin pool a percentage alone does not discriminate. | One 617 USD swap is 44% of a day; on the day it was decided, 12 of the 24 pool-days beyond 1% added up to 2,098 USD (today 18 of 35, 3,682 USD) |
| GeckoTerminal, not the subgraph, as the external check [#17](DECISIONS.md#17-the-external-check-is-geckoterminal-not-the-subgraph) | A source anyone can query without a key; it publishes no methodology. | |
| Nothing denormalised into the raw table [#14](DECISIONS.md#14-nothing-from-poolsyml-is-denormalised-into-the-raw-table) | `pools.yml` stays the single source; the daily mart denormalises on purpose, as the counter-example. | |

Two more things that were measured and are worth reading:
[docs/MATERIALIZED_VIEW.md](docs/MATERIALIZED_VIEW.md) (a view created over 863,587
existing rows had an empty target; 17,600 later rows reached it through the trigger alone)
and [docs/QUERY_PERFORMANCE.md](docs/QUERY_PERFORMANCE.md) (the same 50,000 rows in one
insert took 0.14 s and in a thousand inserts 74.6 s, with 491 merges rewriting the data 92
times).

## History

> Built over one weekend (18–21 September 2026) as a hands-on way to learn
> ClickHouse, and extended in the following week (see [CHANGELOG](CHANGELOG.md)).
> It is tested and reconciled, but it has never run in production and it may
> contain mistakes. Issues and corrections are welcome.

Every design choice is in [DECISIONS.md](DECISIONS.md) with the number that was measured for
it, and what went wrong is kept where it happened instead of being cleaned up: the double count
in [docs/MATERIALIZED_VIEW.md](docs/MATERIALIZED_VIEW.md), the measurements spoiled by a cache
in [docs/SCHEMA_EXPERIMENTS.md](docs/SCHEMA_EXPERIMENTS.md), and a dated list of every
correction in [Agent corrections](DECISIONS.md#agent-corrections). Figures at the top are of
2026-09-25; some documents were measured on earlier states of the same table (863,587, 881,187,
898,404 and 1,110,676 rows) and say which. What changed and when is in
[CHANGELOG.md](CHANGELOG.md); the second week added [round trips](docs/ROUND_TRIPS.md), [the
gap between two fee tiers](docs/CROSS_POOL.md) and the receipts of the largest open case.

## How this was built

A written brief with explicit non-goals, options measured before choosing, the decision
written down, implementation by agents, verification, and a human merge. One branch and one
pull request per block of work.

```mermaid
flowchart LR
    brief["Brief<br/>goals and non-goals"]
    measure["Options measured<br/>docs/SCHEMA_EXPERIMENTS.md"]
    decide["Decision written<br/>DECISIONS.md"]
    build["Claude Code agents<br/>unattended, 1 branch + 1 PR per block"]
    verify["Verification<br/>tests, lint, make demo, adversarial review"]
    merge["Owner merges the PR"]
    record["Corrections recorded<br/>DECISIONS.md"]

    brief --> measure --> decide --> build --> verify --> merge
    verify -- "something is wrong" --> record --> build
```

**Rigour.** A decision is only written down once a number from this repository supports it, and
when a measurement later contradicted one, the entry was corrected in place and the retraction
kept (entry 10 is the clearest case). Tests are held to the same standard: `make dbt-prove`
breaks the data on purpose in throw-away databases and fails unless each of the 29 dbt tests
fails at least once, because about 30 of the previous 55 could not fail at all on ClickHouse.
`make demo` runs the whole pipeline from a clean clone with no API key. An independent review
pass, given only the repository and no history, found 14 objective errors and 10 claims the
repo did not support; all of them are fixed and listed. The central hypothesis was
[pre-registered](docs/H2_PREREGISTRATION.md) before the hold-out data was fetched, then
evaluated out of sample and against a placebo. The result weakened it on one criterion and
is reported as it came out. What is not explained is labelled UNEXPLAINED.

**Systems.** The rules for agents are in [AGENTS.md](AGENTS.md), which ends with a table
saying, rule by rule, whether a barrier backs it. Three things are worth saying plainly, as
they stand on 2026-10-11:

- **Which user.** The sessions that built the agent and its evaluation ran as root on the
  owner's server, and ran the tests, the linter and git as a separate system user. That user
  cannot read the owner's secrets directory and is not in the `docker` group. Root can do
  both. So for those sessions "no Docker" and "no secrets file" were rules that were
  followed, not barriers.
- **What the credential can do.** Pushes and pull requests go through the GitHub login of
  `orwee`, the account that owns the repository. A ruleset on `main` requires a pull request
  and refuses a force-push, for everyone. It asks for no approving review, so this credential
  could merge its own pull request. The `agent-eval` environment asks for an approval before
  a job gets the model key, and its one reviewer is that same account, so this credential
  could approve its own run. The rule is that it does neither, and nothing but the rule stops
  it. GitHub's record cannot tell an agent session from the owner.
- **Where the model key lives.** Not on the server. It is a secret of the `agent-eval`
  environment on GitHub, given to one step of each workflow that needs it, on `main` only,
  after an approval. No model is called from the server.

**Numbers of the process.** 60 pull requests merged on 2026-10-11, counted with
`gh pr list --state merged`; the rule for agents is never to merge, and the owner merges from
the web. 975 Python tests, 13 of which need the read-only user and so run only in CI, and
29 dbt tests, each of the latter demonstrated capable of failing. 33,256 provider calls for the whole backfill (10 blocks per call is the free tier's
limit). 10 Nansen credits spent of 100, with a hard budget check before every call and no
retries.

> Drafted with AI assistance from the measurements in this repo and checked by an independent review pass. Design decisions were proposed with AI assistance, tested by measurement and approved by Roberto. Where an agent got something wrong it is in
> [Agent corrections](DECISIONS.md#agent-corrections); where the owner did, in
> [Owner mistakes](DECISIONS.md#owner-mistakes).

## Reconciliation findings

Three runs, each kept as a snapshot:

| Run | Swaps | Pool-days compared | Flagged | Used for |
|---|---|---|---|---|
| [2026-09-20](docs/evidence/2026-09-20/reconciliation.md) | 898,404 | 120 | 12 | every finding below, whose text quotes this run |
| [2026-09-21](docs/evidence/2026-09-21/README.md) | 1,110,676 | 163 | 17 | the out-of-sample test of finding 7 |
| [2026-09-25](docs/evidence/2026-09-25/README.md) | 1,240,618 | 183 | 18 | the current state; none of the pool-days compared before changed |

Each finding was made on the run of 2026-09-20 (898,404 swaps, 128 pool-days on both sides,
120 compared) and quotes it, so that the number in the text is the number that produced the
conclusion; where a later run changes the picture, the finding says so, dated. The full text, each figure linked to the evidence
behind it, is [docs/RECONCILIATION_FINDINGS.md](docs/RECONCILIATION_FINDINGS.md).

| # | Finding | State |
|---|---|---|
| [1](docs/RECONCILIATION_FINDINGS.md#1-the-pipeline-agrees-with-itself-exactly--explained) | `raw_swaps` and the materialized view agree exactly: 0 differences on the 128 pool-days of that run, and on the 188 of the current one | EXPLAINED |
| [2](docs/RECONCILIATION_FINDINGS.md#2-partial-days-and-open-candles--explained) | Partial days (-22% to -35% on 2026-08-20) and a candle compared while still open (-2.14%, then -0.55%). Only whole, closed days are compared, and the excluded ones are listed with their reason | EXPLAINED |
| [3](docs/RECONCILIATION_FINDINGS.md#3-the-day-boundary-is-not-the-cause--explained-a-negative-result) | The day boundary is not the cause: the distance is smallest at a shift of 0 h in all four pools; one hour either way gives 1.8% to 13% in three of them | EXPLAINED |
| [4](docs/RECONCILIATION_FINDINGS.md#4-which-leg-is-valued-does-not-matter-in-the-liquid-pools--explained) | Which leg is valued changes the liquid pools by -0.004% and +0.02%. It does not test whether USDC was worth 1 USD | EXPLAINED |
| [5](docs/RECONCILIATION_FINDINGS.md#5-in-the-liquid-pools-the-30-day-totals-agree-and-the-daily-noise-is-centred--explained) | Liquid pools: 30-day totals at +0.10% and +0.24%; daily noise 15 up / 15 down in one, 19 / 11 in the other | EXPLAINED |
| [6](docs/RECONCILIATION_FINDINGS.md#6-2026-08-27-two-pools-of-the-same-pair-off-in-opposite-directions--partly-explained) | 2026-08-27: the two USDC/WETH pools at -1.65% and +1.35%, the pair at +0.16%. Not a misattribution: the two differences sit in different hours, and one of them is unexplained | PARTLY EXPLAINED |
| [7](docs/RECONCILIATION_FINDINGS.md#7-round-trips-inside-one-block-valued-differently--partly-explained) | Same-block round trips valued differently: brings 6 of 10 hold-out days beyond 1% inside, but its pre-registered correlation falls from +0.72 to +0.05; a placebo brings 0 of 24; the largest gap is not explained by it | PARTLY EXPLAINED |
| [8](docs/RECONCILIATION_FINDINGS.md#8-2026-08-29-three-pools-high-on-a-quiet-saturday--partly-explained) | 2026-08-29: three pools high on a quiet Saturday. Not one effect: one pool is covered by finding 7, one is 18 USD, one stays at +1.44% | PARTLY EXPLAINED |
| [9](docs/RECONCILIATION_FINDINGS.md#9-days-on-which-the-source-reports-more-than-the-chain--partly-explained) | Days on which the source reports more than the chain (-2.04%, -1.27%): +0.02% and -0.02% under the valuation reading, 85% of each in one hour. The source publishes no methodology | PARTLY EXPLAINED |
| [10](docs/RECONCILIATION_FINDINGS.md#10-in-thin-pools-a-percentage-alone-does-not-discriminate--explained) | In thin pools a percentage does not discriminate: one 617 USD swap is 44% of a day. Flagging needs 1% and 1,000 USD | EXPLAINED |

Still open: eight pool-days (four found in sample, four in the hold-out), most of them
located to one to three hours, listed at the end of the draft.

## Limitations

- **One protocol, one chain.** Uniswap v3 on Ethereum mainnet, four pools.
- **No reorg handling, by staying out of their reach.** A backfill ends at the block the
  node reports as finalised (`eth_getBlockByNumber("finalized")`); if the provider does not
  know that tag it falls back to 64 blocks behind the tip and says in the log and in
  `plan.json` that the window is not finalised. It never revisits a block. The data loaded
  before 2026-09-21 was fetched with the 64-block rule; on that day
  `scripts/verify_landing_is_canonical.py` compared the block hash kept in the landing zone
  with the chain for 680 blocks (the end of every file and the last 100 blocks of every
  window) and all of them matched. `raw_swaps` has no `block_hash` and no
  `tx_index`; the landing zone keeps the whole raw log, so both can be recovered without
  calling the provider again.
- **No `tx.from` in `raw_swaps`.** A Swap log carries `sender` and `recipient`, which are mostly
  routers. The account that signed was read only for the 820 transactions of the largest open
  case, from receipts kept outside the repository
  ([findings](docs/RECONCILIATION_FINDINGS.md#what-is-still-open)), and Nansen classifies it
  for the transactions it returns ([docs/NANSEN.md](docs/NANSEN.md)).
- **A stablecoin is taken at exactly 1 USD**, and a pool without one gets `volume_usd = NULL`.
  Nothing in the pipeline checks the first assumption, although the external source's
  `close_usd` for USDC/WETH 0.01% is a USDC price and is stored (0.9990 to 1.0008 over the
  window): it is never read.
- **One external source, with no published methodology.** Finding 7 is a reading that fits the
  numbers, not a fact about GeckoTerminal.
- **Batch backfill.** No continuous ingestion. The daily Airflow DAG has not been run on a
  server yet (see Orchestration); the `make` targets are what it calls. Its only alert is a
  comment on an issue when a task fails its last try, and that has not been sent yet either.
- **"`onchain` is read-only for agents" is a rule without a barrier on the real server**: its
  one ClickHouse user can drop anything. A read-only user limited to the five marts is
  defined, and it is what the agent connects as on GitHub's runner. The real server has not
  turned it on.
- **The agent is measured on a copy, with one model.** 180 cases on a committed copy of the
  marts, one model, three runs of each variant. The smart-money table is empty in that copy,
  so nothing about smart money is measured except that the agent refuses. The explanations
  the agent writes are not graded: the judge that would do it is not calibrated.
- **Weekend scale.** 1,240,618 rows. What [DECISIONS.md](DECISIONS.md) and
  [docs/QUERY_PERFORMANCE.md](docs/QUERY_PERFORMANCE.md) conclude about `ORDER BY`,
  partitions, projections and indexes was measured at 863,587 to 1,110,676 rows, before the
  last five days were added.
- **Nansen on the free tier.** Labels for the main counterparties exist only as a design.

## What I would build next

This is a batch pipeline on one chain, at weekend scale. What it is missing, in the order I
would build it.

**Status on 2026-10-11:** two of the first nine are partly built, and the other seven are
not started. CI exists: a workflow runs lint, the tests, `make demo` and the read-only user's
tests on every pull request (item 7; there is still no orchestrator). The read-only user is
defined and is in force in CI and in the demo, not in the real server (item 8). The second
week went into depth on the data: more days up to the finalized block, round trips
([docs/ROUND_TRIPS.md](docs/ROUND_TRIPS.md)), the gap between two fee tiers
([docs/CROSS_POOL.md](docs/CROSS_POOL.md)) and the receipts of the largest open case
([CHANGELOG.md](CHANGELOG.md)). The weeks after it went into the agent and its evaluation,
described above, and items 10 to 12 are what those are missing.

1. **Streaming ingestion.** A tailing ingester at the finalized head
   ([`safe_head`](src/univ3_indexer/cli.py) already resolves it) writing to Kafka or
   Redpanda, consumed by ClickHouse through the Kafka engine and a materialized view, with
   the raw landing kept in object storage for replay. The natural key
   `(block_number, log_index)` already makes a reload idempotent, so a replay is safe.
2. **Reorgs at the tip.** Keep `block_hash` in the raw table (the landing zone already
   carries it, which is how the 680 landed hashes were checked against the chain), hold
   unfinalized blocks in a provisional zone, and rewrite a block range when a parent hash
   stops matching.
3. **Multi-chain and more protocols.** `chain` first in the sorting key, and a decoder
   registry keyed by event signature instead of the single `Swap` decoder in
   [`swap.py`](src/univ3_indexer/swap.py).
4. **Postgres as the system of record** for pools, tokens and labels, served to ClickHouse
   through a dictionary with a PostgreSQL source, replacing the hand-kept
   [`pools.yml`](pools.yml) and its generated seed.
5. **Labels.** Counterparty labels from the Nansen API behind a dictionary, refreshed in
   batches ([docs/NANSEN.md](docs/NANSEN.md) has the design and the credit arithmetic), and
   the point-in-time question stated explicitly: a label is current, a swap is historical,
   and joining them silently answers "who is this wallet today", not "what was it then".
6. **Data quality as a running service.** The reconciliation scheduled daily instead of run
   by hand, freshness and volume checks against their own history rather than fixed
   thresholds, alerting on the result, and a second external source with per-swap rows to
   close the [open findings](docs/RECONCILIATION_FINDINGS.md#what-is-still-open).
7. **Orchestration.** Done in part: a daily Airflow DAG, `univ3_daily`, runs fetch, load,
   a check of the day, dbt and reconciliation in order and records each run, with retries and a backfill by date
   ([airflow/README.md](airflow/README.md), [decision 25](DECISIONS.md)). What is missing is
   an orchestrator that knows the data (asset checks, freshness: Dagster or Airflow assets).
   A task that fails its last try posts a comment on the issue "Pipeline alerts"
   ([airflow/README.md](airflow/README.md#know-before-you-run-it)). CI runs lint, the tests, `make demo` and the read-only user's tests on
   every pull request ([tests.yml](.github/workflows/tests.yml)).
8. **Access.** Turn the read-only user on in the real server. It is defined, tested in CI
   and used by the agent there ([docs/AGENT_ACCESS.md](docs/AGENT_ACCESS.md)); the real
   server still has one user, and it can drop anything.
9. **Scale.** Redo the measurements at production size, where the answers may change, and
   move cold partitions to object storage with a TTL.
10. **Calibrate the judge.** Label the sheet, run the judge on the same rows, and use its
    verdicts only if its agreement with a person is good enough to state as a number.
11. **A regression check for the agent.** The `dev` cases on every pull request that touches
    the agent or the cases, within a budget, failing when accuracy drops by more than the
    spread between runs.
12. **More than one model.** The same cases on a second model and on a second provider. A
    variant can already name a model; nothing has been compared.

**What I would do first at production scale:** streaming ingestion, because a daily batch
cannot answer "what happened in the last five minutes"; reorg handling, because streaming at
the tip without it silently serves wrong numbers; and multi-chain, because the sorting key is
the one decision that is expensive to change once the table is large.

## Where things are

| Path | What |
|---|---|
| [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) | Ten minutes: what to open, in what order, and the question each piece answers |
| [DECISIONS.md](DECISIONS.md) | Why things are the way they are, and what each choice cost |
| [pools.yml](pools.yml) | The only source of pool addresses, each verified on chain |
| [sql/](sql/001_raw_swaps.sql) | Plain SQL: tables, the materialized view, sanity, reconciliation, examples |
| [dbt/](dbt/dbt_project.yml) | Seed, `stg_swaps`, `dim_pools`, `fct_pool_daily`, `fct_pool_daily_smart_money`, tests |
| [docs/RECONCILIATION_FINDINGS.md](docs/RECONCILIATION_FINDINGS.md) | The ten findings of the reconciliation, each marked explained, partly explained or unexplained |
| [docs/evidence/2026-09-20/](docs/evidence/2026-09-20/reconciliation_evidence.md) | Snapshot of one run: report, evidence (12 sections of numbers) and the per-day CSV |
| [docs/H2_PREREGISTRATION.md](docs/H2_PREREGISTRATION.md) | What was going to be tested out of sample, committed before the data was fetched |
| [docs/evidence/2026-09-21/](docs/evidence/2026-09-21/README.md) | Snapshot of the run with ten more days: the out-of-sample test and placebo, and the reconciliation over 43 days |
| [docs/evidence/2026-09-25/](docs/evidence/2026-09-25/README.md) | Snapshot of the run with five more days, up to the finalized block: reconciliation over 48 days, the analysis report, the receipts of the largest open case |
| [docs/ROUND_TRIPS.md](docs/ROUND_TRIPS.md) | How much of the volume is swaps undone in the same block by the same sender, and how much that depends on the definition |
| [docs/CROSS_POOL.md](docs/CROSS_POOL.md) | The price gap between the two USDC/WETH fee tiers, with ASOF JOIN: how wide, how long, who crosses first, and what ClickHouse reads |
| [docs/AGENT.md](docs/AGENT.md) | The agent: its loop, its three tools, its limits and the ways a question can end |
| [docs/EVALS.md](docs/EVALS.md) | The evaluation: how the right answers are computed, the metrics, variants, the judge |
| [evals/](evals/golden.jsonl) | The 180 cases, the copy of the marts they are computed on, the variants and the results |
| [docs/AGENT_ACCESS.md](docs/AGENT_ACCESS.md) | The read-only user: what it can read, and where it is in force |
| [CHANGELOG.md](CHANGELOG.md) | What changed, by date |
| [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md) | The provider's limits and the size of the data, measured |
| [docs/SCHEMA_EXPERIMENTS.md](docs/SCHEMA_EXPERIMENTS.md) | Candidate schemas measured on the real data, before the decision |
| [docs/MATERIALIZED_VIEW.md](docs/MATERIALIZED_VIEW.md) | A materialized view is an insert trigger: procedure and observations |
| [docs/EXTERNAL_SOURCE.md](docs/EXTERNAL_SOURCE.md) | The external source: documented, observed, unknown |
| [docs/NANSEN.md](docs/NANSEN.md) | What Nansen adds to a Swap log (the signer and its classification), what runs on the free tier with the credits spent, and the production design that was not run |
| [docs/QUERY_PERFORMANCE.md](docs/QUERY_PERFORMANCE.md) | Projection, bloom filter, one insert against a thousand |

## About the author

Roberto Fajardo Duro, data engineer based in Madrid, statistician by training. Data scientist
at a Spanish bank, validating credit risk models. Co-founder of Orwee, a DeFi analytics
platform covering liquidity pools, positions and opportunities across chains, where he built
the data pipelines and is now a technical adviser. Previously a data analyst at a crypto fund
investing in DeFi.

Why this repository: preparing for a Senior Data Engineer role on an on-chain analytics team
whose stack is ClickHouse, dbt, Python and Postgres. He had not run ClickHouse in production,
and building something real against live chain data was the way to close that gap.

[robertofajardoduro.com](https://robertofajardoduro.com) · [github.com/robertofd31](https://github.com/robertofd31)

## License

[MIT](LICENSE).
