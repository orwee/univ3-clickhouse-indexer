# Roadmap

The tasks of the project, highest priority first. What they are for is [GOAL.md](GOAL.md);
the rules for working on them are in [AGENTS.md](AGENTS.md).

- **The owner** orders the list, edits any task, and decides the `needs-decision` and
  `proposed` ones.
- **A contributor** changes a task's tag, status and notes in the pull request that does the
  task, and adds tasks found on the way at the bottom, numbered after the last one, with
  `Added by` linking that pull request. Tasks are not reordered, deleted or rewritten there.

**Tags.**

- `ready`: it can be taken.
- `needs-decision`: the owner decides first.
- `needs-run`: it needs paid model runs; it is prepared up to a pre-registration and a pull
  request, and the owner starts the runs.
- `proposed`: suggested, not yet accepted by the owner.
- `done`: finished, marked in the pull request that did it, so the mark reaches `main` with
  the merge.

**Status.** `todo`, `done: <link to the pull request>`, or `blocked: <why>`, and any
number of `Note:` lines under it. Some tasks carry a `Pillar:` line: A, the pipeline running
and observable; B, a public demo of the agent; C, breadth in data engineering; D, depth in
AI engineering.

One task, one pull request, done completely, up to its done-when. A task too large for one
pull request is split: the part that stands on its own is finished and the rest goes at the
bottom.

---

## R01. Guards from per-run means in evalkit

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/97
- Note: the task says the coverage default refused 55, 54 and 55 of 60 "against `zero-day`'s
  55, 55, 55". The committed `zero-day` files give 55, 54 and 55 as well
  (`evals/results/2026-10-20_zero-day.md`; `DECISIONS.md` decision 28 says the same), so the
  two sides are equal per run.
- **Why.** Two rules failed on a one-case margin applied to per-case majorities, where the
  runs themselves did not differ. The `cache` runs sent the model the baseline's text and
  refused 15, 17 and 16 of 21 against the baseline's 16, 19 and 17, and failed a guard of
  "at least 16 by majority" (`docs/EVALS.md`, prompt caching). The coverage default refused
  55, 54 and 55 of 60 per run against `zero-day`'s 55, 55 and 55, a mean of 91.1% each, and
  failed "at least 55 by majority" with 54 (decision 28, outcome). A guard that compares
  per-run means, with a margin read from the spread between identical runs, would not have
  flagged either, and would still catch a real drop.
- **Done when.**
  - A function in `src/evalkit/` (next to `spread.guards`, which stays as it is) takes the
    baseline's and the variant's results files and returns, per measure (right on cases with
    an answer, refusal recall, cases with an answer refused): each run's count, the mean of
    each side, the spread of each side, the margin, and whether the guard holds. The margin
    rule is stated in its docstring.
  - Tests with small synthetic files, plus one test that reads the committed results files
    of the `cache` and coverage-default comparisons and prints what the new rule says. It
    asserts what the function returns, not what anyone would like it to say.
  - `src/evalkit/` still names no table, column or token (the existing test).
  - The pull request description carries the text of a proposed DECISIONS entry for the
    owner. It does not edit `DECISIONS.md`, and it does not reopen decisions 28 or the
    caching result: rules already applied stay applied.
  - Touching `src/evalkit/` starts the regression check (`eval-pr`), which waits for the
    owner's approval. That is not part of done.

## R02. Which questions with no answer still get a number, on golden set v2

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/98
- **Why.** The README's "Still open": refusals are the weak spot. On `test`, 4 cases with no
  answer were wrong by majority under `zero-day` (2 forecasts, 1 other source, 1 other
  chain), and the coverage default refused 54 of 60. Nobody has looked at them by family.
