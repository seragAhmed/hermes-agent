"""A one-shot job whose run is still live reads as Running, never as "has not fired".

A one-shot keeps its scheduled ``next_run_at`` until the run finishes, so a run longer than the
overdue grace used to look like a dead scheduler in `cron list`, `cron status` and `cron doctor`.
Regression for #165767.
"""

from datetime import timedelta

import pytest

from cron import executions, jobs
from hermes_cli.cron import _cron_doctor_issues_for_job, _next_run_row, _print_active_jobs_summary


@pytest.fixture
def store(tmp_path):
    with jobs.use_cron_store(tmp_path / "cron"):
        yield tmp_path


def _one_shot_scheduled_27_minutes_ago() -> dict:
    job = jobs.create_job(prompt="long report", schedule="30m", deliver="local")
    stored = jobs.load_jobs()
    stored[0]["next_run_at"] = (jobs._hermes_now() - timedelta(minutes=27)).isoformat()
    jobs.save_jobs(stored)
    return job


def test_live_one_shot_reads_as_running_in_list_status_and_doctor(store, capsys):
    job = _one_shot_scheduled_27_minutes_ago()
    run = executions.create_execution(job["id"], source="test")["id"]
    executions.mark_execution_running(run)
    [listed] = jobs.list_jobs()

    label, value = _next_run_row(listed)
    assert label == "Running"
    assert "has not fired" not in value
    _print_active_jobs_summary([listed])
    assert "OVERDUE" not in capsys.readouterr().out
    assert not [issue for issue in _cron_doctor_issues_for_job(listed) if "overdue" in issue]


def test_one_shot_without_a_live_run_still_reads_as_overdue(store, capsys):
    _one_shot_scheduled_27_minutes_ago()
    [listed] = jobs.list_jobs()

    assert _next_run_row(listed)[0] == "Overdue"
    _print_active_jobs_summary([listed])
    assert "OVERDUE" in capsys.readouterr().out
    assert [issue for issue in _cron_doctor_issues_for_job(listed) if "overdue" in issue]
