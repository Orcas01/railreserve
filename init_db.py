"""
One-command database setup script.
Reads sql/01_schema.sql and sql/02_seed_data.sql and initializes MySQL.
Usage: python init_db.py
"""

from pathlib import Path

from db import get_connection, translate_mysql_error

BASE_DIR = Path(__file__).resolve().parent
SQL_FILES = [
    BASE_DIR / "sql" / "01_schema.sql",
    BASE_DIR / "sql" / "02_seed_data.sql",
    BASE_DIR / "sql" / "04_auth.sql",
    BASE_DIR / "sql" / "05_passenger_portal.sql",
    BASE_DIR / "sql" / "06_booking_rules.sql",
    BASE_DIR / "sql" / "07_verification.sql",
]


def execute_sql_file(cursor, path: Path) -> int:
    """Split and execute semicolon-delimited SQL statements from a file."""
    raw_sql = path.read_text(encoding="utf-8")
    lines = [
        line for line in raw_sql.splitlines() if not line.strip().startswith("--")
    ]
    cleaned = "\n".join(lines)
    statements = [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]

    for stmt in statements:
        cursor.execute(stmt)
    return len(statements)


def main():
    """Initialize schema and load sample data into MySQL."""
    conn = None
    try:
        conn = get_connection(include_db=False)
        cursor = conn.cursor()
        for sql_file in SQL_FILES:
            count = execute_sql_file(cursor, sql_file)
            print(f"[OK] Executed {sql_file.name} ({count} statements)")
        conn.commit()
        print("\nDatabase 'railway_reservation_db' is ready!")
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"[ERROR] Setup failed: {translate_mysql_error(exc)}")
        raise SystemExit(1)
    finally:
        if conn and conn.is_connected():
            conn.close()


if __name__ == "__main__":
    main()
