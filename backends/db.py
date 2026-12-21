"""DB backend: NovaOps company records in SQLite, rebuilt from schema + seed on every start."""
import json
import re
import sqlite3
from pathlib import Path

_EMPLOYEE_ID = re.compile(r"^E\d+$", re.IGNORECASE)

_EMPLOYEE_COLUMNS = """
    e.employee_id, e.full_name, e.email, d.name AS department, e.role, e.manager_id,
    e.location, e.employment_type, e.status, e.start_date, e.end_date, e.systems_allowed_by_role
"""


def build_database(schema_path: Path, seed_path: Path) -> sqlite3.Connection:
    """A fresh in-memory database, so every run starts from the same seed data."""
    # The MCP server may run tool calls on worker threads; there is one writer at a time.
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(schema_path.read_text(encoding="utf-8"))
    conn.executescript(seed_path.read_text(encoding="utf-8"))
    return conn


def _employee(row: sqlite3.Row) -> dict:
    record = dict(row)
    record["systems_allowed_by_role"] = json.loads(record["systems_allowed_by_role"])
    return record


def get_employee(conn: sqlite3.Connection, query: str) -> list[dict]:
    """Every employee matching an ID (exact) or a name (case-insensitive, partial). [] if none."""
    query = query.strip()
    if not query:
        raise ValueError("query must be an employee ID (like E010) or a name; it was empty.")
    base = f"SELECT {_EMPLOYEE_COLUMNS} FROM employees e LEFT JOIN departments d ON d.department_id = e.department_id"
    if _EMPLOYEE_ID.match(query):
        rows = conn.execute(f"{base} WHERE e.employee_id = ? COLLATE NOCASE", (query,))
    else:
        rows = conn.execute(f"{base} WHERE e.full_name LIKE ? ORDER BY e.employee_id", (f"%{query}%",))
    return [_employee(row) for row in rows]
