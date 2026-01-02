import json
import os
import sqlite3
import uuid
from pathlib import Path

from fastmcp import FastMCP


# -------------------------------------------------------------------
# Database (Super Minimal SQLite)
# -------------------------------------------------------------------

DEFAULT_DB_PATH = Path("db/sessions.sqlite")
DB_PATH_ENV_VAR = "TEACHING_MCP_DB_PATH"


def get_db_path(override_path: str | os.PathLike[str] | None = None) -> Path:
    """Return the configured SQLite path, honoring an override or environment variable."""
    if override_path:
        return Path(override_path)
    env_value = os.environ.get(DB_PATH_ENV_VAR)
    return Path(env_value) if env_value else DEFAULT_DB_PATH


def connect_to_db(db_path: str | os.PathLike[str] | None = None):
    """Create a connection to the configured SQLite database."""
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def init_db(db_path: str | os.PathLike[str] | None = None):
    """Ensure the SQLite database and its tables exist."""
    with connect_to_db(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                student_id TEXT,
                course_id TEXT,
                mode TEXT,
                step_index INTEGER,
                state_json TEXT,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students(id)
            );
        """)


def load_session(session_id, db_path: str | os.PathLike[str] | None = None):
    with connect_to_db(db_path) as conn:
        row = conn.execute(
            "SELECT id, student_id, course_id, mode, step_index, state_json FROM sessions WHERE id = ?",
            (session_id,)
        ).fetchone()

    if not row:
        return None
    
    return {
        "id": row[0],
        "student_id": row[1],
        "course_id": row[2],
        "mode": row[3],
        "step_index": row[4],
        "state": json.loads(row[5])
    }


def save_session(session, db_path: str | os.PathLike[str] | None = None):
    with connect_to_db(db_path) as conn:
        conn.execute(
            "REPLACE INTO sessions (id, student_id, course_id, mode, step_index, state_json) VALUES (?, ?, ?, ?, ?, ?)",
            (
                session["id"],
                session["student_id"],
                session["course_id"],
                session["mode"],
                session["step_index"],
                json.dumps(session["state"])
            )
        )


def load_course(course_id):
    with open(f"courses/{course_id}.json", "r") as f:
        return json.load(f)


# -------------------------------------------------------------------
# Student Management Functions
# -------------------------------------------------------------------

def create_student(name, email=None):
    student_id = str(uuid.uuid4())
    
    try:
        with connect_to_db() as conn:
            conn.execute(
                "INSERT INTO students (id, name, email) VALUES (?, ?, ?)",
                (student_id, name, email)
            )
    except sqlite3.IntegrityError:
        raise ValueError(f"Student with email {email} already exists")

    return student_id


def get_student(student_id):
    with connect_to_db() as conn:
        row = conn.execute(
            "SELECT id, name, email, created_at FROM students WHERE id = ?",
            (student_id,)
        ).fetchone()
    
    if not row:
        return None
    
    return {
        "id": row[0],
        "name": row[1],
        "email": row[2],
        "created_at": row[3]
    }


def get_student_progress(student_id):
    with connect_to_db() as conn:
        # Get all sessions for this student
        sessions = conn.execute("""
            SELECT id, course_id, mode, step_index, started_at, completed_at
            FROM sessions
            WHERE student_id = ?
            ORDER BY started_at DESC
        """, (student_id,)).fetchall()
    
    progress = {
        "student_id": student_id,
        "total_sessions": len(sessions),
        "sessions": [],
        "courses": {}
    }
    
    for row in sessions:
        session_data = {
            "session_id": row[0],
            "course_id": row[1],
            "mode": row[2],
            "step_index": row[3],
            "started_at": row[4],
            "completed_at": row[5],
            "status": "completed" if row[5] else "in_progress"
        }
        progress["sessions"].append(session_data)
        
        # Track course progress
        course_id = row[1]
        if course_id not in progress["courses"]:
            progress["courses"][course_id] = {
                "course_id": course_id,
                "sessions_count": 0,
                "completed_sessions": 0,
                "highest_step": 0
            }
        
        progress["courses"][course_id]["sessions_count"] += 1
        if row[5]:  # completed_at
            progress["courses"][course_id]["completed_sessions"] += 1
        
        if row[3] > progress["courses"][course_id]["highest_step"]:
            progress["courses"][course_id]["highest_step"] = row[3]
    
    return progress


# -------------------------------------------------------------------
# MCP Server Setup
# -------------------------------------------------------------------

mcp = FastMCP("Teaching Engine")
init_db()


# -------------------------------------------------------------------
# TOOLS
# -------------------------------------------------------------------

@mcp.tool()
def create_student_account(name: str, email: str = None) -> dict:
    """Creates a new student account in the system."""
    try:
        student_id = create_student(name, email)
        return {
            "status": "success",
            "student_id": student_id,
            "name": name,
            "email": email
        }
    except ValueError as e:
        return {
            "status": "error",
            "message": str(e)
        }


@mcp.tool()
def get_student_info(student_id: str) -> dict:
    """Gets information about a student."""
    student = get_student(student_id)
    
    if not student:
        return {
            "status": "error",
            "message": "Student not found"
        }
    
    return {
        "status": "success",
        "student": student
    }


@mcp.tool()
def get_student_progress_report(student_id: str) -> dict:
    """Gets a complete progress report for a student, showing all their sessions and course progress."""
    student = get_student(student_id)
    
    if not student:
        return {
            "status": "error",
            "message": "Student not found"
        }
    
    progress = get_student_progress(student_id)
    
    return {
        "status": "success",
        "student": student,
        "progress": progress
    }


def start_session_logic(student_id: str, course_id: str, mode: str = "training") -> dict:
    """Starts a training or test session for a student."""

    # Verify student exists
    student = get_student(student_id)
    if not student:
        return {
            "status": "error",
            "message": "Student not found"
        }

    course = load_course(course_id)
    session_id = str(uuid.uuid4())

    session = {
        "id": session_id,
        "student_id": student_id,
        "course_id": course_id,
        "mode": mode,
        "step_index": 0,
        "state": {}
    }
    save_session(session)

    first_step = course["steps"][0]

    return {
        "status": "success",
        "session_id": session_id,
        "student_id": student_id,
        "step": first_step
    }


@mcp.tool()
def start_session(student_id: str, course_id: str, mode: str = "training") -> dict:
    """Starts a training or test session for a student."""
    return start_session_logic(student_id, course_id, mode)


def get_current_step_logic(session_id: str) -> dict:
    """Returns the current step for the session."""

    session = load_session(session_id)
    if not session:
        return {
            "status": "error",
            "message": "Session not found"
        }
    
    course = load_course(session["course_id"])
    step = course["steps"][session["step_index"]]

    return {
        "status": "success",
        "session_id": session_id,
        "student_id": session["student_id"],
        "step": step
    }


@mcp.tool()
def get_current_step(session_id: str) -> dict:
    """Returns the current step for the session."""
    return get_current_step_logic(session_id)


def next_step_logic(session_id: str) -> dict:
    """Advances to the next step."""

    session = load_session(session_id)
    if not session:
        return {
            "status": "error",
            "message": "Session not found"
        }
    
    course = load_course(session["course_id"])

    if session["step_index"] + 1 >= len(course["steps"]):
        # Mark session as completed
        with connect_to_db() as conn:
            conn.execute(
                "UPDATE sessions SET completed_at = CURRENT_TIMESTAMP WHERE id = ?",
                (session_id,)
            )
        
        return {
            "status": "END_OF_COURSE",
            "message": "Course completed!",
            "session_id": session_id
        }

    session["step_index"] += 1
    save_session(session)

    next_step = course["steps"][session["step_index"]]

    return {
        "status": "success",
        "session_id": session_id,
        "student_id": session["student_id"],
        "step": next_step
    }


@mcp.tool()
def next_step(session_id: str) -> dict:
    """Advances to the next step."""
    return next_step_logic(session_id)


# -------------------------------------------------------------------
# Run
# -------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000)
