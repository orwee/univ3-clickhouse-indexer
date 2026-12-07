.DEFAULT_GOAL := help
DEMO = docker compose -f docker-compose.demo.yml

.PHONY: help demo up up-reader down airflow-up airflow-down logs ch-client test lint load load-full load-verify sanity reconcile fetch-external fetch-external-hourly mv-setup mv-check analysis eval-fixture eval-ci eval-ci-cases golden golden-v2 dbt-seed dbt-build dbt-test dbt-prove dashboard agent-page

help: ## list targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

demo: ## the whole pipeline on the committed fixtures: only Docker needed, no API key
	$(DEMO) up --build --abort-on-container-exit --exit-code-from demo-runner; \
	  status=$$?; $(DEMO) down --volumes --remove-orphans; exit $$status

up: ## start ClickHouse and wait until it is healthy
	docker compose up -d --wait

# Opt-in. Needs AGENT_READER_PASSWORD_SHA256 in clickhouse.env first: without it the
# server does not start. A later plain `make up` recreates the container without the
# reader. See docs/AGENT_ACCESS.md.
up-reader: ## start ClickHouse with the read-only user agent_reader mounted
	docker compose -f docker-compose.yml -f docker-compose.reader.yml up -d --wait

down: ## stop ClickHouse (the named volume, and so the data, is kept)
	docker compose down

# Airflow is opt-in too (airflow/README.md). ClickHouse starts with it, from docker-compose.yml.
# Needs AIRFLOW_DATA_DIR (outside the working copy) and the env file airflow/airflow.env.example
# describes. A later `make up-reader` or `make up` recreates ClickHouse without Airflow's file.
AIRFLOW = docker compose -f docker-compose.yml -f docker-compose.airflow.yml

airflow-up: ## start Airflow (UI on http://127.0.0.1:8080) and ClickHouse; builds the image
	mkdir -p "$${AIRFLOW_DATA_DIR:?set AIRFLOW_DATA_DIR to a directory outside the working copy}/reports"
	$(AIRFLOW) up -d --build

airflow-down: ## stop and remove the Airflow containers only (ClickHouse and every volume are kept)
	$(AIRFLOW) rm --stop --force airflow-apiserver airflow-scheduler airflow-dag-processor airflow-init airflow-postgres

logs: ## follow the server log
	docker compose logs -f --tail=100 clickhouse

# clickhouse-client picks CLICKHOUSE_USER / CLICKHOUSE_PASSWORD up from the
# container environment (env_file), so the password never appears in an argv,
# neither on the host nor inside the container.
ch-client: ## open clickhouse-client inside the container as the indexer user
	docker compose exec clickhouse sh -c 'exec clickhouse-client --database "$$CLICKHOUSE_DB"'

test: ## run the test suite
	uv run pytest

lint: ## ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

# Where the backfill landed its JSONL files. Empty = the loader's own default, which is the
# same <data dir>/landing the backfill writes to (config.data_dir(): UNIV3_DATA_DIR, else
# /var/lib/univ3-indexer as root, else ~/.local/share/univ3-indexer).
# Override: make load LANDING=/some/dir
LANDING ?=
LANDING_ARG = $(if $(LANDING),--landing $(LANDING),)

load: ## load what is missing from the landing zone into ClickHouse, then verify
	PYTHONPATH=src uv run python -m univ3_indexer.loader --mode incremental $(LANDING_ARG)

load-full: ## truncate the raw table, reload everything, then verify
	PYTHONPATH=src uv run python -m univ3_indexer.loader --mode full $(LANDING_ARG)

load-verify: ## only compare ClickHouse with the landing zone (non-zero exit on mismatch)
	PYTHONPATH=src uv run python -m univ3_indexer.loader --verify-only $(LANDING_ARG)

sanity: ## run sql/sanity/*.sql and write reports/sanity.md (non-zero exit on a defect)
	PYTHONPATH=src uv run python -m univ3_indexer.sanity

# dbt reads `onchain` and writes ONLY into its own database (onchain_dbt by default).
DBT = PYTHONPATH=src uv run --group dbt python scripts/run_dbt.py

dbt-seed: ## regenerate dbt/seeds/pools.csv from pools.yml
	PYTHONPATH=src uv run python scripts/generate_pools_seed.py

dbt-build: dbt-seed ## seed, run and test every dbt model against the real data
	$(DBT) build

dbt-test: ## run only the dbt tests
	$(DBT) test

dbt-prove: ## break the data on purpose in throw-away databases: every dbt test must fail at least once
	PYTHONPATH=src uv run --group dbt python scripts/prove_dbt_tests_can_fail.py

