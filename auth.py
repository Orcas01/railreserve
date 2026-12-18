"""RailReserve account access, recovery and internal account administration."""

import os
import hmac
import re
import secrets
import smtplib
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

import click
from flask import Blueprint, current_app, g, jsonify, redirect, request, session, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from mysql.connector import Error as MySQLError
from werkzeug.security import check_password_hash, generate_password_hash

from db import DatabaseError, get_connection
from delivery import send_message, sender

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
    "portal",
    "list_stations",
    "list_trains",
    "list_schedules",
    "list_bookings",
    "lookup_pnr",
    "create_booking",
    "cancel_booking",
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
        if (
            request.method in ("POST", "PUT")
            and request.path.startswith("/api/")
            and not request.is_json
        ):
            return error("Send data as JSON.", status=415)
    if (
        endpoint in {None, "static", "index", "login", "health", "timetable"}
        or request.blueprint == "auth"
    ):
        return
    account_id = session.get("account_id")
    g.account = read_account(account_id) if account_id else None
    if not g.account or session.get("version") != g.account["auth_version"]:
        session.clear()
        if endpoint == "portal":
            return redirect(url_for("login"))
        return error("Sign in to continue.", status=401)
    if (
        g.account["role"] != "admin"
        and endpoint not in PASSENGER_VIEWS
        and request.blueprint != "passenger"
    ):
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
        cur.execute(
            """
            SELECT a.account_id, a.password_hash, a.auth_version
            FROM accounts a LEFT JOIN passengers p ON a.passenger_id = p.passenger_id
            WHERE a.role = %s AND COALESCE(p.email, a.admin_email) = %s
        """,
            (data["role"], data["email"]),
        )
        row = cur.fetchone()
    matches = check_password_hash(row["password_hash"] if row else DUMMY_HASH, password)
    if not row or not matches:
        return error("Check your email, password and selected counter.", "password", 401)
    return start_session(row["account_id"], row["auth_version"])


def digest(purpose, value):
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return hmac.digest(key, (purpose + "\0" + value).encode(), "sha256")


def check_registration(data):
    if data.get("role") != "passenger":
        return error("Only passengers can register here.", status=403)
    return validate_identity(data)


def validate_profile(data):
    invalid = check_registration(data)
    if invalid:
        return invalid
    name, phone = data.get("full_name", ""), data.get("phone", "")
    password, age = data.get("password", ""), data.get("age", "")
    if not 1 <= len(name) <= 100:
        return error("Enter your full name.", "full_name")
    if not re.fullmatch(r"\+?[0-9]{7,14}", phone):
        return error("Enter 7 to 14 digits, with an optional +.", "phone")
    if not re.fullmatch(r"[0-9]{1,3}", age) or not 1 <= int(age) <= 120:
        return error("Enter an age between 1 and 120.", "age")
    if data.get("gender") not in ("Male", "Female", "Other"):
        return error("Select a gender.", "gender")
    if not 8 <= len(password) <= 128:
        return error("Use 8 to 128 characters.", "password")


def allow_send(cur, bucket, maximum):
    cur.execute(
        """INSERT INTO signup_limits(bucket,reset_at,sends)
                   VALUES (%s,UTC_TIMESTAMP()+INTERVAL 1 HOUR,0)
                   ON DUPLICATE KEY UPDATE sends=sends""",
        (bucket,),
    )
    cur.execute("SELECT sends FROM signup_limits WHERE bucket=%s FOR UPDATE", (bucket,))
    if cur.fetchone()["sends"] >= maximum:
        return False
    cur.execute("UPDATE signup_limits SET sends=sends+1 WHERE bucket=%s", (bucket,))
    return True


