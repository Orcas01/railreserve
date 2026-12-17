"""RailReserve account access, recovery and internal account administration."""
import os
import re
import secrets
import smtplib
import ssl
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

import click
from flask import Blueprint, current_app, g, jsonify, redirect, request, session, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from mysql.connector import Error as MySQLError
from werkzeug.security import check_password_hash, generate_password_hash

from db import DatabaseError, get_connection

auth = Blueprint("auth", __name__)
ROLES = ("passenger", "admin")
RESET_TTL = 15 * 60
DUMMY_HASH = generate_password_hash(secrets.token_hex(24))
ACCOUNT = """
    SELECT a.account_id, a.role, a.passenger_id, a.auth_version,
           COALESCE(p.email, a.admin_email) AS email, p.full_name
    FROM accounts a LEFT JOIN passengers p ON p.passenger_id = a.passenger_id
"""
PASSENGER_VIEWS = {
    "portal", "list_stations", "list_trains", "list_schedules",
    "list_bookings", "lookup_pnr", "create_booking", "cancel_booking"
}


@contextmanager
def transaction():
    conn = get_connection()
    try:
        with conn.cursor(dictionary=True) as cursor:
            yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def error(message, field=None, status=400):
    return jsonify(error=message, field=field), status


def read_account(account_id):
    with transaction() as cur:
        cur.execute(ACCOUNT + " WHERE a.account_id = %s", (account_id,))
        return cur.fetchone()


@auth.before_app_request
def authorize():
    # No client-supplied role or passenger ID grants access to a protected view.
    endpoint = request.endpoint
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return error("Cross-site requests are not allowed.", status=403)
        if request.method in ("POST", "PUT") and request.path.startswith("/api/") and not request.is_json:
            return error("Send data as JSON.", status=415)
    if endpoint in {None, "static", "index", "login", "health", "timetable"} or request.blueprint == "auth":
        return
    account_id = session.get("account_id")
    g.account = read_account(account_id) if account_id else None
    if not g.account or session.get("version") != g.account["auth_version"]:
        session.clear()
        if endpoint == "portal":
            return redirect(url_for("login"))
        return error("Sign in to continue.", status=401)
    if g.account["role"] != "admin" and endpoint not in PASSENGER_VIEWS:
        return error("Administrator access is required.", status=403)


@auth.app_errorhandler(MySQLError)
@auth.app_errorhandler(DatabaseError)
def unavailable(exc):
    current_app.logger.error("Account storage unavailable (%s)", type(exc).__name__)
    return error("Account service is unavailable. Please try again shortly.", status=503)


@auth.after_app_request
def protect_private_pages(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
    return response


def fields():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {}
    return {k: v if k == "password" else v.strip() for k, v in data.items() if isinstance(v, str)}


def valid_email(email):
    return len(email) <= 120 and re.fullmatch(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", email)


def validate_identity(data):
    if data.get("role") not in ROLES:
        return error("Choose Passenger or Admin.")
    if not valid_email(data.get("email", "")):
        return error("Enter a valid email address.", "email")


def start_session(account_id, version):
    session.clear()
    session.update(account_id=account_id, version=version, logout_token=secrets.token_urlsafe())
    return jsonify(redirect=url_for("portal"))


@auth.post("/api/auth/login")
def sign_in():
    data = fields()
    invalid = validate_identity(data)
    if invalid:
        return invalid
    password = data.get("password", "")
    if not password or len(password) > 128:
        return error("Enter your password.", "password")
    with transaction() as cur:
        cur.execute("""
            SELECT a.account_id, a.password_hash, a.auth_version
            FROM accounts a LEFT JOIN passengers p ON a.passenger_id = p.passenger_id
            WHERE a.role = %s AND COALESCE(p.email, a.admin_email) = %s
        """, (data["role"], data["email"]))
        row = cur.fetchone()
    matches = check_password_hash(row["password_hash"] if row else DUMMY_HASH, password)
    if not row or not matches:
        return error("Check your email, password and selected counter.", "password", 401)
    return start_session(row["account_id"], row["auth_version"])


@auth.post("/api/auth/signup")
def sign_up():
    data = fields()
    if data.get("role") != "passenger":
        return error("Only passengers can register here.", status=403)
    name, phone = data.get("full_name", ""), data.get("phone", "")
    password, age = data.get("password", ""), data.get("age", "")
    if not 1 <= len(name) <= 100:
        return error("Enter your full name.", "full_name")
    invalid = validate_identity(data)
    if invalid:
        return invalid
    if not re.fullmatch(r"\+?[0-9]{7,14}", phone):
        return error("Enter 7 to 14 digits, with an optional +.", "phone")
    if not re.fullmatch(r"[0-9]{1,3}", age) or not 1 <= int(age) <= 120:
        return error("Enter an age between 1 and 120.", "age")
    if data.get("gender") not in ("Male", "Female", "Other"):
        return error("Select a gender.", "gender")
    if not 8 <= len(password) <= 128:
        return error("Use 8 to 128 characters.", "password")
    password_hash = generate_password_hash(password)
    try:
        with transaction() as cur:
            # Never attach an existing passenger's bookings to a new registration.
            cur.execute("""
                INSERT INTO passengers (full_name,email,phone,age,gender)
                VALUES (%s,%s,%s,%s,%s)
            """, (name, data["email"], phone, int(age), data["gender"]))
            cur.execute("""
                INSERT INTO accounts (role,passenger_id,password_hash)
                VALUES ('passenger',%s,%s)
            """, (cur.lastrowid, password_hash))
            account_id = cur.lastrowid
    except MySQLError as exc:
        if exc.errno != 1062:
            raise
        field = "phone" if "phone" in str(exc) else "email"
        return error(f"This {field} is already registered. Sign in or contact support.", field, 409)
    return start_session(account_id, 1), 201


@auth.post("/logout")
def logout():
    if not session.get("logout_token") or not secrets.compare_digest(
        request.form.get("token", "").encode(), session["logout_token"].encode()
    ):
        return error("Reload the portal and try again.", status=403)
    session.clear()
    return redirect(url_for("index"), 303)


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="railreserve.password.v1")


def reset_link(role, email):
    with transaction() as cur:
        cur.execute(ACCOUNT + " WHERE a.role = %s AND COALESCE(p.email, a.admin_email) = %s",
                    (role, email))
        account = cur.fetchone()
    if not account:
        return None
    token = signer().dumps([account["account_id"], account["auth_version"]])
    # The fragment stays out of request logs. Never derive the email URL from Host.
    base = current_app.config["PUBLIC_URL"].rstrip("/")
    return account["email"], f"{base}/login?counter={role}#reset={token}"


def send_reset(email, link):
    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = email
    msg["Subject"] = "Reset your RailReserve password"
    msg.set_content(f"Open this link within 15 minutes to choose a new password.\n\n{link}\n\n"
                    "If you didn't request this change, you can ignore this email.")
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=8) as mail:
        mail.starttls(context=ssl.create_default_context())
        if os.getenv("SMTP_USER"):
            mail.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        mail.send_message(msg)


