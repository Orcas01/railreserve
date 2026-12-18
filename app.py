"""
Railway Reservation Management System - Flask Backend
Exposes clean REST APIs using explicit parameterized MySQL queries covering
JOINs, aggregates, subqueries, constraints, and ACID transactions.
"""

import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from mysql.connector import Error as MySQLError

import auth
from fares import price
from delivery import email_admin, setup_gmail
from passenger import passenger, init_portal
from passenger_repository import restore_places, PNR_DETAILS_SQL, departure_closed
from db import DatabaseError, get_connection, serialize_rows, translate_mysql_error

app = Flask(__name__)
auth.configure(app)
app.register_blueprint(passenger)
app.register_blueprint(email_admin)
app.cli.add_command(setup_gmail)
app.cli.add_command(init_portal)

IST = timezone(timedelta(hours=5, minutes=30))
VALID_TRAIN_TYPES = {"Rajdhani", "Shatabdi", "Express", "Superfast", "Local"}
VALID_CLASSES = {"SL", "3A", "2A", "1A", "CC"}
VALID_SCHEDULE_STATUS = {"Scheduled", "Delayed", "Cancelled"}
VALID_GENDERS = {"Male", "Female", "Other"}
VALID_PAYMENT_MODES = {"UPI", "Credit Card", "Debit Card", "Net Banking"}

REPORT_QUERIES = {
    "route_join": {
        "title": "1. Route Search (Multi-Table INNER JOIN + Aliases)",
        "description": "Joins the stations table twice (src & dst) alongside trains, classes, and schedules.",
        "sql": """
            SELECT
                t.train_number,
                t.train_name,
                t.train_type,
                src.station_code AS from_station,
                dst.station_code AS to_station,
                tc.class_code,
                tc.base_fare,
                ts.journey_date,
                ts.available_seats,
                ts.status
            FROM train_schedules ts
            INNER JOIN trains t         ON ts.train_id = t.train_id
            INNER JOIN train_classes tc ON ts.class_id = tc.class_id
            INNER JOIN stations src     ON t.source_station_id = src.station_id
            INNER JOIN stations dst     ON t.destination_station_id = dst.station_id
            WHERE ts.journey_date >= CURDATE()
            ORDER BY ts.journey_date, t.departure_time
        """.strip(),
    },
    "revenue_aggregate": {
        "title": "2. Revenue Per Train (GROUP BY + HAVING + Aggregates)",
        "description": "Uses COUNT, SUM, and HAVING to summarize Confirmed ticket revenue per train.",
        "sql": """
            SELECT
                t.train_number,
                t.train_name,
                COUNT(b.booking_id) AS confirmed_bookings,
                COALESCE(SUM(b.seats_booked), 0) AS seats_sold,
                COALESCE(SUM(b.total_fare), 0.00) AS total_revenue
            FROM trains t
            INNER JOIN train_schedules ts ON t.train_id = ts.train_id
            INNER JOIN bookings b         ON ts.schedule_id = b.schedule_id
            WHERE b.booking_status = 'Confirmed'
            GROUP BY t.train_id, t.train_number, t.train_name
            HAVING total_revenue > 1000
            ORDER BY total_revenue DESC
        """.strip(),
    },
    "occupancy": {
        "title": "3. Schedule Occupancy % (Derived Calculation)",
        "description": "Calculates booked seats and occupancy percentage across scheduled runs.",
        "sql": """
            SELECT
                t.train_number,
                t.train_name,
                tc.class_code,
                ts.journey_date,
                tc.total_seats,
                ts.available_seats,
                (tc.total_seats - ts.available_seats) AS booked_seats,
                ROUND(((tc.total_seats - ts.available_seats) * 100.0) / tc.total_seats, 2) AS occupancy_pct
            FROM train_schedules ts
            INNER JOIN trains t         ON ts.train_id = t.train_id
            INNER JOIN train_classes tc ON ts.class_id = tc.class_id
            ORDER BY occupancy_pct DESC, ts.journey_date ASC
        """.strip(),
    },
    "above_avg_subquery": {
        "title": "4. Trains Above Average Revenue (Nested Subquery)",
        "description": "Compares each train's revenue against the average train revenue using a subquery.",
        "sql": """
            SELECT
                t.train_number,
                t.train_name,
                SUM(b.total_fare) AS train_revenue
            FROM trains t
            INNER JOIN train_schedules ts ON t.train_id = ts.train_id
            INNER JOIN bookings b         ON ts.schedule_id = b.schedule_id
            WHERE b.booking_status = 'Confirmed'
            GROUP BY t.train_id, t.train_number, t.train_name
            HAVING SUM(b.total_fare) > (
                SELECT AVG(sub.rev)
                FROM (
                    SELECT SUM(b2.total_fare) AS rev
                    FROM train_schedules ts2
                    INNER JOIN bookings b2 ON ts2.schedule_id = b2.schedule_id
                    WHERE b2.booking_status = 'Confirmed'
                    GROUP BY ts2.train_id
                ) AS sub
            )
        """.strip(),
    },
    "frequent_passengers": {
        "title": "5. Frequent Passengers >1 Booking (Correlated Subquery)",
        "description": "Uses a correlated subquery to count bookings per passenger.",
        "sql": """
            SELECT
                p.passenger_id,
                p.full_name,
                p.email,
                (
                    SELECT COUNT(*)
                    FROM bookings b
                    WHERE b.passenger_id = p.passenger_id
                ) AS total_bookings
            FROM passengers p
            WHERE (
                SELECT COUNT(*)
                FROM bookings b
                WHERE b.passenger_id = p.passenger_id
            ) > 1
            ORDER BY total_bookings DESC
        """.strip(),
    },
    "unused_stations": {
        "title": "6. Stations With No Departing Trains (LEFT JOIN + IS NULL)",
        "description": "Identifies stations without any scheduled departure.",
        "sql": """
            SELECT
                s.station_id,
                s.station_code,
                s.station_name,
                s.city,
                s.state
            FROM stations s
            LEFT JOIN trains t ON s.station_id = t.source_station_id
            WHERE t.train_id IS NULL
        """.strip(),
    },
    "explain_index": {
        "title": "7. Query Optimization Plan (EXPLAIN + idx_trains_route)",
        "description": "Verifies MySQL uses composite index idx_trains_route instead of full table scan.",
        "sql": """
            EXPLAIN
            SELECT t.train_number, t.train_name, t.departure_time
            FROM trains t
            WHERE t.source_station_id = 1
              AND t.destination_station_id = 2
        """.strip(),
    },
}