mv-setup: ## create the daily materialized view in the raw database and backfill it, once
	PYTHONPATH=src uv run python -m univ3_indexer.mv --setup

mv-check: ## swaps_daily (through the view) against a direct GROUP BY; non-zero exit on mismatch
	PYTHONPATH=src uv run python -m univ3_indexer.mv --check

analysis: ## round trips and cross-pool analysis from sql/analysis/, read-only, into reports/analysis.md
	PYTHONPATH=src uv run python -m univ3_indexer.analysis

eval-fixture: ## copy the five dbt marts into evals/fixture/ (SELECT only): what the evaluation and CI run on
	PYTHONPATH=src uv run python scripts/export_marts_fixture.py

BASELINE_RUNS := evals/results/2026-10-12_baseline-regrounded_38242644460.json evals/results/2026-10-12_baseline-regrounded_38245003388.json evals/results/2026-10-12_baseline-regrounded_38247610883.json
SAME_TEXT_RUNS := evals/results/2026-10-12_cache_38280945667.json evals/results/2026-10-12_cache_38280964508.json evals/results/2026-10-12_cache_38280989734.json

eval-ci: ## the 30 cases of the pull-request check, asked of a scripted model on the fixture, and its rule: no key, no model
	uv run pytest tests/test_eval_ci.py -q

eval-ci-cases: ## pick the 30 cases again from the three baseline runs, and write what a run of them is compared with
	PYTHONPATH=src uv run python -m evalkit.ci select --runs $(BASELINE_RUNS) --quota template=20 --quota hand=5 --quota unanswerable=5 --out evals/ci_cases.json
	PYTHONPATH=src uv run python -m evalkit.ci baseline --cases evals/ci_cases.json --runs $(BASELINE_RUNS) --repeats $(SAME_TEXT_RUNS) --out evals/results/ci_baseline.json

golden: ## compute evals/golden.jsonl: every answer by SQL on the fixture, in a throw-away test_* database
	PYTHONPATH=src uv run python -m evalkit.golden --templates evals/golden_templates.py --hand evals/hand_cases.yml --out evals/golden.jsonl

golden-v2: ## compute evals/golden_v2.jsonl (golden set v2, harder; v1 is not touched) the same way
	PYTHONPATH=src uv run python -m evalkit.golden --templates evals/golden_v2_templates.py --hand evals/hand_cases_v2.yml --seed 20261019 --dev-fraction 0.3 --out evals/golden_v2.jsonl

fetch-external: ## daily volume per pool from the public GeckoTerminal API (no key) into ClickHouse
	PYTHONPATH=src uv run python -m univ3_indexer.external --fetch

fetch-external-hourly: ## the last 1,000 hourly candles per pool: to see in which hours a day differs
	PYTHONPATH=src uv run python -m univ3_indexer.external --fetch-hourly

# B flags a pool-day beyond BOTH: the relative difference and the absolute one, in USD.
# Beyond the relative one only, it is listed apart. Only complete days are compared (ours
# complete, external candle closed when downloaded); the rest are listed with the reason.
# RECONCILE_DAYS=all compares them too.
RECONCILE_THRESHOLD ?= 0.01
RECONCILE_ABS_THRESHOLD ?= 1000
RECONCILE_DAYS ?= complete

# One self-contained HTML file, generated and committed. It reads ClickHouse (SELECT only)
# and the reports in this repository; it never invents a number and never calls the network.
# GENERATED_AT pins the timestamp on the page, for a reproducible build.
GENERATED_AT ?=
dashboard: ## build docs/index.html, the published status page (reads ClickHouse read-only)
	PYTHONPATH=src uv run python scripts/build_dashboard.py \
		$(if $(GENERATED_AT),--generated-at $(GENERATED_AT),)

# Six questions of one committed results file, as the agent answered them. It reads that file
# (its `dev` cases only), the files that say what the default agent is, and pools.yml. No
# ClickHouse, no network, no model.
agent-page: ## build docs/agent.html from one committed results file of the evaluation
	PYTHONPATH=src uv run python scripts/build_agent_page.py

reconcile: ## A internal (must be exactly zero) + B external -> reports/reconciliation.{csv,md} + evidence
	PYTHONPATH=src uv run python -m univ3_indexer.reconcile --threshold $(RECONCILE_THRESHOLD) \
		--abs-threshold $(RECONCILE_ABS_THRESHOLD) \
		$(if $(filter all,$(RECONCILE_DAYS)),--include-incomplete-days,) --evidence
