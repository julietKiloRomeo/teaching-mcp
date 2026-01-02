import importlib
import sqlite3
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_server(tmp_path, monkeypatch):
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    db_path = tmp_path / "sessions.sqlite"
    monkeypatch.setenv("TEACHING_MCP_DB_PATH", str(db_path))
    if "server" in sys.modules:
        del sys.modules["server"]
    server = importlib.import_module("server")
    server.init_db()
    return server, db_path


def test_init_db_respects_env_path(tmp_path, monkeypatch):
    server, db_path = load_server(tmp_path, monkeypatch)

    assert server.get_db_path() == db_path
    assert db_path.exists()

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert {"students", "sessions"} <= tables


def test_create_and_fetch_student(tmp_path, monkeypatch):
    server, _ = load_server(tmp_path, monkeypatch)

    student_id = server.create_student("Ada Lovelace", "ada@example.com")
    student = server.get_student(student_id)

    assert student["id"] == student_id
    assert student["name"] == "Ada Lovelace"
    assert student["email"] == "ada@example.com"

    with pytest.raises(ValueError):
        server.create_student("Ada Clone", "ada@example.com")


def test_session_flow_and_progress(tmp_path, monkeypatch):
    server, _ = load_server(tmp_path, monkeypatch)
    course = server.load_course("ripgrep")

    student_id = server.create_student("Grace Hopper", "grace@example.com")
    session_response = server.start_session_logic(
        student_id, "ripgrep", mode="training"
    )

    assert session_response["status"] == "success"
    assert session_response["step"] == course["steps"][0]

    session_id = session_response["session_id"]
    current_step = server.get_current_step_logic(session_id)
    assert current_step["step"] == course["steps"][0]

    for _ in range(1, len(course["steps"])):
        next_response = server.next_step_logic(session_id)
        assert next_response["status"] == "success"

    final_response = server.next_step_logic(session_id)
    assert final_response["status"] == "END_OF_COURSE"

    progress = server.get_student_progress(student_id)

    assert progress["total_sessions"] == 1
    assert progress["sessions"][0]["status"] == "completed"
    assert progress["sessions"][0]["step_index"] == len(course["steps"]) - 1

    course_summary = progress["courses"]["ripgrep"]
    assert course_summary["completed_sessions"] == 1
    assert course_summary["highest_step"] == len(course["steps"]) - 1
