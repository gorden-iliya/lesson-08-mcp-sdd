from pathlib import Path

import pytest

from backends.db import build_database, get_employee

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
