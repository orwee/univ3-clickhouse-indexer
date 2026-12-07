"""The DAG loads and has the shape the brief asks for. Skipped when Airflow is not installed:
it is not a dependency of the project (DECISIONS.md #25); the `airflow` job of
.github/workflows/tests.yml installs it with the official constraints and runs only this."""

import datetime as dt

import pytest

# Not "airflow": the repository's own airflow/ directory is importable as a namespace package.
pytest.importorskip("airflow.models")

from airflow.models import DagBag  # noqa: E402

from univ3_indexer import config  # noqa: E402

DAGS = config.REPO_ROOT / "airflow" / "dags"
ORDER = [
    "fetch_day", "load_swaps", "check_day", "dbt_run", "dbt_test", "reconcile", "record_run",
]  # fmt: skip


@pytest.fixture(scope="module")
def dag():
    bag = DagBag(dag_folder=str(DAGS))
    assert bag.import_errors == {}
    return bag.dags["univ3_daily"]


def test_the_seven_tasks_in_order(dag):
    assert sorted(dag.task_ids) == sorted(ORDER)
    for upstream, downstream in zip(ORDER, ORDER[1:], strict=False):
        assert dag.get_task(upstream).downstream_task_ids == {downstream}
    assert dag.get_task("record_run").downstream_task_ids == set()


def test_retries_catchup_and_one_run_at_a_time(dag):
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    for task in dag.tasks:
        assert task.retries == 2
        assert task.retry_delay == dt.timedelta(minutes=5)


def test_it_is_a_daily_data_interval_at_half_past_midnight_from_the_first_full_day(dag):
    # 00:30 UTC, after the day's last block is finalized (ROADMAP R05); as a data interval,
    # ds is the day that has just ended.
    assert type(dag.timetable).__name__ == "CronDataIntervalTimetable"
    assert dag.timetable.summary == "30 0 * * *"
    assert dag.start_date.date() == dt.date(2026, 8, 10)


def test_fetch_day_is_given_the_logical_day(dag):
    assert "{{ ds }}" in dag.get_task("fetch_day").bash_command
    assert "--date" in dag.get_task("fetch_day").bash_command


def test_check_day_is_given_the_logical_day_between_the_load_and_the_models(dag):
    check_day = dag.get_task("check_day")
    assert "python -m univ3_indexer.day_check --date {{ ds }}" in check_day.bash_command
    assert check_day.upstream_task_ids == {"load_swaps"}
    assert check_day.downstream_task_ids == {"dbt_run"}


def test_record_run_is_the_last_task_and_is_given_the_logical_day(dag):
    record_run = dag.get_task("record_run")
    assert "python -m univ3_indexer.run_status --date {{ ds }}" in record_run.bash_command
    assert record_run.upstream_task_ids == {"reconcile"}
    # The default rule: it runs only when `reconcile`, and so every task before it, succeeded.
    assert record_run.trigger_rule == "all_success"


def test_every_task_is_one_of_the_commands_the_makefile_runs(dag):
    commands = {t.task_id: t.bash_command for t in dag.tasks}
    assert "make load" in commands["load_swaps"]
    assert "run_dbt.py run" in commands["dbt_run"]
    assert "run_dbt.py test" in commands["dbt_test"]
    for target in ("sanity", "fetch-external", "reconcile"):
        assert f"make {target}" in commands["reconcile"]
    assert all("set -euo pipefail" in command for command in commands.values())


def test_every_task_alerts_through_pipeline_alert_after_its_last_try(dag):
    for task in dag.tasks:
        callbacks = task.on_failure_callback
        callbacks = callbacks if isinstance(callbacks, list) else [callbacks]
        assert [(c.__module__, c.__name__) for c in callbacks] == [
            ("pipeline_alert", "on_failure")
        ], task.task_id
        assert task.on_retry_callback in (None, [])


def test_the_alert_module_is_not_read_as_a_dag():
    assert "pipeline_alert.py" in (DAGS / ".airflowignore").read_text().split()
    bag = DagBag(dag_folder=str(DAGS))
    assert list(bag.dags) == ["univ3_daily"]
    assert not any(path.endswith("pipeline_alert.py") for path in bag.file_last_changed)
