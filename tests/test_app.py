"""
Automated test suite for Railway Reservation Management System.
Covers SQL schema/seed static checks, MySQL error translation, and Flask API
routes, input validations, and transaction commit/rollback behavior.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from mysql.connector import Error as MySQLError

import app as flask_app
from db import serialize_rows, translate_mysql_error

ROOT_DIR = Path(__file__).resolve().parent.parent


class FakeCursor:
    """Lightweight fake MySQL cursor for testing Flask SQL routes without live mysqld."""

    def __init__(self, handler):
        self.handler = handler
        self.rowcount = 0
        self.lastrowid = 0
        self.column_names = ()
        self._rows = []

    def execute(self, sql, params=()):
        result = self.handler(sql, params, self)
        if isinstance(result, list):
            self._rows = result
            self.column_names = tuple(result[0].keys()) if result else ()
        else:
            self._rows = []
            self.column_names = ()

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows = list(self._rows)
        self._rows = []
        return rows


class FakeConnection:
    """Tracks transaction lifecycle (start_transaction / commit / rollback / close)."""

    def __init__(self, handler):
        self.handler = handler
        self.started_tx = False
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def start_transaction(self):
        self.started_tx = True

    def cursor(self, dictionary=False):
        return FakeCursor(self.handler)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


@pytest.fixture
def client(monkeypatch):
    flask_app.app.config["TESTING"] = True
    browser = flask_app.app.test_client()
    account = dict(account_id=1, role="admin", passenger_id=None, auth_version=1)
    monkeypatch.setattr(flask_app.auth, "read_account", lambda account_id: account)
    with browser.session_transaction() as session:
        session.update(account_id=1, version=1)
    return browser


# ----------------------------------------------------------------------------
# 1. SQL Files & Schema Static Integrity Tests
# ----------------------------------------------------------------------------
def test_schema_defines_all_seven_3nf_tables_and_constraints():
    schema_sql = (ROOT_DIR / "sql" / "01_schema.sql").read_text(encoding="utf-8")
    expected_tables = [
        "stations",
        "trains",
        "train_classes",
        "train_schedules",
        "passengers",
        "bookings",
        "payments",
    ]
    for table in expected_tables:
        assert f"CREATE TABLE {table}" in schema_sql

    assert "PRIMARY KEY" in schema_sql
    assert "FOREIGN KEY" in schema_sql
    assert "ON DELETE RESTRICT" in schema_sql
    assert "CHECK (source_station_id <> destination_station_id)" in schema_sql
    assert "CHECK (seats_booked BETWEEN 1 AND 6)" in schema_sql
    assert "CREATE INDEX idx_trains_route" in schema_sql
    assert "CREATE INDEX idx_schedule_date_train" in schema_sql


def test_seed_and_queries_files_integrity():
    seed_sql = (ROOT_DIR / "sql" / "02_seed_data.sql").read_text(encoding="utf-8")
    for table in ["stations", "trains", "train_classes", "train_schedules", "passengers", "bookings", "payments"]:
        assert f"INSERT INTO {table}" in seed_sql

    queries_sql = (ROOT_DIR / "sql" / "03_queries.sql").read_text(encoding="utf-8")
    for keyword in ["INNER JOIN", "LEFT JOIN", "GROUP BY", "HAVING", "EXPLAIN", "START TRANSACTION", "FOR UPDATE"]:
        assert keyword in queries_sql


# ----------------------------------------------------------------------------
# 2. DB Utilities & Error Translation Tests
# ----------------------------------------------------------------------------
def test_translate_mysql_errors():
    dup_email = MySQLError(msg="Duplicate entry 'a@b.com' for key 'passengers.email'", errno=1062)
    fk_del = MySQLError(msg="Cannot delete or update a parent row", errno=1451)
    chk = MySQLError(msg="Check constraint violated", errno=3819)
    missing_db = MySQLError(msg="Unknown database", errno=1049)

    assert "email" in translate_mysql_error(dup_email).lower()
    assert "referenced" in translate_mysql_error(fk_del).lower()
    assert "check constraint" in translate_mysql_error(chk).lower()
    assert "init_db.py" in translate_mysql_error(missing_db)


def test_serialize_rows():
    rows = [{"fare": Decimal("2150.50"), "d": date(2026, 12, 15), "t": timedelta(hours=16, minutes=55)}]
    out = serialize_rows(rows)
    assert out == [{"fare": 2150.5, "d": "2026-12-15", "t": "16:55:00"}]


# ----------------------------------------------------------------------------
# 3. Flask Page & API Tests
# ----------------------------------------------------------------------------
def test_landing(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Book a ticket" in resp.data and b"How it works" in resp.data


def test_portal_renders_all_sections(client):
    resp = client.get("/portal")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    for section_id in ["view-book", "view-pnr", "view-manage", "view-schema", "view-sqllab"]:
        assert section_id in html


def test_stations_crud_and_fk_delete_error(client, monkeypatch):
    def handler(sql, params, cur):
        if sql.startswith("SELECT station_id, station_code"):
            return [{"station_id": 1, "station_code": "NDLS", "station_name": "New Delhi", "city": "Delhi", "state": "Delhi"}]
        if sql.startswith("INSERT INTO stations"):
            cur.lastrowid = 9
            cur.rowcount = 1
            return []
        if sql.startswith("DELETE FROM stations"):
            raise MySQLError(msg="Cannot delete parent row", errno=1451)
        return []

    monkeypatch.setattr(flask_app, "get_connection", lambda: FakeConnection(handler))

    res_get = client.get("/api/stations")
    assert res_get.status_code == 200
    assert res_get.get_json()[0]["station_code"] == "NDLS"

    res_bad = client.post("/api/stations", json={"station_code": "LKO"})
    assert res_bad.status_code == 400
    assert "Missing required field" in res_bad.get_json()["error"]

    res_post = client.post(
        "/api/stations",
        json={"station_code": "lko", "station_name": "Lucknow", "city": "Lucknow", "state": "UP"},
    )
    assert res_post.status_code == 201

    res_del = client.delete("/api/stations/1")
    assert res_del.status_code == 409
    assert "referenced" in res_del.get_json()["error"].lower()


def test_train_and_schedule_input_validations(client):
    res_same_station = client.post(
        "/api/trains",
        json={
            "train_number": "12001",
            "train_name": "Test Express",
            "train_type": "Express",
            "source_station_id": 1,
            "destination_station_id": 1,
            "departure_time": "08:00",
            "arrival_time": "14:00",
        },
    )
    assert res_same_station.status_code == 400
    assert "cannot be the same" in res_same_station.get_json()["error"]

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    res_past_date = client.post(
        "/api/schedules",
        json={"train_id": 1, "class_id": 1, "journey_date": yesterday},
    )
    assert res_past_date.status_code == 400
    assert "past date" in res_past_date.get_json()["error"]


def test_passenger_validation(client):
    res = client.post(
        "/api/passengers",
        json={"full_name": "Test", "email": "not-an-email", "phone": "9999999999", "age": 25, "gender": "Male"},
    )
    assert res.status_code == 400
    assert "valid email" in res.get_json()["error"]

    res_age = client.post(
        "/api/passengers",
        json={"full_name": "Test", "email": "test@example.com", "phone": "9999999999", "age": 150, "gender": "Male"},
    )
    assert res_age.status_code == 400


def test_cannot_book_after_departure_today(client, monkeypatch):
    def departed(sql, params, cur):
        assert "FOR UPDATE" in sql and "departure_at" in sql
        return [dict(status="Scheduled", available_seats=5,
                     departure_at=datetime.now(flask_app.IST).replace(hour=0, minute=0, second=0))]

    connection = FakeConnection(departed)
    monkeypatch.setattr(flask_app, "get_connection", lambda: connection)
    response = client.post("/api/bookings", json=dict(
        schedule_id=1, passenger_id=1, seats_booked=1, payment_mode="UPI"))
    assert response.status_code == 400 and "closed" in response.json["error"]
    assert connection.rolled_back and not connection.committed


def test_booking_overbooking_rolls_back_and_valid_booking_commits(client, monkeypatch):
    connections = []
    departure = datetime.now(flask_app.IST) + timedelta(days=1)

    def handler_insufficient(sql, params, cur):
        if "FOR UPDATE" in sql:
            return [{"schedule_id": 1, "departure_at": departure, "available_seats": 1, "status": "Scheduled", "base_fare": Decimal("1000.00")}]
        return []

    def make_conn_insufficient():
        c = FakeConnection(handler_insufficient)
        connections.append(c)
        return c

    monkeypatch.setattr(flask_app, "get_connection", make_conn_insufficient)
    res_fail = client.post(
        "/api/bookings",
        json={"schedule_id": 1, "passenger_id": 1, "seats_booked": 3, "payment_mode": "UPI"},
    )
    assert res_fail.status_code == 409
    assert "Only 1 seat(s) available" in res_fail.get_json()["error"]
    assert connections[-1].started_tx is True
    assert connections[-1].rolled_back is True
    assert connections[-1].committed is False

    # Now test successful atomic booking
    def handler_ok(sql, params, cur):
        if "FOR UPDATE" in sql:
            return [{"schedule_id": 1, "departure_at": departure, "available_seats": 5, "status": "Scheduled", "class_code":"SL","train_type":"Express","base_fare": Decimal("1000.00")}]
        if "SELECT passenger_id FROM passengers" in sql:
            return [{"passenger_id": 1}]
        if "UPDATE train_schedules" in sql:
            cur.rowcount = 1
            return []
        if "INSERT INTO bookings" in sql:
            cur.lastrowid = 10
            cur.rowcount = 1
            return []
        if "INSERT INTO payments" in sql:
            cur.lastrowid = 10
            cur.rowcount = 1
            return []
        if "FROM bookings b" in sql:
            return [{
                "booking_id": 10,
                "pnr_number": params[0],
                "seats_booked": 2,
                "total_fare": Decimal("2051.80"),
                "booking_status": "Confirmed",
                "booking_date": date.today(),
                "passenger_name": "Aarav Sharma",
                "passenger_age": 24,
                "passenger_gender": "Male",
                "train_number": "12951",
                "train_name": "Mumbai Rajdhani",
                "source_code": "NDLS",
                "destination_code": "BCT",
                "journey_date": date.today() + timedelta(days=1),
                "class_code": "3A",
                "payment_mode": "UPI",
                "payment_status": "Success",
                "transaction_ref": "TXN1234567",
            }]
        return []

    def make_conn_ok():
        c = FakeConnection(handler_ok)
        connections.append(c)
        return c

    monkeypatch.setattr(flask_app, "get_connection", make_conn_ok)
    res_ok = client.post(
        "/api/bookings",
        json={"schedule_id": 1, "passenger_id": 1, "seats_booked": 2, "payment_mode": "UPI"},
    )
    assert res_ok.status_code == 201
    ticket = res_ok.get_json()
    assert ticket["booking_status"] == "Confirmed"
    assert ticket["total_fare"] == 2051.8
    assert connections[-2].committed is True


def test_cancel_booking_double_cancel_guard_and_refund(client, monkeypatch):
    def handler_already_cancelled(sql, params, cur):
        if "FOR UPDATE" in sql:
            return [{"booking_id": 6, "schedule_id": 3, "seats_booked": 1, "booking_status": "Cancelled"}]
        return []

    monkeypatch.setattr(flask_app, "get_connection", lambda: FakeConnection(handler_already_cancelled))
    res_dup = client.post("/api/bookings/cancel/PNR1002006", json={})
    assert res_dup.status_code == 409
    assert "already been cancelled" in res_dup.get_json()["error"]

    executed_sqls = []

    def handler_cancel_ok(sql, params, cur):
        executed_sqls.append(sql)
        if "FOR UPDATE" in sql:
            return [{"booking_id": 1, "schedule_id": 1, "seats_booked": 3, "booking_status": "Confirmed"}]
        if "FROM bookings b" in sql:
            return [{"booking_id": 1, "pnr_number": "PNR1002001", "booking_status": "Cancelled", "payment_status": "Refunded"}]
        return []

    conn = FakeConnection(handler_cancel_ok)
    monkeypatch.setattr(flask_app, "get_connection", lambda: conn)
    res_ok = client.post("/api/bookings/cancel/PNR1002001", json={})
    assert res_ok.status_code == 200
    assert res_ok.get_json()["payment_status"] == "Refunded"
    assert any("available_seats = available_seats + %s" in s for s in executed_sqls)
    assert conn.committed is True


def test_sql_reports_endpoints(client, monkeypatch):
    res_list = client.get("/api/reports/queries")
    assert res_list.status_code == 200
    keys = [q["key"] for q in res_list.get_json()]
    assert "route_join" in keys and "explain_index" in keys

    res_404 = client.get("/api/reports/queries/unknown_key")
    assert res_404.status_code == 404

    monkeypatch.setattr(
        flask_app,
        "get_connection",
        lambda: FakeConnection(lambda sql, params, cur: [{"station_code": "PNBE", "city": "Patna"}]),
    )
    res_run = client.get("/api/reports/queries/unused_stations")
    assert res_run.status_code == 200
    data = res_run.get_json()
    assert data["columns"] == ["station_code", "city"]
    assert data["rows"] == [{"station_code": "PNBE", "city": "Patna"}]
