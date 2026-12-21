"""DB backend: NovaOps company records in SQLite, rebuilt from schema + seed on every start."""
import json
import re
import sqlite3
from datetime import datetime, timezone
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


def _system_names(conn: sqlite3.Connection) -> list[str]:
    return [row[0] for row in conn.execute("SELECT system_name FROM systems ORDER BY system_name")]


def _system(conn: sqlite3.Connection, software: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT system_id, system_name FROM systems WHERE system_name = ? COLLATE NOCASE", (software.strip(),)
    ).fetchone()
    if row is None:
        raise LookupError(f"Unknown software '{software}'. Known systems: {', '.join(_system_names(conn))}.")
    return row


def check_software_subscription(conn: sqlite3.Connection, software: str) -> dict:
    """Seat usage for one product, matched on its exact system name (case-insensitive)."""
    row = conn.execute(
        """SELECT s.system_name, s.system_id, sub.seat_limit, sub.active_seats, sub.renewal_date, sub.status
           FROM systems s JOIN software_subscriptions sub ON sub.system_id = s.system_id
           WHERE s.system_name = ? COLLATE NOCASE""",
        (software.strip(),),
    ).fetchone()
    if row is None:
        raise LookupError(
            f"No subscription found for software '{software}'. Known systems: {', '.join(_system_names(conn))}."
        )
    remaining = row["seat_limit"] - row["active_seats"]
    return {
        "software": row["system_name"],
        "system_id": row["system_id"],
        "seat_limit": row["seat_limit"],
        "active_seats": row["active_seats"],
        "remaining_seats": remaining,
        "over_limit": remaining < 0,
        "renewal_date": row["renewal_date"],
        "status": row["status"],
    }


PENDING_APPROVAL = "pending_approval"


def _next_request_id(conn: sqlite3.Connection) -> str:
    numbers = [int(row[0][2:]) for row in conn.execute("SELECT request_id FROM access_requests WHERE request_id LIKE 'AR%'")]
    return f"AR{max(numbers, default=0) + 1:03d}"


def create_access_request(
    conn: sqlite3.Connection, employee_id: str, software: str, justification: str, access_level: str = "standard"
) -> dict:
    """Propose, don't act: insert a pending_approval request. Never grants access or changes seats."""
    if not justification.strip():
        raise ValueError("justification must explain the business need; it was empty.")
    system = _system(conn, software)
    employee = conn.execute(
        "SELECT employee_id, full_name FROM employees WHERE employee_id = ? COLLATE NOCASE", (employee_id.strip(),)
    ).fetchone()
    if employee is None:
        raise LookupError(
            f"No employee with ID '{employee_id}'. Resolve the ID with get_employee first; nothing was filed."
        )
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:  # one transaction: the ID read and the insert stay consistent
        request_id = _next_request_id(conn)
        conn.execute(
            """INSERT INTO access_requests
               (request_id, employee_id, system_id, access_level, business_justification, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (request_id, employee["employee_id"], system["system_id"], access_level.strip() or "standard",
             justification.strip(), PENDING_APPROVAL, created_at),
        )
    return {
        "request_id": request_id,
        "status": PENDING_APPROVAL,
        "employee_id": employee["employee_id"],
        "employee_name": employee["full_name"],
        "software": system["system_name"],
        "system_id": system["system_id"],
        "access_level": access_level.strip() or "standard",
        "note": "Filed for approval. Access has NOT been granted until an approver decides.",
    }