@auth.post("/api/auth/forgot")
def forgot():
    data = fields()
    invalid = validate_identity(data)
    if invalid:
        return invalid
    if not os.getenv("SMTP_HOST") or not os.getenv("SMTP_FROM"):
        return error("Email delivery is off. Ask your local administrator for a reset link.", status=503)
    recovery = reset_link(data["role"], data["email"])
    if recovery:
        try:
            # Use the address on file, even if the database accepted a spelling variant.
            send_reset(*recovery)
        except (OSError, smtplib.SMTPException, KeyError, ValueError):
            current_app.logger.error("Password reset delivery failed. Check SMTP settings.")
            return error("Email delivery is unavailable. Try again later.", status=503)
    return jsonify(message="If the account exists, check your email for a link valid for 15 minutes.")


@auth.post("/api/auth/reset")
def reset_password():
    data = fields()
    try:
        account_id, version = signer().loads(data.get("token", ""), max_age=RESET_TTL)
    except BadData:
        return error("This link is invalid or expired. Request a new one.")
    password = data.get("password", "")
    if not 8 <= len(password) <= 128:
        return error("Use 8 to 128 characters.", "password")
    with transaction() as cur:
        cur.execute("""
            UPDATE accounts SET password_hash = %s, auth_version = auth_version + 1
            WHERE account_id = %s AND auth_version = %s
        """, (generate_password_hash(password), account_id, version))
        if cur.rowcount != 1:
            return error("This link has already been used. Request a new one.")
    session.clear()
    return jsonify(message="Password updated. Sign in with your new password.")


def configure(app):
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        PUBLIC_URL=os.getenv("PUBLIC_URL") or "http://127.0.0.1:" + os.getenv("PORT", "5000"),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    app.register_blueprint(auth)

    @app.cli.command("init-auth")
    def init_auth():
        """Add the account table without reinitializing the railway database."""
        with transaction() as cur:
            cur.execute((Path(__file__).parent / "sql/04_auth.sql").read_text(encoding="utf-8"))
        click.echo("Account table ready.")

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.password_option()
    def create_admin(email, password):
        """Create an administrator without exposing a public signup route."""
        if not valid_email(email) or not 8 <= len(password) <= 128:
            raise click.ClickException("Use a valid email and an 8 to 128 character password.")
        with transaction() as cur:
            cur.execute("INSERT INTO accounts (role,admin_email,password_hash) VALUES ('admin',%s,%s)",
                        (email, generate_password_hash(password)))
        click.echo("Administrator created.")

    @app.cli.command("reset-link")
    @click.argument("role", type=click.Choice(ROLES))
    @click.argument("email")
    def issue_reset(role, email):
        """Generate a recovery link for a verified user on a local installation."""
        if not os.getenv("SECRET_KEY"):
            raise click.ClickException("Set a persistent SECRET_KEY in .env and restart first.")
        recovery = reset_link(role, email)
        if not recovery:
            raise click.ClickException("Account not found.")
        click.echo(recovery[1])