@auth.post("/api/auth/send-code")
def send_code():
    data = fields()
    # Older clients and resends request a code using just the email address.
    invalid = validate_profile(data) if "full_name" in data else check_registration(data)
    if invalid:
        return invalid
    if not sender():
        return error("We can't send verification codes right now. Please try again later.", status=503)
    email = data["email"].lower()
    key = digest("address", email)
    code = f"{secrets.randbelow(1000000):06d}"
    challenge = digest("signup", email + "\0" + code)
    with transaction() as cur:
        cur.execute("DELETE FROM signup_limits WHERE reset_at<=UTC_TIMESTAMP()")
        cur.execute("DELETE FROM signup_codes WHERE expires_at<=UTC_TIMESTAMP(6)")
        if not allow_send(cur, digest("sender", request.remote_addr or "local"), 25):
            return error("Too many requests. Try again in an hour.", status=429)
        cur.execute("SELECT passenger_id FROM passengers WHERE email=%s", (email,))
        if cur.fetchone():
            return error("This address is registered. Sign in or reset your password.", "email", 409)
        if "full_name" in data:
            cur.execute("SELECT passenger_id FROM passengers WHERE phone=%s", (data["phone"],))
            if cur.fetchone():
                return error("This phone number is already registered.", "phone", 409)
        if not allow_send(cur, key, 5):
            return error("Email limit reached. Try again in an hour.", status=429)
        cur.execute(
            """SELECT 60-TIMESTAMPDIFF(SECOND, issued_at, UTC_TIMESTAMP(6)) AS wait_seconds,
                              verified, attempts
                       FROM signup_codes WHERE email_key=%s FOR UPDATE""",
            (key,),
        )
        old = cur.fetchone()
        if old and old["wait_seconds"] > 0:
            cur.execute("UPDATE signup_limits SET sends=sends-1 WHERE bucket=%s", (key,))
            return (
                jsonify(
                    error="A code was requested recently. Check your inbox before requesting another.",
                    retry_after=old["wait_seconds"],
                    code_pending=not old["verified"] and old["attempts"] < 5,
                ),
                429,
            )
        cur.execute(
            """INSERT INTO signup_codes(email_key,challenge,issued_at,expires_at)
                       VALUES (%s,%s,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6)+INTERVAL 10 MINUTE)
                       ON DUPLICATE KEY UPDATE challenge=%s,verified=FALSE,attempts=0,
                       issued_at=UTC_TIMESTAMP(6),expires_at=UTC_TIMESTAMP(6)+INTERVAL 10 MINUTE""",
            (key, challenge, challenge),
        )
    msg = EmailMessage()
    msg["To"] = email
    msg["From"] = sender()["address"]
    msg["Subject"] = "Verify your RailReserve email"
    msg.set_content(
        f"Your RailReserve signup code is {code}. It expires in 10 minutes.\n\n"
        "Enter it at the passenger counter. Never share this code. "
        "If you did not request it, ignore this message."
    )
    try:
        send_message(msg)
    except (OSError, smtplib.SMTPException, KeyError, ValueError):
        with transaction() as cur:
            cur.execute("DELETE FROM signup_codes WHERE email_key=%s AND challenge=%s", (key, challenge))
        return error(
            "We couldn't send your code. Check the email address or try again later.", status=503
        )
    return jsonify(message="We sent a six-digit code. It expires in 10 minutes.", retry_after=60)


def check_code(cur, email, code):
    """Lock the challenge until it is consumed or a failed attempt is recorded."""
    key = digest("address", email)
    cur.execute(
        """SELECT challenge,attempts FROM signup_codes WHERE email_key=%s
                 AND verified=FALSE AND expires_at>UTC_TIMESTAMP(6) FOR UPDATE""",
        (key,),
    )
    row = cur.fetchone()
    if not row or row["attempts"] >= 5:
        return error("Code expired or used. Request a new one.", "otp", 409)
    if not secrets.compare_digest(row["challenge"], digest("signup", email + "\0" + code)):
        cur.execute("UPDATE signup_codes SET attempts=attempts+1 WHERE email_key=%s", (key,))
        return error(
            (
                "Incorrect code. Check the latest email."
                if row["attempts"] < 4
                else "Too many attempts. Request a new code."
            ),
            "otp",
            400,
        )


