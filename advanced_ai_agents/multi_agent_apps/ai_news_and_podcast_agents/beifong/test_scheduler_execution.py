import os
import shlex
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

import scheduler


@pytest.fixture
def task_database(tmp_path, monkeypatch):
    path = tmp_path / "tasks.db"
    monkeypatch.setenv("TASKS_DB_PATH", str(path))
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, last_run TEXT)")
        connection.execute("INSERT INTO tasks(id) VALUES (1)")
        connection.execute("""CREATE TABLE task_executions (
            id INTEGER PRIMARY KEY, task_id INTEGER, start_time TEXT,
            end_time TEXT, status TEXT, error_message TEXT, output TEXT)""")
    return path


def executions(path):
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(
            "SELECT * FROM task_executions ORDER BY id"
        )]


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell process groups")
@pytest.mark.parametrize("shell_suffix", ["; exit $?", " &"])
def test_timeout_stops_children_even_after_the_shell_exits(
    task_database, tmp_path, monkeypatch, shell_suffix
):
    completed = tmp_path / "child-completed"
    worker = tmp_path / "worker.py"
    worker.write_text(
        "import pathlib, time\n"
        "print('worker started', flush=True)\n"
        "time.sleep(2)\n"
        f"pathlib.Path({str(completed)!r}).write_text('finished')\n"
    )
    command = f"{shlex.quote(sys.executable)} {shlex.quote(str(worker))}"
    monkeypatch.setattr(scheduler, "DEFAULT_TASK_TIMEOUT", 0.5)

    scheduler.execute_task(1, command + shell_suffix)

    [execution] = executions(task_database)
    assert execution["status"] == "failed"
    assert execution["error_message"] == "Task timed out after 0.5 seconds"
    assert execution["output"] == "worker started\n"
    assert execution["end_time"]
    assert not completed.exists(), "the timed-out child kept running after its shell was killed"
    with sqlite3.connect(task_database) as connection:
        assert connection.execute("SELECT last_run FROM tasks WHERE id = 1").fetchone()[0]

    # A later run is not blocked by a stale running execution record.
    scheduler.execute_task(1, "printf 'next run'")
    assert [row["status"] for row in executions(task_database)] == ["failed", "success"]
    assert executions(task_database)[1]["output"] == "next run"


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell fixture")
@pytest.mark.parametrize("exit_code, expected_status", [(0, "success"), (7, "failed")])
def test_completed_commands_keep_their_output_and_exit_status(
    task_database, exit_code, expected_status
):
    scheduler.execute_task(1, f"printf 'result'; printf 'diagnostic' >&2; exit {exit_code}")

    [execution] = executions(task_database)
    assert execution["status"] == expected_status
    assert execution["output"] == "STDOUT:\nresult\n\nSTDERR:\ndiagnostic"
    assert execution["error_message"] == (None if exit_code == 0 else "diagnostic")


def test_non_posix_timeout_keeps_direct_process_cleanup(task_database, monkeypatch):
    from unittest.mock import Mock

    process = Mock()
    process.communicate.side_effect = [subprocess.TimeoutExpired("task", 1), ("", "")]
    popen = Mock(return_value=process)
    monkeypatch.setattr(scheduler, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(scheduler.subprocess, "Popen", popen)

    scheduler.execute_task(1, "task")

    process.kill.assert_called_once_with()
    assert popen.call_args.kwargs.get("start_new_session", False) is False
    assert executions(task_database)[0]["status"] == "failed"