def api_handler(fn):
    """Wrap API routes with unified JSON validation and MySQL error handling."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except DatabaseError as exc:
            return jsonify({"error": exc.message}), exc.status_code
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except MySQLError as exc:
            msg = translate_mysql_error(exc)
            errno = getattr(exc, "errno", None)
            status = 409 if errno in (1062, 1451) else 400
            return jsonify({"error": msg}), status
        except Exception as exc:
            return jsonify({"error": f"Unexpected server error: {exc}"}), 500

    return wrapper


def require_fields(data: dict | None, fields: list[str]) -> dict:
    """Ensure JSON payload exists and all required fields are non-empty."""
    if not isinstance(data, dict):
        raise ValueError("Invalid JSON request body.")
    missing = [f for f in fields if data.get(f) is None or str(data.get(f)).strip() == ""]
    if missing:
        raise ValueError(f"Missing required field(s): {', '.join(missing)}.")
    return data


def parse_positive_int(value, label: str, minimum: int = 1, maximum: int | None = None) -> int:
    """Parse and range-check an integer field."""
    try:
        num = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a whole number.") from exc
    if num < minimum or (maximum is not None and num > maximum):
        bound = f"between {minimum} and {maximum}" if maximum is not None else f">= {minimum}"
        raise ValueError(f"{label} must be {bound}.")
    return num


def parse_positive_float(value, label: str) -> float:
    """Parse a strictly positive decimal value."""
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a valid number.") from exc
    if num <= 0:
        raise ValueError(f"{label} must be greater than 0.")
    return round(num, 2)


def validate_email(email: str) -> str:
    cleaned = email.strip()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def validate_phone(phone: str) -> str:
    cleaned = phone.strip()
    if not re.match(r"^[0-9+\-\s]{7,15}$", cleaned):
        raise ValueError("Phone number must be 7 to 15 digits.")
    return cleaned


def generate_code(prefix: str, length: int = 7) -> str:
    """Generate a readable unique reference like PNR4829104 or TXN8392011."""
    digits = "".join(str(secrets.randbelow(10)) for _ in range(length))
    return f"{prefix}{digits}"


def run_query(sql: str, params: tuple = (), fetch: str = "all"):
    """Execute a read query safely and close the connection."""
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(sql, params)
        if fetch == "one":
            row = cursor.fetchone()
            return serialize_rows([row])[0] if row else None
        rows = cursor.fetchall()
        return serialize_rows(rows)
    finally:
        conn.close()


def run_write(sql: str, params: tuple = ()) -> tuple[int, int]:
    """Execute a single INSERT/UPDATE/DELETE statement and commit."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        conn.commit()
        return cursor.rowcount, cursor.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ----------------------------------------------------------------------------
# Page Routes
# ----------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("landing.html", contact=os.getenv(
        "CONTACT_URL", "https://github.com/sarthakk-10/railreserve/issues"
    ))


@app.route("/login")
def login():
    if session.get("account_id") and "counter" not in request.args:
        return redirect(url_for("portal"))
    return render_template("login.html")


@app.route("/portal")
def portal():
    if g.account["role"] == "passenger":
        return render_template("passenger.html")
    return render_template("index.html", admin=True)


@app.route("/api/health")
@api_handler
def health():
    row = run_query("SELECT 1 AS ok", fetch="one")
    return jsonify({"status": "connected", "db": row})