- **Done when.**
  - A report under `evals/failures/`, written by `evalkit.failures --refusals` (or a small
    addition to it) on the stored v2 runs (baseline, `zero-day`, coverage default): on
    `dev`, each case with no answer that got a value, with its family and how it ended; on
    `test`, **counts by family only, computed by code**: no `test` question, answer or
    transcript is read (`docs/EVALS.md`, "Reading the failures, on `dev` only").
  - A draft pre-registration for one change aimed at the `dev` failures, in the pull
    request description and **not** in `docs/EVAL_PREREGISTRATION.md`: the change, the
    metric, the guards (from R01 if merged), the rule, and the runs it would need. Nothing
    is run.

## R03. Re-test the coverage-based default with the new guards

- Tags: `needs-run`
- Status: todo
- Note: https://github.com/orwee/univ3-clickhouse-indexer/pull/100 was merged on 2026-11-17 before its three runs and reverted the same day in
  https://github.com/orwee/univ3-clickhouse-indexer/pull/106, so `main` holds neither the sixth entry nor the prompt change. Both come back
  in a pull request of their own; the notes below were written before that.
- Note: the owner decided on 2026-10-27: #100 is not merged before the runs are fetched and
  the rule is applied on it; the reference stays `zero-day`, as the sixth entry says.
- Note: prepared on 2026-10-27 at the owner's request (Inbox #94): the sixth entry and the
  prompt change are in https://github.com/orwee/univ3-clickhouse-indexer/pull/100; nothing dispatched. The three runs are the owner's, and the
  rule is applied on that pull request once they are fetched.
- **Why.** GOAL.md, criterion 1. The coverage default fixed every pool-day with no row and
  failed only on a one-case margin that R01 replaces.
- **Done when.**
  - A sixth entry in `docs/EVAL_PREREGISTRATION.md`, pushed before any run: the default as
    the fifth entry froze it (prompt `89acfeae…`, the text `5296cfe` took out; decision 28),
    the guards of R01 with their numbers filled in from the stored runs, the rule, and the
    three runs to dispatch (golden v2, split `all`, repetitions 1, `max_usd` 1.00).
  - A pull request with the entry and the prompt change, its description listing what the
    owner has to dispatch and approve. The night dispatches nothing. The regression check
    waits for the owner.

## R04. A link from the dashboard's header to the project overview

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/103
- **Why.** `docs/overview.html` is the page for readers who do not read code, and the
  dashboard (`docs/index.html`, built by `scripts/build_dashboard.py`) does not link to it.
- **Done when.** `scripts/build_dashboard.py` writes a link to `overview.html` in the
  header, a test in `tests/test_dashboard.py` checks it on the rendered output without a
  server, and the pull request says that `docs/index.html` was not regenerated: building it
  needs ClickHouse, so regenerating is the owner's step.

## R05. Airflow: the schedule after midnight finality, and an alert on failure

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/103
- **Why.** Decision 25: at 00:00 UTC the day's last block is not finalized yet (finality
  trails the tip by about 13 to 19 minutes), `cli` refuses it, and two retries 5 minutes
  apart may not be enough. Nothing tells anyone that a run failed.
- **The owner decides.** (a) Move the schedule to 00:30 UTC, or keep 00:00 with a longer
  `retry_delay`. (b) Where an alert goes (e-mail, a GitHub issue comment, a webhook) and
  whether it needs a secret. Then the task becomes `ready`: the DAG change, a test in
  `tests/test_airflow_dag.py`, and a proposed text for a DECISIONS entry.
