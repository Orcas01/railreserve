"""Fare, document minimisation and signup guards without live email delivery."""

from datetime import timedelta
from decimal import Decimal
import pytest
from cryptography.fernet import Fernet
from app import app
from fares import price
from identity import protect
from passenger_repository import route_minutes


@pytest.mark.parametrize(
    "code,booking,extra",
    [("SL", 20, 30), ("CC", 40, 45), ("3A", 40, 45), ("2A", 50, 45), ("1A", 60, 75)],
)
def test_standard_fees(code, booking, extra):
    row = {"class_code": code, "base_fare": Decimal("1000"), "train_type": "Superfast"}
    result = price(row, 2)
    assert Decimal(result["reservation"]) == 2 * booking
    assert Decimal(result["superfast"]) == 2 * extra
    subtotal = 2 * (1000 + booking + extra)
    assert Decimal(result["gst"]) == (0 if code == "SL" else Decimal(subtotal) * Decimal(".05"))
    assert Decimal(result["convenience"]) == Decimal("17.70" if code == "SL" else "35.40")
    assert Decimal(result["total"]) == subtotal + Decimal(result["gst"]) + Decimal(result["convenience"])
    assert price(row, 2, "UPI")["convenience"] == ("11.80" if code == "SL" else "23.60")
    assert price({**row, "train_type": "Express"}, 1)["superfast"] == "0.00"


def test_verified_components_override_policy():
    row = dict(base_fare=500, reservation=1, superfast=2, gst=3, convenience=4)
    assert price(row, 2, "UPI")["total"] == "1016.00"


def test_journey_day_rollover():
    start = timedelta(hours=16, minutes=55)
    end = timedelta(hours=8, minutes=35)
    assert route_minutes(start, end) == (940, 1)
    assert route_minutes(end, start) == (500, 0)
    assert route_minutes(start, end, 2) == (2380, 2)


def test_protect_references(monkeypatch):
    key = Fernet.generate_key()
    monkeypatch.setenv("ID_ENCRYPTION_KEY", key.decode())
    for proof, number in [
        ("Passport", "P0000001"),
        ("PAN card", "AAAAA0000A"),
        ("Voter ID", "AAA0000000"),
        ("Driving licence", "DL0000000000000"),
    ]:
        value = protect(proof, number, 1)
        assert number not in str(value)
        assert value["suffix"] == number[-4:]
        assert Fernet(key).decrypt(value["encrypted"].encode()).decode() == number
    assert protect("Aadhaar", "0123", 1) == dict(suffix="0123", encrypted=None)
    with pytest.raises(ValueError):
        protect("Aadhaar", "000000000000", 1)


def test_cannot_skip_verification():
    client = app.test_client()
    data = dict(
        role="passenger",
        full_name="Test Passenger",
        age="21",
        gender="Other",
        phone="0000000000",
        email="verification@example.invalid",
        password="Test-Only-Secret",
    )
    assert client.post("/api/auth/signup", json=data).status_code == 403
    assert client.post("/api/auth/send-code", json={**data, "role": "admin"}).status_code == 403
    assert client.post("/api/auth/verify-code", json={**data, "otp": "abcd"}).status_code == 400
    assert client.get("/api/admin/email").status_code == 401