@app.route("/api/stats")
@api_handler
def get_stats():
    stats = run_query(
        """
        SELECT
            (SELECT COUNT(*) FROM stations) AS total_stations,
            (SELECT COUNT(*) FROM trains) AS total_trains,
            (SELECT COUNT(DISTINCT s.train_id,s.journey_date) FROM train_schedules s JOIN trains t USING(train_id)
             WHERE s.status<>'Cancelled' AND TIMESTAMP(s.journey_date,t.departure_time)>UTC_TIMESTAMP()+INTERVAL 330 MINUTE) AS upcoming_schedules,
            (SELECT COUNT(*) FROM passengers) AS total_passengers,
            (SELECT COUNT(*) FROM bookings WHERE booking_status = 'Confirmed') AS confirmed_bookings,
            (SELECT COALESCE(SUM(total_fare), 0.00) FROM bookings WHERE booking_status = 'Confirmed') AS total_revenue
        """,
        fetch="one",
    )
    return jsonify(stats)


# ----------------------------------------------------------------------------
# 1. STATIONS CRUD
# ----------------------------------------------------------------------------
@app.route("/api/stations", methods=["GET"])
@api_handler
def list_stations():
    rows = run_query(
        "SELECT station_id, station_code, station_name, city, state "
        "FROM stations ORDER BY station_code"
    )
    return jsonify(rows)


@app.route("/api/stations", methods=["POST"])
@api_handler
def create_station():
    data = require_fields(
        request.get_json(silent=True),
        ["station_code", "station_name", "city", "state"],
    )
    code = data["station_code"].strip().upper()
    if len(code) > 10:
        raise ValueError("Station code must be at most 10 characters.")
    _, new_id = run_write(
        "INSERT INTO stations (station_code, station_name, city, state) VALUES (%s, %s, %s, %s)",
        (code, data["station_name"].strip(), data["city"].strip(), data["state"].strip()),
    )
    created = run_query(
        "SELECT station_id, station_code, station_name, city, state FROM stations WHERE station_id = %s",
        (new_id,),
        fetch="one",
    )
    return jsonify(created), 201


@app.route("/api/stations/<int:station_id>", methods=["PUT"])
@api_handler
def update_station(station_id: int):
    data = require_fields(
        request.get_json(silent=True),
        ["station_code", "station_name", "city", "state"],
    )
    code = data["station_code"].strip().upper()
    rowcount, _ = run_write(
        """
        UPDATE stations
        SET station_code = %s, station_name = %s, city = %s, state = %s
        WHERE station_id = %s
        """,
        (code, data["station_name"].strip(), data["city"].strip(), data["state"].strip(), station_id),
    )
    if rowcount == 0:
        exists = run_query("SELECT station_id FROM stations WHERE station_id = %s", (station_id,), fetch="one")
        if not exists:
            return jsonify({"error": "Station not found."}), 404
    updated = run_query(
        "SELECT station_id, station_code, station_name, city, state FROM stations WHERE station_id = %s",
        (station_id,),
        fetch="one",
    )
    return jsonify(updated)


@app.route("/api/stations/<int:station_id>", methods=["DELETE"])
@api_handler
def delete_station(station_id: int):
    rowcount, _ = run_write("DELETE FROM stations WHERE station_id = %s", (station_id,))
    if rowcount == 0:
        return jsonify({"error": "Station not found."}), 404
    return jsonify({"message": "Station deleted successfully."})


# ----------------------------------------------------------------------------
# 2. TRAINS & TRAIN CLASSES CRUD
# ----------------------------------------------------------------------------
@app.route("/api/trains", methods=["GET"])
@api_handler
def list_trains():
    rows = run_query(
        """
        SELECT
            t.train_id,
            t.train_number,
            t.train_name,
            t.train_type,
            t.source_station_id,
            src.station_code AS source_code,
            src.station_name AS source_name,
            t.destination_station_id,
            dst.station_code AS destination_code,
            dst.station_name AS destination_name,
            t.departure_time,
            t.arrival_time
        FROM trains t
        INNER JOIN stations src ON t.source_station_id = src.station_id
        INNER JOIN stations dst ON t.destination_station_id = dst.station_id
        ORDER BY t.train_number
        """
    )
    classes = run_query(
        "SELECT class_id, train_id, class_code, total_seats, base_fare "
        "FROM train_classes ORDER BY train_id, class_code"
    )
    class_map: dict[int, list[dict]] = {}
    for cls in classes:
        class_map.setdefault(cls["train_id"], []).append(cls)
    for train in rows:
        train["classes"] = class_map.get(train["train_id"], [])
    return jsonify(rows)


