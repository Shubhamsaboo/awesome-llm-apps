import sqlite3

import scheduler


def database(tmp_path, monkeypatch, running):
    path = tmp_path / "tasks.db"
    monkeypatch.setenv("TASKS_DB_PATH", str(path))
    with sqlite3.connect(path) as connection:
        connection.execute("""CREATE TABLE task_executions (
            id INTEGER PRIMARY KEY, task_id INTEGER, status TEXT,
            start_time TEXT, end_time TEXT, error_message TEXT)""")
        connection.executemany(
            "INSERT INTO task_executions(task_id, status, start_time) VALUES (?, 'running', 'before-crash')",
            [(number,) for number in range(running)])
        connection.execute("""INSERT INTO task_executions(task_id, status, end_time, error_message)
            VALUES (1000, 'failed', 'original-end', 'original-error')""")
        connection.execute("""INSERT INTO task_executions(task_id, status, end_time)
            VALUES (1001, 'success', 'original-end')""")
    return path


def rows(path):
    with sqlite3.connect(path) as connection:
        return connection.execute("SELECT * FROM task_executions ORDER BY id").fetchall()


def test_startup_recovers_every_interrupted_task_beyond_the_old_limit(tmp_path, monkeypatch):
    path = database(tmp_path, monkeypatch, running=151)
    previous = rows(path)
    scheduler.cleanup_stuck_tasks()
    recovered = rows(path)
    assert len(recovered) == len(previous)
    assert all(row[2] == "failed" and row[4] and "interrupted" in row[5]
               for row in recovered[:151])
    assert recovered[151:] == previous[151:]


def test_recovery_is_idempotent_and_preserves_completed_records(tmp_path, monkeypatch):
    path = database(tmp_path, monkeypatch, running=2)
    scheduler.cleanup_stuck_tasks()
    first = rows(path)
    scheduler.cleanup_stuck_tasks()
    assert rows(path) == first


def test_no_running_tasks_leaves_all_records_unchanged(tmp_path, monkeypatch):
    path = database(tmp_path, monkeypatch, running=0)
    previous = rows(path)
    scheduler.cleanup_stuck_tasks()
    assert rows(path) == previous
