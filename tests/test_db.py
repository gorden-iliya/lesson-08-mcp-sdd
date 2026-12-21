from pathlib import Path

import pytest

from backends.db import build_database, check_software_subscription, create_access_request, get_employee

DB_DIR = Path(__file__).resolve().parent.parent / "data" / "database"


@pytest.fixture
def conn():
    connection = build_database(DB_DIR / "schema.sql", DB_DIR / "seed.sql")
    yield connection
    connection.close()


def ids(records):
    return [record["employee_id"] for record in records]


def test_lookup_by_id_returns_that_employee(conn):
    [rachel] = get_employee(conn, "E010")
    assert rachel["full_name"] == "Rachel Stein"
    assert rachel["location"] == "United Kingdom"
    assert rachel["department"] == "Customer Success"
    assert "Webex" in rachel["systems_allowed_by_role"]


def test_id_lookup_ignores_case_and_whitespace(conn):
    assert ids(get_employee(conn, " e010 ")) == ["E010"]


@pytest.mark.parametrize("name, expected", [("Daniel", ["E002", "E017"]), ("Rachel", ["E009", "E010"]), ("rachel green", ["E009"])])
def test_name_lookup_returns_every_match(conn, name, expected):
    assert ids(get_employee(conn, name)) == expected


def test_unknown_name_or_id_returns_empty_list(conn):
    assert get_employee(conn, "Zelda Nobody") == []
    assert get_employee(conn, "E999") == []


def test_empty_query_is_an_error(conn):
    with pytest.raises(ValueError):
        get_employee(conn, "   ")


def test_every_build_starts_from_the_seed():
    first = build_database(DB_DIR / "schema.sql", DB_DIR / "seed.sql")
    first.execute("DELETE FROM employees")
    second = build_database(DB_DIR / "schema.sql", DB_DIR / "seed.sql")
    assert len(get_employee(second, "Daniel")) == 2


@pytest.mark.parametrize("software", ["Webex", "webex", " WEBEX "])
def test_webex_is_over_its_seat_limit(conn, software):
    assert check_software_subscription(conn, software) == {
        "software": "Webex",
        "system_id": "S001",
        "seat_limit": 40,
        "active_seats": 42,
        "remaining_seats": -2,
        "over_limit": True,
        "renewal_date": "2026-07-20",
        "status": "active",
    }


def test_product_with_free_seats_is_not_over_limit(conn):
    salesforce = check_software_subscription(conn, "Salesforce")
    assert (salesforce["remaining_seats"], salesforce["over_limit"]) == (3, False)


def test_unknown_software_is_an_error_listing_known_systems(conn):
    with pytest.raises(LookupError, match="Known systems: .*Webex"):
        check_software_subscription(conn, "Zoom")


def test_partial_name_is_not_a_match(conn):
    with pytest.raises(LookupError):
        check_software_subscription(conn, "Web")


def snapshot(conn):
    tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1")] for table in tables}


def test_access_request_is_filed_as_pending_and_changes_nothing_else(conn):
    before = snapshot(conn)
    request = create_access_request(conn, "E010", "webex", "Customer onboarding calls need Webex.")
    after = snapshot(conn)

    assert request["status"] == "pending_approval"
    assert (request["request_id"], request["employee_id"], request["system_id"]) == ("AR005", "E010", "S001")
    [new_row] = set(after["access_requests"]) - set(before["access_requests"])
    assert new_row[:6] == ("AR005", "E010", "S001", "standard", "Customer onboarding calls need Webex.", "pending_approval")
    assert {table: rows for table, rows in after.items() if table != "access_requests"} == \
           {table: rows for table, rows in before.items() if table != "access_requests"}
    assert check_software_subscription(conn, "Webex")["active_seats"] == 42


def test_access_level_defaults_to_standard_and_can_be_named(conn):
    assert create_access_request(conn, "E009", "Slack", "Team chat.")["access_level"] == "standard"
    assert create_access_request(conn, "E009", "GitHub", "Code review.", "read_only")["access_level"] == "read_only"


def test_request_ids_keep_counting_up(conn):
    first = create_access_request(conn, "E002", "Slack", "Team chat.")
    second = create_access_request(conn, "E017", "Slack", "Team chat.")
    assert (first["request_id"], second["request_id"]) == ("AR005", "AR006")


@pytest.mark.parametrize(
    "employee_id, software, justification, error",
    [
        ("E999", "Webex", "Needs it.", "get_employee"),
        ("Rachel Stein", "Webex", "Needs it.", "get_employee"),
        ("E010", "Zoom", "Needs it.", "Known systems"),
        ("E010", "Webex", "  ", "justification"),
    ],
    ids=["unknown-employee", "name-instead-of-id", "unknown-software", "empty-justification"],
)
def test_invalid_request_is_an_error_and_inserts_nothing(conn, employee_id, software, justification, error):
    before = snapshot(conn)
    with pytest.raises((LookupError, ValueError), match=error):
        create_access_request(conn, employee_id, software, justification)
    assert snapshot(conn) == before