@app.route("/api/trains", methods=["POST"])
@api_handler
def create_train():
    data = require_fields(
        request.get_json(silent=True),
        [
            "train_number",
            "train_name",
            "train_type",
            "source_station_id",
            "destination_station_id",
            "departure_time",
            "arrival_time",
        ],
    )
    train_type = data["train_type"].strip()
    if train_type not in VALID_TRAIN_TYPES:
        raise ValueError(f"train_type must be one of: {', '.join(sorted(VALID_TRAIN_TYPES))}.")

    src_id = parse_positive_int(data["source_station_id"], "Source station")
    dst_id = parse_positive_int(data["destination_station_id"], "Destination station")
    if src_id == dst_id:
        raise ValueError("Source station and destination station cannot be the same.")

    conn = get_connection()
    try:
        conn.start_transaction()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            INSERT INTO trains (
                train_number, train_name, train_type,
                source_station_id, destination_station_id,
                departure_time, arrival_time
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                data["train_number"].strip().upper(),
                data["train_name"].strip(),
                train_type,
                src_id,
                dst_id,
                data["departure_time"].strip(),
                data["arrival_time"].strip(),
            ),
        )
        train_id = cursor.lastrowid

        # Optional initial class setup when creating a train from the UI
        classes = data.get("classes") or []
        for item in classes:
            code = str(item.get("class_code", "")).strip().upper()
            if code not in VALID_CLASSES:
                raise ValueError(f"Invalid class_code '{code}'.")
            total_seats = parse_positive_int(item.get("total_seats"), f"{code} total_seats")
            base_fare = parse_positive_float(item.get("base_fare"), f"{code} base_fare")
            cursor.execute(
                """
                INSERT INTO train_classes (train_id, class_code, total_seats, base_fare)
                VALUES (%s, %s, %s, %s)
                """,
                (train_id, code, total_seats, base_fare),
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({"message": "Train created successfully.", "train_id": train_id}), 201


@app.route("/api/trains/<int:train_id>", methods=["PUT"])
@api_handler
def update_train(train_id: int):
    data = require_fields(
        request.get_json(silent=True),
        [
            "train_number",
            "train_name",
            "train_type",
            "source_station_id",
            "destination_station_id",
            "departure_time",
            "arrival_time",
        ],
    )
    train_type = data["train_type"].strip()
    if train_type not in VALID_TRAIN_TYPES:
        raise ValueError(f"train_type must be one of: {', '.join(sorted(VALID_TRAIN_TYPES))}.")
    src_id = parse_positive_int(data["source_station_id"], "Source station")
    dst_id = parse_positive_int(data["destination_station_id"], "Destination station")
    if src_id == dst_id:
        raise ValueError("Source station and destination station cannot be the same.")

    rowcount, _ = run_write(
        """
        UPDATE trains
        SET train_number = %s,
            train_name = %s,
            train_type = %s,
            source_station_id = %s,
            destination_station_id = %s,
            departure_time = %s,
            arrival_time = %s
        WHERE train_id = %s
        """,
        (
            data["train_number"].strip().upper(),
            data["train_name"].strip(),
            train_type,
            src_id,
            dst_id,
            data["departure_time"].strip(),
            data["arrival_time"].strip(),
            train_id,
        ),
    )
    if rowcount == 0:
        exists = run_query("SELECT train_id FROM trains WHERE train_id = %s", (train_id,), fetch="one")
        if not exists:
            return jsonify({"error": "Train not found."}), 404
    return jsonify({"message": "Train updated successfully."})


@app.route("/api/trains/<int:train_id>", methods=["DELETE"])
@api_handler
def delete_train(train_id: int):
    rowcount, _ = run_write("DELETE FROM trains WHERE train_id = %s", (train_id,))
    if rowcount == 0:
        return jsonify({"error": "Train not found."}), 404
    return jsonify({"message": "Train deleted successfully."})


@app.route("/api/train-classes", methods=["POST"])
@api_handler
def create_train_class():
    data = require_fields(
        request.get_json(silent=True),
        ["train_id", "class_code", "total_seats", "base_fare"],
    )
    train_id = parse_positive_int(data["train_id"], "Train")
    code = data["class_code"].strip().upper()
    if code not in VALID_CLASSES:
        raise ValueError(f"class_code must be one of: {', '.join(sorted(VALID_CLASSES))}.")
    total_seats = parse_positive_int(data["total_seats"], "Total seats")
    base_fare = parse_positive_float(data["base_fare"], "Base fare")

    _, class_id = run_write(
        """
        INSERT INTO train_classes (train_id, class_code, total_seats, base_fare)
        VALUES (%s, %s, %s, %s)
        """,
        (train_id, code, total_seats, base_fare),
    )
    return jsonify({"message": "Train class added.", "class_id": class_id}), 201


# ----------------------------------------------------------------------------
# 3. TRAIN SCHEDULES (SEARCH + CRUD)
# ----------------------------------------------------------------------------
@app.route("/api/schedules", methods=["GET"])
@api_handler
def list_schedules():
    return jsonify(schedule_rows(request.args))


@app.get("/api/timetable")
def timetable():
    """Public trip planning uses railway data only. Bookings stay behind authentication."""
    now = datetime.now(IST)
    try:
        stations = run_query(
            "SELECT station_id, station_code, station_name, city FROM stations ORDER BY city"
        )
        routes = run_query("""
            SELECT t.train_id, t.train_number, t.train_name, t.source_station_id,
                   t.destination_station_id, t.departure_time, t.arrival_time,
                   MIN(tc.base_fare) AS starting_fare
            FROM trains t JOIN train_classes tc ON tc.train_id = t.train_id
            GROUP BY t.train_id, t.train_number, t.train_name, t.source_station_id,
                     t.destination_station_id, t.departure_time, t.arrival_time
            ORDER BY t.train_number
        """)
        departures = schedule_rows({}, upcoming=now)
    except (DatabaseError, MySQLError):
        return jsonify(error="Timetable unavailable. Try again shortly."), 503
    return jsonify(stations=stations, routes=routes, departures=departures,
                   today=now.date().isoformat(), updated=now.isoformat())


def schedule_rows(filters, upcoming=None):
    source_id = filters.get("source_id")
    destination_id = filters.get("destination_id")
    journey_date = filters.get("journey_date")
    class_code = filters.get("class_code")
    only_available = filters.get("only_available") == "true"

    conditions = ["1=1"]
    params = []

    if upcoming:
        conditions.append("(ts.journey_date > %s OR (ts.journey_date = %s AND t.departure_time > %s))")
        params.extend([upcoming.date(), upcoming.date(), upcoming.strftime("%H:%M:%S")])
    if source_id:
        conditions.append("t.source_station_id = %s")
        params.append(parse_positive_int(source_id, "Source station"))
    if destination_id:
        conditions.append("t.destination_station_id = %s")
        params.append(parse_positive_int(destination_id, "Destination station"))
    if journey_date:
        conditions.append("ts.journey_date = %s")
        params.append(journey_date.strip())
    if class_code:
        conditions.append("tc.class_code = %s")
        params.append(class_code.strip().upper())
    if only_available:
        conditions.append("ts.available_seats > 0 AND ts.status <> 'Cancelled'")

    sql = f"""
        SELECT
            ts.schedule_id,
            ts.train_id,
            ts.class_id,
            t.train_number,
            t.train_name,
            t.train_type,
            src.station_id   AS source_station_id,
            src.station_code AS source_code,
            src.city         AS source_city,
            dst.station_id   AS destination_station_id,
            dst.station_code AS destination_code,
            dst.city         AS destination_city,
            t.departure_time,
            t.arrival_time,
            tc.class_code,
            tc.total_seats,
            tc.base_fare,
            ts.journey_date,
            ts.available_seats AS unreserved,
            f.reservation, f.superfast, f.convenience, f.gst,
            GREATEST(0,ts.available_seats - (SELECT COALESCE(SUM(h.quantity),0) FROM seat_holds h
              WHERE h.schedule_id=ts.schedule_id AND h.state='active'
              AND h.expires_at>UTC_TIMESTAMP(6))) AS available_seats,
            ts.status
        FROM train_schedules ts
        INNER JOIN trains t         ON ts.train_id = t.train_id
        INNER JOIN train_classes tc ON ts.class_id = tc.class_id
        INNER JOIN stations src     ON t.source_station_id = src.station_id
        INNER JOIN stations dst     ON t.destination_station_id = dst.station_id
        LEFT JOIN fare_components f ON f.schedule_id=ts.schedule_id AND f.quota=''
        WHERE {' AND '.join(conditions)}
        ORDER BY ts.journey_date ASC, t.departure_time ASC
    """
    results=run_query(sql, tuple(params))
    if upcoming or g.account["role"]=="admin":
        for row in results:
            row["prices"] = {mode:[price(row,n,mode)["total"] for n in range(1,7)] for mode in ("UPI","regular")}
    return results


@app.route("/api/schedules", methods=["POST"])
@api_handler
def create_schedule():
    data = require_fields(
        request.get_json(silent=True),
        ["train_id", "class_id", "journey_date"],
    )
    train_id = parse_positive_int(data["train_id"], "Train")
    class_id = parse_positive_int(data["class_id"], "Class")
    journey_date_str = data["journey_date"].strip()
    try:
        j_date = datetime.strptime(journey_date_str, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("journey_date must be in YYYY-MM-DD format.") from exc
    if j_date < datetime.now(IST).date():
        raise ValueError("Cannot create a schedule for a past date.")

    cls_row = run_query(
        "SELECT class_id, total_seats FROM train_classes WHERE class_id = %s AND train_id = %s",
        (class_id, train_id),
        fetch="one",
    )
    if not cls_row:
        raise ValueError("Selected class does not belong to the chosen train.")

    avail = data.get("available_seats")
    available_seats = (
        cls_row["total_seats"]
        if avail is None or str(avail).strip() == ""
        else parse_positive_int(avail, "Available seats", minimum=0, maximum=cls_row["total_seats"])
    )
    status = (data.get("status") or "Scheduled").strip()
    if status not in VALID_SCHEDULE_STATUS:
        raise ValueError(f"status must be one of: {', '.join(sorted(VALID_SCHEDULE_STATUS))}.")

    _, schedule_id = run_write(
        """
        INSERT INTO train_schedules (train_id, class_id, journey_date, available_seats, status)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (train_id, class_id, journey_date_str, available_seats, status),
    )
    return jsonify({"message": "Schedule created successfully.", "schedule_id": schedule_id}), 201


@app.route("/api/schedules/<int:schedule_id>", methods=["PUT"])
@api_handler
def update_schedule(schedule_id: int):
    data = require_fields(
        request.get_json(silent=True),
        ["available_seats", "status"],
    )
    status = data["status"].strip()
    if status not in VALID_SCHEDULE_STATUS:
        raise ValueError(f"status must be one of: {', '.join(sorted(VALID_SCHEDULE_STATUS))}.")
    available_seats = parse_positive_int(data["available_seats"], "Available seats", minimum=0)

    rowcount, _ = run_write(
        "UPDATE train_schedules SET available_seats = %s, status = %s WHERE schedule_id = %s",
        (available_seats, status, schedule_id),
    )
    if rowcount == 0:
        exists = run_query("SELECT schedule_id FROM train_schedules WHERE schedule_id = %s", (schedule_id,), fetch="one")
        if not exists:
            return jsonify({"error": "Schedule not found."}), 404
    return jsonify({"message": "Schedule updated successfully."})


@app.route("/api/schedules/<int:schedule_id>", methods=["DELETE"])
@api_handler
def delete_schedule(schedule_id: int):
    rowcount, _ = run_write("DELETE FROM train_schedules WHERE schedule_id = %s", (schedule_id,))
    if rowcount == 0:
        return jsonify({"error": "Schedule not found."}), 404
    return jsonify({"message": "Schedule deleted successfully."})


# ----------------------------------------------------------------------------
# 4. PASSENGERS CRUD
# ----------------------------------------------------------------------------
@app.route("/api/passengers", methods=["GET"])
@api_handler
def list_passengers():
    rows = run_query(
        """
        SELECT passenger_id, full_name, email, phone, age, gender, created_at
        FROM passengers
        ORDER BY passenger_id DESC
        """
    )
    return jsonify(rows)


@app.route("/api/passengers", methods=["POST"])
@api_handler
def create_passenger():
    data = require_fields(
        request.get_json(silent=True),
        ["full_name", "email", "phone", "age", "gender"],
    )
    email = validate_email(data["email"])
    phone = validate_phone(data["phone"])
    age = parse_positive_int(data["age"], "Age", minimum=1, maximum=120)
    gender = data["gender"].strip()
    if gender not in VALID_GENDERS:
        raise ValueError("Gender must be Male, Female, or Other.")

    _, passenger_id = run_write(
        "INSERT INTO passengers (full_name, email, phone, age, gender) VALUES (%s, %s, %s, %s, %s)",
        (data["full_name"].strip(), email, phone, age, gender),
    )
    created = run_query(
        "SELECT passenger_id, full_name, email, phone, age, gender, created_at "
        "FROM passengers WHERE passenger_id = %s",
        (passenger_id,),
        fetch="one",
    )
    return jsonify(created), 201


@app.route("/api/passengers/<int:passenger_id>", methods=["PUT"])
@api_handler
def update_passenger(passenger_id: int):
    data = require_fields(
        request.get_json(silent=True),
        ["full_name", "email", "phone", "age", "gender"],
    )
    email = validate_email(data["email"])
    phone = validate_phone(data["phone"])
    age = parse_positive_int(data["age"], "Age", minimum=1, maximum=120)
    gender = data["gender"].strip()
    if gender not in VALID_GENDERS:
        raise ValueError("Gender must be Male, Female, or Other.")

    rowcount, _ = run_write(
        """
        UPDATE passengers
        SET full_name = %s, email = %s, phone = %s, age = %s, gender = %s
        WHERE passenger_id = %s
        """,
        (data["full_name"].strip(), email, phone, age, gender, passenger_id),
    )
    if rowcount == 0:
        exists = run_query("SELECT passenger_id FROM passengers WHERE passenger_id = %s", (passenger_id,), fetch="one")
        if not exists:
            return jsonify({"error": "Passenger not found."}), 404
    updated = run_query(
        "SELECT passenger_id, full_name, email, phone, age, gender, created_at "
        "FROM passengers WHERE passenger_id = %s",
        (passenger_id,),
        fetch="one",
    )
    return jsonify(updated)


@app.route("/api/passengers/<int:passenger_id>", methods=["DELETE"])
@api_handler
def delete_passenger(passenger_id: int):
    rowcount, _ = run_write("DELETE FROM passengers WHERE passenger_id = %s", (passenger_id,))
    if rowcount == 0:
        return jsonify({"error": "Passenger not found."}), 404
    return jsonify({"message": "Passenger deleted successfully."})


# ----------------------------------------------------------------------------
# 5. BOOKINGS & PAYMENTS (ATOMIC TRANSACTIONS + EDGE-CASE GUARDS)
# ----------------------------------------------------------------------------
def booking_scope(pnr):
    """Apply the same ownership test to lookup and locked cancellation reads."""
    if g.account["role"] == "passenger":
        return "b.pnr_number = %s AND b.passenger_id = %s", (pnr, g.account["passenger_id"])
    return "b.pnr_number = %s", (pnr,)


@app.route("/api/bookings", methods=["GET"])
@api_handler
def list_bookings():
    clauses, params = [], []
    if g.account["role"] == "passenger":
        clauses.append("b.passenger_id = %s")
        params.append(g.account["passenger_id"])
    if status := request.args.get("status"):
        clauses.append("b.booking_status = %s")
        params.append(status.strip())
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = run_query(PNR_DETAILS_SQL + where + " ORDER BY b.booking_id DESC", tuple(params))
    return jsonify(rows)


@app.route("/api/bookings/pnr/<string:pnr>", methods=["GET"])
@api_handler
def lookup_pnr(pnr: str):
    condition, params = booking_scope(pnr.strip().upper())
    row = run_query(PNR_DETAILS_SQL + " WHERE " + condition, params, fetch="one")
    if not row:
        return jsonify({"error": f"No ticket found with PNR '{pnr.strip().upper()}'."}), 404
    return jsonify(row)


@app.route("/api/bookings", methods=["POST"])
@api_handler
def create_booking():
    """
    Book tickets inside a single ACID transaction with row locking (FOR UPDATE)
    to prevent overbooking when concurrent requests arrive.
    """
    data = require_fields(
        request.get_json(silent=True),
        ["schedule_id", "seats_booked", "payment_mode"],
    )
    schedule_id = parse_positive_int(data["schedule_id"], "Schedule")
    seats_booked = parse_positive_int(data["seats_booked"], "Seats booked", minimum=1, maximum=6)
    if not isinstance(data["payment_mode"], str):
        raise ValueError("Choose a payment method.")
    payment_mode = data["payment_mode"].strip()
    if payment_mode not in VALID_PAYMENT_MODES:
        raise ValueError(f"payment_mode must be one of: {', '.join(sorted(VALID_PAYMENT_MODES))}.")

    passenger_id = data.get("passenger_id")
    new_passenger = data.get("new_passenger")
    if g.account["role"] == "passenger":
        if new_passenger or (passenger_id and str(passenger_id) != str(g.account["passenger_id"])):
            return jsonify(error="You can only book for your own account."), 403
        return jsonify(error="Complete passenger checkout from the review screen."), 409
    if not passenger_id and not new_passenger:
        raise ValueError("Select an existing passenger or enter new passenger details.")

    if passenger_id:
        passenger_id = parse_positive_int(passenger_id, "Passenger")
    else:
        require_fields(new_passenger, ["full_name", "email", "phone", "age", "gender"])
        new_email = validate_email(new_passenger["email"])
        new_phone = validate_phone(new_passenger["phone"])
        new_age = parse_positive_int(new_passenger["age"], "Age", minimum=1, maximum=120)
        new_gender = new_passenger["gender"].strip()
        if new_gender not in VALID_GENDERS:
            raise ValueError("Gender must be Male, Female, or Other.")

    conn = get_connection()
    try:
        conn.start_transaction()
        cursor = conn.cursor(dictionary=True)

        # Lock the schedule row so two concurrent users cannot overbook
        cursor.execute(
            """
            SELECT ts.schedule_id, ts.status, tc.base_fare, tc.class_code,t.train_type,
                   f.reservation,f.superfast,f.gst,f.convenience,
                   EXISTS(SELECT 1 FROM schedule_coaches sc WHERE sc.schedule_id=ts.schedule_id)
                   OR EXISTS(SELECT 1 FROM quota_inventory q WHERE q.schedule_id=ts.schedule_id) AS managed,
                   ts.available_seats - (SELECT COALESCE(SUM(h.quantity),0) FROM seat_holds h
                   WHERE h.schedule_id=ts.schedule_id AND h.state='active'
                   AND h.expires_at>UTC_TIMESTAMP(6)) AS available_seats,
                   TIMESTAMP(ts.journey_date, t.departure_time) AS departure_at
            FROM train_schedules ts
            INNER JOIN train_classes tc ON ts.class_id = tc.class_id
            INNER JOIN trains t ON ts.train_id = t.train_id
            LEFT JOIN fare_components f ON f.schedule_id=ts.schedule_id AND f.quota=''
            WHERE ts.schedule_id = %s
            FOR UPDATE
            """,
            (schedule_id,),
        )
        schedule = cursor.fetchone()
        if not schedule:
            raise DatabaseError("Selected train schedule does not exist.", 404)
        if schedule["status"] == "Cancelled":
            raise DatabaseError("Cannot book seats on a cancelled train schedule.", 400)
        if schedule["departure_at"].replace(tzinfo=IST) <= datetime.now(IST):
            raise DatabaseError("Booking has closed for this departure. Choose another train.", 400)
        if schedule.get("managed"):
            raise DatabaseError("Use passenger checkout to choose a coach and quota.",409)
        if schedule["available_seats"] < seats_booked:
            raise DatabaseError(
                f"Only {schedule['available_seats']} seat(s) available; requested {seats_booked}.",
                409,
            )

        if not passenger_id:
            cursor.execute(
                "INSERT INTO passengers (full_name, email, phone, age, gender) VALUES (%s, %s, %s, %s, %s)",
                (new_passenger["full_name"].strip(), new_email, new_phone, new_age, new_gender),
            )
            passenger_id = cursor.lastrowid
        else:
            cursor.execute("SELECT passenger_id FROM passengers WHERE passenger_id = %s", (passenger_id,))
            if not cursor.fetchone():
                raise DatabaseError("Selected passenger does not exist.", 404)

        total_fare = price(schedule, seats_booked, payment_mode)["total"]
        pnr = generate_code("PNR")
        txn_ref = generate_code("TXN")

        cursor.execute(
            """
            UPDATE train_schedules
            SET available_seats = available_seats - %s
            WHERE schedule_id = %s AND available_seats >= %s
            """,
            (seats_booked, schedule_id, seats_booked),
        )
        if cursor.rowcount == 0:
            raise DatabaseError("Seat allocation failed due to concurrent booking. Please retry.", 409)

        cursor.execute(
            """
            INSERT INTO bookings (pnr_number, passenger_id, schedule_id, seats_booked, total_fare, booking_status)
            VALUES (%s, %s, %s, %s, %s, 'Confirmed')
            """,
            (pnr, passenger_id, schedule_id, seats_booked, total_fare),
        )
        booking_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO payments (booking_id, amount, payment_mode, payment_status, transaction_ref)
            VALUES (%s, %s, %s, 'Success', %s)
            """,
            (booking_id, total_fare, payment_mode, txn_ref),
        )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    ticket = run_query(PNR_DETAILS_SQL + " WHERE b.pnr_number = %s", (pnr,), fetch="one")
    return jsonify(ticket), 201


@app.route("/api/bookings/cancel/<string:pnr>", methods=["POST"])
@api_handler
def cancel_booking(pnr: str):
    """Cancel a booking atomically: guard double-cancel, restore seats, mark payment Refunded."""
    clean_pnr = pnr.strip().upper()
    conn = get_connection()
    try:
        conn.start_transaction()
        cursor = conn.cursor(dictionary=True)

        condition, params = booking_scope(clean_pnr)
        cursor.execute(
            "SELECT booking_id, schedule_id, seats_booked, booking_status "
            "FROM bookings b WHERE " + condition + " FOR UPDATE", params,
        )
        booking = cursor.fetchone()
        if not booking:
            raise DatabaseError(f"Booking with PNR '{clean_pnr}' not found.", 404)
        if g.account["role"] == "passenger" and departure_closed(cursor,booking["schedule_id"]):
            raise DatabaseError("This train has departed. Online cancellation is closed.",409)
        if booking["booking_status"] == "Cancelled":
            raise DatabaseError("This ticket has already been cancelled.", 409)

        cursor.execute(
            "UPDATE bookings SET booking_status = 'Cancelled' WHERE booking_id = %s",
            (booking["booking_id"],),
        )
        cursor.execute(
            "UPDATE train_schedules SET available_seats = available_seats + %s WHERE schedule_id = %s",
            (booking["seats_booked"], booking["schedule_id"]),
        )
        restore_places(cursor,booking)
        cursor.execute(
            "UPDATE payments SET payment_status = 'Refunded' WHERE booking_id = %s",
            (booking["booking_id"],),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    updated = run_query(PNR_DETAILS_SQL + " WHERE " + condition, params, fetch="one")
    return jsonify(updated)


# ----------------------------------------------------------------------------
# 6. ANALYTICAL SQL REPORTS (READ-ONLY QUERIES)
# ----------------------------------------------------------------------------
@app.route("/api/reports/queries", methods=["GET"])
@api_handler
def list_report_queries():
    return jsonify(
        [
            {"key": key, "title": item["title"], "description": item["description"], "sql": item["sql"]}
            for key, item in REPORT_QUERIES.items()
        ]
    )


@app.route("/api/reports/queries/<string:key>", methods=["GET"])
@api_handler
def run_report_query(key: str):
    item = REPORT_QUERIES.get(key)
    if not item:
        return jsonify({"error": "Unknown report query key."}), 404

    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(item["sql"])
        rows = serialize_rows(cursor.fetchall())
        columns = list(cursor.column_names) if cursor.column_names else (list(rows[0].keys()) if rows else [])
    finally:
        conn.close()

    return jsonify(
        {
            "key": key,
            "title": item["title"],
            "description": item["description"],
            "sql": item["sql"],
            "columns": columns,
            "rows": rows,
        }
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="127.0.0.1", port=port, debug=debug)
