"""Authenticated passenger endpoints. Only the session supplies the owner."""

from datetime import date
import click
from flask import Blueprint, g, jsonify, request
from db import DatabaseError
import passenger_repository as repo
from identity import protect

passenger = Blueprint("passenger", __name__, url_prefix="/api/passenger")


@passenger.before_request
def passenger_only():
    if g.account["role"] != "passenger":
        raise DatabaseError("Sign in at the passenger counter.", 403)
    g.owner = g.account["passenger_id"]


@passenger.errorhandler(DatabaseError)
@passenger.errorhandler(ValueError)
def invalid(exc):
    return jsonify(error=str(exc)), getattr(exc, "status_code", 400)


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Invalid request.")
    return data


def number(data, key, limit=2147483647):
    n = data.get(key)
    if type(n) is not int or not 1 <= n <= limit:
        raise ValueError("Invalid " + key.replace("_", " ") + ".")
    return n


def field(data, key, size=32):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > size:
        raise ValueError("Invalid " + key.replace("_", " ") + ".")
    return value.strip()


@passenger.get("/home")
def home():
    return jsonify(repo.home(g.owner))


@passenger.get("/intent/<int:schedule_id>")
def intent(schedule_id):
    return jsonify(repo.intent(number({"schedule_id": schedule_id}, "schedule_id")))


@passenger.post("/search")
def search():
    data = payload()
    try:
        day = date.fromisoformat(field(data, "journey_date", 10))
    except ValueError:
        raise ValueError("Choose a valid travel date.") from None
    if day < repo.now().date() or day.year > 9998:
        raise ValueError("Choose today or a future departure.")
    return jsonify(
        repo.search(
            g.owner,
            dict(
                source_id=number(data, "source_id"),
                destination_id=number(data, "destination_id"),
                journey_date=day,
                class_code=field(data, "class_code", 4),
                quota=field(data, "quota"),
                travellers=number(data, "travellers", 6),
            ),
        )
    )


@passenger.post("/coaches")
def coaches():
    data = payload()
    return jsonify(
        repo.coaches(number(data, "schedule_id"), field(data, "quota"), number(data, "travellers", 6))
    )


def journey(data):
    people = data.get("people")
    ids = data.get("ids")
    if not isinstance(people, list) or not 1 <= len(people) <= 6:
        raise ValueError("Enter one to six passengers.")
    if (
        not isinstance(ids, list)
        or len(ids) > 6
        or any(type(i) is not int or not 0 < i < 2147483648 for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Choose distinct berths.")
    validated = []
    for i, p in enumerate(people, 1):
        if not isinstance(p, dict):
            raise ValueError("Invalid passenger.")
        name = field(p, "full_name", 100)
        gender = field(p, "gender")
        pref = field(p, "preference")
        proof = field(p, "id_type")
        if len(name) < 2 or not any(c.isalpha() for c in name) or not name.isprintable():
            raise ValueError(f"Check the name for passenger {i}.")
        if gender not in {"Male", "Female", "Other"}:
            raise ValueError(f"Check the gender for passenger {i}.")
        if proof not in {"Aadhaar", "Passport", "Voter ID", "Driving licence", "PAN card"}:
            raise ValueError(f"Choose the ID type for passenger {i}.")
        if pref not in {
            "No preference",
            "Lower",
            "Middle",
            "Upper",
            "Side Lower",
            "Side Upper",
            "Window",
            "Centre",
            "Aisle",
        }:
            raise ValueError(f"Check the berth preference for passenger {i}.")
        validated.append(
            dict(
                full_name=name,
                age=number(p, "age", 120),
                gender=gender,
                preference=pref,
                id_type=proof,
                identity=protect(proof, field(p, "id_number", 24), i),
            )
        )
    return dict(
        people=validated, ids=ids, quota=field(data, "quota"), schedule=number(data, "schedule_id")
    )


@passenger.post("/review")
def review():
    return jsonify(repo.review(journey(payload())))


@passenger.post("/hold")
def hold():
    data = payload()
    if data.get("accepted") is not True:
        raise ValueError("Read and accept the booking rules to continue.")
    return jsonify(
        repo.hold(g.owner, journey(data), field(data, "version", 64), field(data, "total", 20))
    )


@passenger.post("/payment")
def payment():
    data = payload()
    if set(data) != {"token", "method", "declined"} or type(data["declined"]) is not bool:
        raise ValueError("Only a simulated payment is supported.")
    method = field(data, "method")
    if method not in {"UPI", "Credit Card", "Debit Card", "Net Banking", "Wallet", "Pay Later"}:
        raise ValueError("Choose a supported payment method.")
    return jsonify(repo.settle(g.owner, field(data, "token"), method, data["declined"]))


@passenger.post("/release")
def release():
    return jsonify(repo.settle(g.owner, field(payload(), "token")))


@passenger.get("/ticket/<string:pnr>")
@passenger.get("/ticket/<string:pnr>.pdf")
def ticket(pnr):
    if not pnr.isascii() or not pnr.isalnum() or len(pnr) > 12:
        raise ValueError("Invalid PNR.")
    result = repo.ticket(g.owner, pnr.upper())
    if request.path.endswith(".pdf"):
        from flask import Response
        from ticket_pdf import render

        return Response(
            render(result),
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="RailReserve-{pnr.upper()}.pdf"'},
        )
    return jsonify(result)


@click.command("init-portal")
def init_portal():
    """Upgrade the existing reservation database in place."""
    from init_db import BASE_DIR, execute_sql_file

    with repo.transaction() as cur:
        for name in ("05_passenger_portal.sql", "06_booking_rules.sql", "07_verification.sql"):
            execute_sql_file(cur, BASE_DIR / "sql" / name)
    click.echo("Passenger portal schema and rules ready.")