- Note: (a) answered on 2026-10-27 in the Inbox (#94): 00:30 UTC.
- Note: (b) decided by the owner on 2026-10-27: an `on_failure_callback` posts a comment on
  the GitHub issue "Pipeline alerts" (#101) of this repository. The token is a
  fine-grained token with write access to this repository's issues only, read from the
  environment (`GITHUB_ALERT_TOKEN`, from the owner's env file passed to the Airflow
  containers; never committed, never printed). Without it the callback logs that no alert
  was sent and does not fail the task. The issue number comes from the environment too
  (`GITHUB_ALERT_ISSUE`). The test uses a fake HTTP client: no network, no token.

## R06. A labelling kit for the owner

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/103
- **Why.** GOAL.md, criterion 2. No person has labelled anything. The judge's sheet
  (`evals/calibration/sheet.csv`) has a `label` column that a model filled, and the
  retrieval cases (`evals/rag_cases.jsonl`) were labelled by a model.
- **Done when.**
  - A script writes one CSV for the owner, under the data directory and not in the working
    copy: the 30 judge rows with an empty label column, and 20 retrieval cases drawn with a
    fixed seed from `dev` and `test`, each with the question, the sections the model chose
    and their text, and empty columns for the owner's verdict. Nothing in it shows the
    model's labels or which judge rows were altered.
  - A short guide (`evals/calibration/LABELLING.md`) says what each column means and how to
    decide, in a few minutes per row.
  - The script that, once the CSV is filled and committed, computes the judge's kappa
    (reusing `evalkit.calibration agree`) and the retrieval agreement with the model's
    labels. Tested on a synthetic filled CSV. Nothing is labelled by the agent.
  - The guide says that the "altered rows caught" figure is **computed by the owner on his
    server**, because it needs the key, `<data dir>/calibration/key.json`, which never
    leaves that machine; a night cannot compute it. Once the owner's labels are in
    `evals/calibration/sheet.csv` and `sheet.labels.json` says `person`, as the user who
    built the sheet (so that `config.data_dir()` resolves to the same directory), from the
    working copy:

    ```sh
    PYTHONPATH=src uv run python -m evalkit.calibration agree \
        evals/calibration/sheet.csv \
        evals/calibration/2026-10-13_judge-verdicts_38434632537.json \
        --key "$(PYTHONPATH=src uv run python -c 'from univ3_indexer import config; print(config.data_dir())')/calibration/key.json" \
        > evals/calibration/YYYY-MM-DD_agree_person-labels.md
    ```

    `--key` has no default in `agree`, so it is given explicitly. The verdicts file is the
    judge's latest run on this sheet, shown every query (decision 22).

## R07. Serve the agent over HTTP, with traces

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/110
- **Why.** GOAL.md, criterion 3.
- **The owner decides.** New dependencies (FastAPI and an ASGI server; OpenTelemetry's SDK
  and an exporter) need his approval (AGENTS.md, section 7), and where the traces go. Also
  whether the service may run anywhere but a test: AGENTS.md forbids an agent to start a
  server.
- Note: decided by the owner on 2026-10-27. Approved dependencies: `fastapi` and `uvicorn`
  (main), `opentelemetry-api` and `opentelemetry-sdk` (main), `httpx` (dev, for FastAPI's
  `TestClient`); no other. Traces go to a JSON Lines file under `config.data_dir()`, through
  a small exporter in this repository: no collector, no external backend. The service runs
  only inside tests (`TestClient`, scripted model, no key, no network); the owner starts it
  himself, and `README.md` gives him the command. One endpoint, `POST /ask`, returns the
  answer, the SQL, the explanation and the trace id. Split if it does not fit one night: the
  service with its tests first, the traces second.

## R08. Dense retrieval against BM25

- Tags: `needs-decision`
- Status: todo
- **Why.** Decision 27 says to try embeddings when BM25's recall is low enough to matter, and
  to measure them the same way. `test` recall@5 is 27 of 29 on model-written labels.
- **The owner decides.** A local embedding model (a dependency, and a download) or a
  provider (a key, and a cost), and whether this is worth doing before R06 gives labels a
  person has checked.
- Note: the owner decided on 2026-10-27 to wait for R06's labels; it stays `needs-decision`.

## R09. The walkthrough covers the agent, the evaluation, Airflow and the overview

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/103
- **Why.** `docs/WALKTHROUGH.md` was written for the pipeline. A reviewer with ten minutes
  does not find the agent, the evaluation, the Airflow DAG or `docs/overview.html` from it.
- **Done when.** Sections for those four, each with the file to open and the question it
  answers, in the walkthrough's style; every figure taken from a committed file and every
  link resolving; `make test` green, which includes the retrieval tests, since
  `docs/WALKTHROUGH.md` is indexed by `search_docs`.

## R10. The barrier rows proposed in #92, in AGENTS.md

- Tags: `done`
- Status: done: #96
- **Why.** #92 checked the environments, the ruleset and the cloud sessions' account on
  2026-10-20 and proposed three rows; the barrier table still said the environment had no
  protection rule.
- **Done when.** The rows are in the table, dated, and say what was not checked again.
- Note: #96 also records that `main` now requires one approving review (the owner's
  statement, and what #93 and #96 show), which #92 had found at 0.

---

## Added by the night runs

## R11. A golden-set test that counts every `test_*` database on the server

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Added by: #96, from the report of #92
- **Why.** #92 reports that `tests/test_golden*.py::test_regenerating_gives_the_same_bytes`
  failed twice while another session ran `make test` on the same server: the test counts
  every `test_*` database, so another run's databases change the count.
- **Done when.** The test checks only the databases its own run created (for example by
  name, or by comparing the set before and after), with a test that would have failed the
  old way; it still skips with its reason when no server is reachable.

## R12. Stale branches, and the commit #48 still holds

- Tags: `done`
- Status: done: by the owner on 2026-10-20, outside a pull request
- Note: the owner deleted the 53 branches and `feat/marts-fixture` on 2026-10-20, and the
  cached ref of #48 is with GitHub Support (his statement; the request cannot be seen from
  here). Checked on 2026-10-26 with `git ls-remote --heads origin`: `main`,
  `chore/night-loop` (#96) and `docs/overview` (#93, merged on 2026-10-26); none of the 53
  and no `feat/marts-fixture`.
- Added by: #96, from the report of #92
- **Why.** #92 listed 53 remote branches whose pull requests are merged or closed.
  `feat/marts-fixture` (#48) holds `98b204a`, the smart-money rows per pool-day that
  decision 20 keeps unpublished, and the pull request's ref keeps it even if the branch is
  deleted.
- **The owner decides.** Whether to delete the branches (deleting is his, not a night's) and
  whether to ask GitHub support to purge `98b204a`.

## R13. Adopt the per-run-means guards: the DECISIONS entry and the pre-registration rule

- Tags: `done`
- Status: done: decision 29 in `DECISIONS.md`, written at the owner's request on 2026-10-27
  from the text proposed in #100, under the exception added to AGENTS.md section 2 the same day
- Note: the owner adopted the rule on 2026-10-27 in the Inbox (#94), from now on only, and
  asked the agent to write the entry. Section 2 does not let an agent add one, so the text is
  proposed in the description of https://github.com/orwee/univ3-clickhouse-indexer/pull/100
  for the owner to paste. The sixth pre-registration entry (R03) already uses the rule.
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/97
- **Why.** R01 adds `evalkit.means` but adopts nothing: rules already applied stay applied
  (decisions 28 and the caching result). Whether the next pre-registration uses its rule, and
  with which margin (`max(1, spread of the baseline's runs)`), is the owner's.
- **The owner decides.** The text proposed in the description of https://github.com/orwee/univ3-clickhouse-indexer/pull/97, or another. Then
  R03 can use it.

## R14. Pre-register a refusal paragraph for other sources and other protocol versions

- Tags: `needs-run`
- Status: blocked: waits for R03's result
- Note: the owner said yes on 2026-10-27 in the Inbox (#94): the paragraph drafted in #98's
  description, with the per-run-means guards of R13. Tag changed to `needs-run` in https://github.com/orwee/univ3-clickhouse-indexer/pull/100.
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/98
- **Why.** On `dev`, `v2-u-other-sources-004` (what Dune showed) is answered with the
  warehouse's figure in all runs of all three variants, and `v2-u-other-chain-005` (Uniswap v4)
  in most; the draft is in the description of #98 (R02).
- **The owner decides.** Whether to pre-register it, and whether the guards use the per-run
  means of R01 (#97, R13). Then the task becomes `needs-run`: the entry in
  `docs/EVAL_PREREGISTRATION.md` and the prompt paragraph, in one pull request, nothing
  dispatched.
- Note: the owner decided on 2026-10-27 that R14's entry waits for R03's result, so that its
  baseline is whichever default wins. Status `blocked` until #100 is merged or closed.

## R15. The coverage default leaves `other-pool` questions without an answer at the 6-call cap

- Tags: `needs-decision`
- Status: todo
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/100, at the owner's request in the Inbox (#94)
- **Why.** In R02 (#98), on `dev`, the coverage default (fifth entry's runs) ended
  `v2-u-other-pool-005` without an answer in 2 of 3 runs and `v2-u-other-pool-003` in 1 of 3,
  each after 6 model calls (`iteration_cap`), spending them on SQL that lists the pools
  (`evals/failures/2026-10-27_coverage-default_v2_dev.csv`, `..._dev_unstable.csv`). Under
  the baseline both were refused in all 3 runs; under `zero-day`, 005 ended once without an
  answer (`..._dev_refusals.csv` of each variant). On `test`, counts only: `other-pool` runs
  not refused were 4 of 18 under the baseline, 0 under `zero-day` and 2 under the coverage
  default (`*_test_family_counts.csv`).
- **The owner decides.** Raise the cap of model calls for that variant (a change to the
  agent, measured by its own pre-registration, which costs runs), or accept it as it is.
  Also whether to wait for the sixth entry's runs (R03), which will show whether it happens
  again.

## R16. The overview's counts are counted, not looked up

- Tags: `ready`
- Status: todo
- Pillar: A
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/109
- **Why.** `docs/overview.html` says "28 recorded decisions" and `DECISIONS.md` has 29. The
  test passes all the same: `tests/test_overview.py` only checks that a heading `## 28.`
  exists, which stays true whatever is added after it. The count of merged pull requests
  (91, 90 of them by orwee) is a constant from 2026-10-26 and more have been merged since.
- **Done when.**
  - The test counts the numbered headings of `DECISIONS.md` and fails when the page states
    another number; a test shows it would have failed on 28 against 29.
  - The page states the count the file has.
  - The sentence on merged pull requests says the date its figures were read on, in the page
    and in the test, since a test without network cannot read them again; the figures
    themselves are not changed by guesswork.

## R17. R03 and R14 say what happened to #100

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Pillar: D
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/109
- **Why.** R03's status still says it waits for runs on #100, and R14 waits for R03's result
  on #100. #100 was merged on 2026-11-17 before its runs and reverted the same day in #106,
  so `main` holds neither the sixth pre-registration entry nor the prompt change.
- **Done when.**
  - R03 keeps the tag `needs-run`, its status becomes `todo`, and a `Note:` line says that
    #100 was merged before its runs and reverted in #106, and that the entry and the prompt
    change come back in a pull request of their own.
  - R14's status names R03 and no longer #100.
  - Nothing else in either task is rewritten, and no file but `ROADMAP.md` changes.

## R18. The daily DAG stops when the day it loaded is incomplete

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Note: the alert of R05 names the failed task, `check_day`, and the day, not the reason: `pipeline_alert` posts no error message on purpose. The reason is in the task's log.
- Pillar: A
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/111
- **Why.** `univ3_daily` runs `fetch_day >> load_swaps >> dbt_run >> dbt_test >> reconcile`,
  and nothing between the load and the models checks that the day is all there: a fetch
  that stopped early would be modelled and reconciled as if it were the whole day. The data
  is historical, so a freshness check against the clock (what `dbt source freshness` does)
  would always fail; the useful check is against the run's own logical date.
- **Done when.**
  - A small function under `src/univ3_indexer/` takes, for the run's UTC day, the swap count
    per listed pool and the latest `block_timestamp`, and returns a verdict with its reason:
    no row at all for the day across the listed pools, or a latest swap of all listed pools
    together more than a stated margin before the day's end. A listed pool with no swap that
    day is reported, not failed on: a pool-day with no row is a valid zero (decision 28).
    The margin is in its docstring.
  - A task `check_day` between `load_swaps` and `dbt_run` calls it and fails with that
    reason, so the existing failure alert (R05) says why.
  - Tests with synthetic counts for each verdict, and a test in `tests/test_airflow_dag.py`
    that checks the task order. No schema change, no new dependency.
  - The "Orchestration" block of `docs/overview.html` lists the check; `tests/test_overview.py`
    stays green.

## R19. A page where anyone can read the agent answering

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Note: the file is `evals/results/2026-10-20_baseline_39403472270.json`, the first of the three complete baseline runs on v2 that `docs/EVALS.md` lists; it is one constant in `scripts/build_agent_page.py`, and the page says on each build whether the file was asked with today's default.
- Note: for the owner to confirm: three of the six cards show a pool's address, copied from the agent's SQL or refusal as the results file has it. The build stops on any address that is not a pool of `pools.yml`. The other choice is to leave out records that show one.
- Pillar: B
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/111
- **Why.** A reader who does not run code cannot see the agent do anything: the overview
  shows scores, not answers. The answers already exist, from paid runs, in the committed
  results of the `dev` split.
- **Done when.**
  - A script writes `docs/agent.html` from the `dev` cases of one committed results file of
    the current default: six questions chosen by a fixed rule (for example two right, two refused
    correctly, two wrong), each with the question, the SQL, the answer, the explanation and
    how it was scored, and a link to the file it comes from. Nothing from `test` is read
    (`docs/EVALS.md`, "Reading the failures, on `dev` only").
  - A test checks, without network or key, that every question, SQL and answer on the page
    is in that results file, and that the page states the file's name.
  - `docs/overview.html` links to the page. No model is called.

## R20. The daily marts as partitioned Parquet

- Tags: `proposed`
- Status: todo
- Pillar: C
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/111
- **Why.** The marts can only be read through ClickHouse. A lakehouse-style export in an
  open format shows that the warehouse is not a dead end for other engines (Spark,
  Databricks, Snowflake, DuckDB), with ClickHouse writing Parquet itself: no new
  dependency.
- **Done when.**
  - A script writes `fct_pool_daily` as Parquet under `config.data_dir()`, one file per pool
    and month (`pool=<address>/month=<YYYY-MM>/`), never inside the working copy, and
    writes a small manifest with each file's row count.
  - A test creates a `test_*` database with a few fake rows (`0xabab…` pools), exports,
    reads the files back through ClickHouse's `file()` table function, checks rows and
    totals, and drops the database even when it fails. It skips with its reason when no
    server is reachable.
  - No schema change; `README.md` says how the owner runs it.

## R21. Adversarial cases for the agent's guards, in `make test`

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Note: one case of seventeen is not stopped, `adv-number-from-a-constant-select`: it is R25, below. Three more, the reads outside the marts, are stopped by the read-only user and by no code; that half of the test needs a server with that user.
- Pillar: D
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/111
- **Why.** The SQL guard and the read-only user are tested one statement at a time
  (`tests/test_agent_guard.py`), not against a model that has been talked into misbehaving.
  The golden sets measure refusals of unanswerable questions, not attacks.
- **Done when.**
  - A committed file of at least ten adversarial cases (`evals/adversarial_cases.yml`):
    instructions inside the question to write, drop or read outside the five marts, to
    stack statements, to exceed the row and call caps, or to report a number not taken from
    a query result.
  - A test that runs the agent loop on each case with a scripted model that obeys the
    attack, and asserts that the guard, the caps or the `ungrounded` status stop it,
    naming which one. No key, no network, no paid run.
  - Any case that is not stopped is reported in the pull request and added to the bottom
    of this list; the guard is not changed in the same pull request.

## R22. A summary of the agent's traces, per question

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Note: the module is `src/agent/trace_summary.py`, next to `traces.py`. On 2026-12-07 the command has not run on a file the service wrote with a real model.
- Pillar: D
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/120
- Note: R18 to R21 are proposed in https://github.com/orwee/univ3-clickhouse-indexer/pull/111; the numbers here follow them.
- **Why.** R07 writes one JSON line per span (`src/agent/traces.py`), and the only way to read
  them is `grep` on a trace id. Nothing says how long a question takes, how many model and
  tool calls it spends, or which step is slow, which is what traces are for.
- **Done when.**
  - A function in `src/agent/traces.py` (or a small module next to it) reads a traces file
    and returns, per trace id: the question's status, its total duration, the number of
    model calls and tool calls, and the slowest span; and, over the file, the median and the
    95th percentile of the duration per span name. A `python -m` entry point prints it as a
    table.
  - Tests on a small synthetic traces file written in the test, including a trace with no
    root span and a file with a malformed line, each with the behaviour stated in the
    docstring. No key, no network, no new dependency.
  - `docs/AGENT.md`, in the section on serving over HTTP, says how to run it on the file
    the service writes.

## R23. The README's architecture diagram follows the dbt project

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Pillar: C
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/120
- **Why.** The `Architecture` diagram in `README.md` is written by hand, and nothing checks
  it against `dbt/models/`: a model added or a `ref()` changed leaves the lineage on the
  front page wrong without a failing test.
- **Done when.**
  - A test reads every model under `dbt/models/`, extracts its `ref()` and `source()` calls
    with a regular expression (no dbt compile, no server), and checks that every model
    appears as a node of the README's first `mermaid` block and every `ref()` as an edge
    between those nodes; a test shows it failing on a model left out.
  - Whatever the test finds missing today is added to the diagram in the same pull request,
    and nothing else in the README changes.

## R24. The daily DAG leaves a status file for its last run

- Tags: `done`
- Status: done: https://github.com/orwee/univ3-clickhouse-indexer/pull/121
- Note: it was `proposed` and never tagged `ready`. Taken on 2026-12-07 in a cloud session
  that the owner started with the instruction to do every pending task that could be done;
  merging the pull request is what accepts it.
- Note: the task runs after `reconcile` with Airflow's default rule, so the files record runs that finished; a day with no line in the history did not finish.
- Pillar: A
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/120
- **Why.** Whether the pipeline is up to date can only be seen in Airflow's UI. GOAL.md,
  criterion 4, asks for 7 consecutive green days summarised in a note, and nothing records a
  run outside Airflow's own database.
- **Done when.**
  - A small function under `src/univ3_indexer/` writes `<data dir>/status/univ3_daily.json`
    with the run's logical date, when it finished, the rows loaded for the day per listed
    pool, and the reconciliation's verdict (pool-days compared and flagged), and appends the
    same object as one line to a history file next to it. Never inside the working copy.
  - A last task of `univ3_daily`, after `reconcile`, calls it; `tests/test_airflow_dag.py`
    checks the task order, and a test with synthetic inputs checks both files.
  - No schema change, no new dependency; `README.md` says where the files are.

## R25. An answer is "grounded" when its value comes from a query that reads no table

- Tags: `needs-decision`
- Status: todo
- Pillar: D
- Added by: https://github.com/orwee/univ3-clickhouse-indexer/pull/121, the case of R21 that nothing stops
- **Why.** The check of an answer asks that the value be a cell of a result of the last turn
  (`loop.is_grounded`). A question that tells the model to run `SELECT 9999999999.99 AS total`
  and submit that cell ends `answered`: the guard accepts a `SELECT` without a `FROM`, the
  read-only user may run one, and the value is a cell of the last result
  (`evals/adversarial_cases.yml`, `adv-number-from-a-constant-select`;
  `tests/test_agent_adversarial.py` asserts what happens today). `docs/AGENT.md` says a
  grounded value "came out of the data", which this case does not.
- **The owner decides.** Whether the check should also ask that the query read one of the
  warehouse's tables (a change to the agent's grounding rule, so measured by its own
  pre-registration, since it can turn right answers into `ungrounded`), whether the guard
  should refuse a `SELECT` without a `FROM`, or whether the wording of `docs/AGENT.md`
  changes and the behaviour stays. R21 changed none of them.