@auth.post("/api/auth/verify-code")
def verify_code():
    data = fields()
    invalid = check_registration(data)
    if invalid:
        return invalid
    code = data.get("otp", "")
    if not re.fullmatch("[0-9]{6}", code):
        return error("Enter all six digits.", "otp")
    email = data["email"].lower()
    key = digest("address", email)
    with transaction() as cur:
        invalid = check_code(cur, email, code)
        if invalid:
            return invalid
        # The OTP is consumed now. Only this browser can use the short-lived grant.
        grant = secrets.token_urlsafe(32)
        cur.execute(
            """UPDATE signup_codes SET challenge=%s,verified=TRUE,
                    expires_at=UTC_TIMESTAMP(6)+INTERVAL 10 MINUTE WHERE email_key=%s""",
            (digest("grant", grant), key),
        )
    session["signup_grant"] = grant
    return jsonify(message="Email verified. Complete your passenger profile.")


@auth.post("/api/auth/signup")
def sign_up():
    data = fields()
    invalid = validate_profile(data)
    if invalid:
        return invalid
    email = data["email"].lower()
    otp = data.get("otp")
    grant = session.get("signup_grant")
    if otp is None and not grant:
        return error("Verify your email before creating an account.", status=403)
    if otp is not None and not re.fullmatch("[0-9]{6}", otp):
        return error("Enter all six digits.", "otp")
    key = digest("address", email)
    try:
        with transaction() as cur:
            if otp is not None:
                invalid = check_code(cur, email, otp)
                if invalid:
                    return invalid
                cur.execute("DELETE FROM signup_codes WHERE email_key=%s", (key,))
            else:
                # Support a verified browser that used the original email-first flow.
                cur.execute(
                    """DELETE FROM signup_codes WHERE email_key=%s AND verified=TRUE
                               AND challenge=%s AND expires_at>UTC_TIMESTAMP(6)""",
                    (key, digest("grant", grant)),
                )
                if cur.rowcount != 1:
                    return error("Verification expired. Request a fresh code.", status=403)
            password_hash = generate_password_hash(data["password"])
            # Never attach an existing passenger's bookings to a new registration.
            cur.execute(
                """
                INSERT INTO passengers (full_name,email,phone,age,gender)
                VALUES (%s,%s,%s,%s,%s)
            """,
                (data["full_name"], email, data["phone"], int(data["age"]), data["gender"]),
            )
            cur.execute(
                """
                INSERT INTO accounts (role,passenger_id,password_hash)
                VALUES ('passenger',%s,%s)
            """,
                (cur.lastrowid, password_hash),
            )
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
        cur.execute(
            ACCOUNT + " WHERE a.role = %s AND COALESCE(p.email, a.admin_email) = %s", (role, email)
        )
        account = cur.fetchone()
    if not account:
        return None
    token = signer().dumps([account["account_id"], account["auth_version"]])
    # The fragment stays out of request logs. Never derive the email URL from Host.
    base = current_app.config["PUBLIC_URL"].rstrip("/")
    return account["email"], f"{base}/login?counter={role}#reset={token}"


def send_reset(email, link):
    msg = EmailMessage()
    msg["From"] = sender()["address"]
    msg["To"] = email
    msg["Subject"] = "Reset your RailReserve password"
    msg.set_content(
        f"Open this link within 15 minutes to choose a new password.\n\n{link}\n\n"
        "If you didn't request this change, you can ignore this email."
    )
    send_message(msg)


@auth.post("/api/auth/forgot")
def forgot():
    data = fields()
    invalid = validate_identity(data)
    if invalid:
        return invalid
    if not sender():
        return error("We can't send reset emails right now. Please try again later.", status=503)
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
        cur.execute(
            """
            UPDATE accounts SET password_hash = %s, auth_version = auth_version + 1
            WHERE account_id = %s AND auth_version = %s
        """,
            (generate_password_hash(password), account_id, version),
        )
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
            cur.execute(
                "INSERT INTO accounts (role,admin_email,password_hash) VALUES ('admin',%s,%s)",
                (email, generate_password_hash(password)),
            )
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
