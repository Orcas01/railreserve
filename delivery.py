"""TLS mail delivery and a protected, admin-only Gmail connection."""

import os
import secrets
import smtplib
import ssl
from contextlib import contextmanager
from email.message import EmailMessage

import certifi
import click
from cryptography.fernet import Fernet, InvalidToken
from flask import Blueprint, g, jsonify, request, session
from mysql.connector import Error as MySQLError

from db import DatabaseError, get_connection

email_admin = Blueprint("email_admin", __name__, url_prefix="/api/admin/email")
GMAIL = "smtp.gmail.com"


@contextmanager
def mailbox_db():
    db = get_connection()
    try:
        with db.cursor(dictionary=True) as cur:
            yield cur
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def mail_cipher():
    try:
        return Fernet(os.environ["MAIL_ENCRYPTION_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError):
        raise DatabaseError(
            "Set MAIL_ENCRYPTION_KEY to a private Fernet key and restart the server.", 503
        ) from None


def configured_sender():
    host = os.getenv("SMTP_HOST", "")
    if not host:
        return None
    if os.getenv("SMTP_FROM"):
        return dict(
            host=host,
            port=int(os.getenv("SMTP_PORT", "587")),
            address=os.environ["SMTP_FROM"],
            username=os.getenv("SMTP_USER"),
            password=os.getenv("SMTP_PASSWORD"),
        )
    if host != GMAIL:
        return None
    with mailbox_db() as cur:
        cur.execute("SELECT address,encrypted_secret FROM smtp_sender WHERE sender_id=1")
        row = cur.fetchone()
    if not row:
        return None
    try:
        password = mail_cipher().decrypt(bytes(row["encrypted_secret"])).decode("ascii")
    except InvalidToken:
        raise DatabaseError("The administrator needs to reconnect the outgoing mailbox.", 503) from None
    return dict(host=GMAIL, port=465, address=row["address"], username=row["address"], password=password)


def sender():
    if "outgoing" not in g:
        g.outgoing = configured_sender()
    return g.outgoing


def send_message(msg, settings=None):
    config = settings or sender()
    if not config:
        raise ValueError("No sender configured")
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    port = config["port"]
    options = {"host": config["host"], "port": port, "timeout": 10}
    with (
        smtplib.SMTP_SSL(context=context, **options) if port == 465 else smtplib.SMTP(**options)
    ) as mail:
        if port != 465:
            mail.starttls(context=context)
        if config["username"]:
            if not config["password"]:
                raise ValueError("Missing mail credentials")
            mail.login(config["username"], config["password"])
        mail.send_message(msg)


@email_admin.before_request
def restrict():
    if g.account["role"] != "admin":
        return jsonify(error="Administrator access required."), 403
    if request.method == "POST":
        if not request.is_secure and request.remote_addr not in ("127.0.0.1", "::1"):
            return jsonify(error="Connect from localhost or over HTTPS."), 403
        token = session.get("logout_token")
        if not token or not secrets.compare_digest(
            token.encode(), request.headers.get("X-Admin-Token", "").encode()
        ):
            return jsonify(error="Refresh the admin portal before continuing."), 403


@email_admin.get("")
def status():
    with mailbox_db() as cur:
        cur.execute("SELECT address FROM smtp_sender WHERE sender_id=1")
        row = cur.fetchone()
    return jsonify(
        address=(row or {}).get("address"),
        managed=bool(os.getenv("SMTP_FROM")) or os.getenv("SMTP_HOST") != GMAIL,
    )


@email_admin.post("")
def connect():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Enter your Gmail account details."), 400
    if os.getenv("SMTP_FROM") or os.getenv("SMTP_HOST") != GMAIL:
        return jsonify(error="Mail delivery is controlled by the server environment."), 409
    if data.get("disconnect") is True:
        with mailbox_db() as cur:
            cur.execute("DELETE FROM smtp_sender WHERE sender_id=1")
        return jsonify(message="Gmail disconnected.", address=None)
    try:
        address = connect_gmail(data.get("address"), data.get("password"))
    except SetupError as exc:
        return jsonify(error=str(exc)), exc.status
    return jsonify(address=address, message="Gmail connected. Check your inbox for the test email.")


class SetupError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def connect_gmail(address, secret):
    """Shared by the local installer and the authenticated mailbox settings."""
    from auth import valid_email

    if isinstance(address, str):
        address = address.strip()
    if not isinstance(address, str) or not valid_email(address):
        raise SetupError("Enter your Google account email.")
    if not isinstance(secret, str) or len(secret) > 80:
        raise SetupError("Enter your Google app password.")
    password = "".join(secret.split())
    if not password.isascii() or not password.isalnum() or len(password) != 16:
        raise SetupError("Use the 16-character app password generated by Google.")
    encrypted = mail_cipher().encrypt(password.encode("ascii"))
    msg = EmailMessage()
    msg["From"] = msg["To"] = address
    msg["Subject"] = "RailReserve delivery check"
    msg.set_content("RailReserve has connected this mailbox for signup codes and password recovery.")
    try:
        send_message(
            msg, dict(host=GMAIL, port=465, address=address, username=address, password=password)
        )
    except smtplib.SMTPAuthenticationError:
        raise SetupError("Google declined sign-in. Check the address and app password.") from None
    except (OSError, smtplib.SMTPException, ValueError):
        raise SetupError(
            "The test message could not be sent. Check Gmail access and retry.", 502
        ) from None
    with mailbox_db() as cur:
        cur.execute(
            """INSERT INTO smtp_sender (sender_id,address,encrypted_secret,connected_at)
                     VALUES (1,%s,%s,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE
                     address=%s,encrypted_secret=%s,connected_at=UTC_TIMESTAMP()""",
            (address, encrypted, address, encrypted),
        )
    return address


@click.command("connect-gmail")
def setup_gmail():
    """Connect the site's sender once from the server, without a RailReserve login."""
    if os.getenv("SMTP_FROM") or os.getenv("SMTP_HOST") != GMAIL:
        raise click.ClickException("Set SMTP_HOST=smtp.gmail.com and leave SMTP_FROM blank in .env.")
    try:
        mail_cipher()
        with mailbox_db() as cur:
            cur.execute("SELECT sender_id FROM smtp_sender WHERE sender_id=1")
            connected = cur.fetchone()
        if connected and not click.confirm("Gmail is already connected. Replace the sender?"):
            return
        click.echo("RailReserve  •  One-time email setup")
        click.echo(
            "Create an app password named RailReserve at https://myaccount.google.com/apppasswords"
        )
        click.echo("We will send one test email to your Gmail address.")
        address = click.prompt("Gmail address")
        secret = click.prompt("Google app password (hidden as you type)", hide_input=True)
        connect_gmail(address, secret)
    except (SetupError, DatabaseError) as exc:
        raise click.ClickException(str(exc)) from None
    except MySQLError:
        raise click.ClickException("Check the database connection and run init-portal.") from None
    click.echo("Gmail connected. Check your inbox. Passenger signup and recovery are ready.")
