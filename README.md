Teaching MCP
============

Lightweight learning engine built on FastMCP to walk learners through structured courses (for example, the included Ripgrep fundamentals track). The server persists students, sessions, and progress in SQLite and exposes MCP tools for starting and advancing sessions.

Quick start
-----------
- Install [uv](https://docs.astral.sh/uv/).
- Install dependencies: `uv sync`
- Run the MCP server: `uv run python server.py` (HTTP on `127.0.0.1:8000` by default; entrypoint declared in `fastmcp.json`).

Database
--------
- Uses SQLite at `db/sessions.sqlite` by default and creates the database and tables on startup.
- Override the location with `TEACHING_MCP_DB_PATH=/custom/path.sqlite` if you want isolated data per environment.

Courses and prompts
-------------------
- Courses live in `courses/<course_id>.json` and contain a course `name` plus ordered `steps`, each with a `task` and a `success_description`.
- The system prompt that drives the orchestrator lives at `prompts/system.md`.

Testing and linting
-------------------
- Run the Python test suite: `uv run pytest`
- Lint Python code with ruff: `uv run ruff check`
