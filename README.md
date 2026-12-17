# RailReserve | Railway Reservation Management System (1BCS303)

A Railway Reservation Management System built with **MySQL**, **Python (Flask)**, and **HTML/CSS/JavaScript** for the Database Management Systems (`1BCS303`) course project.

---

## Project Structure

```text
railreserve/
├── app.py                   # Flask REST API & web server (explicit parameterized MySQL queries)
├── auth.py                  # Account access, password recovery and internal admin commands
├── db.py                    # MySQL connection helper & friendly error translator
├── init_db.py               # One-command database + seed data initializer
├── requirements.txt         # Python dependencies
├── .env.example             # Sample MySQL connection settings
├── sql/
│   ├── 01_schema.sql        # 3NF 7-table schema, PK/FK/UNIQUE/CHECK constraints & indexes
│   ├── 02_seed_data.sql     # Sample stations, trains, classes, upcoming schedules & bookings
│   ├── 03_queries.sql       # Analytical & reporting SQL queries (JOINs, GROUP BY, subqueries, EXPLAIN, transactions)
│   └── 04_auth.sql          # Account table for new and existing databases
├── templates/
│   ├── landing.html         # Station, trip planner and departure board
│   ├── login.html           # Passenger and administrator ticket counters
│   ├── partials/            # Shared hall, train, station artwork and page sections
│   └── index.html           # Web portal (Book, PNR/Cancel, CRUD, ER Diagram, SQL Reports)
├── static/
│   ├── assets/              # Local fonts, photos, artwork and credits
│   ├── css/
│   └── js/
├── docs/
│   ├── PROJECT_REPORT.md    # Project report (Requirements, ER, Normalization, Queries, App)
│   ├── ER_DIAGRAM.md        # Mermaid ER diagram + entity/cardinality specification
│   └── er_diagram.html      # Printable standalone ER diagram (open in browser -> Print/PDF)
└── tests/
    ├── test_auth.py
    └── test_app.py          # Automated Flask API & SQL static validation tests
```

---

## Quick Setup Guide (On Any Laptop with MySQL / XAMPP)

### Step 1: Start MySQL
- **If using XAMPP (Windows/Mac):** Open XAMPP Control Panel and click **Start** on **MySQL** (default user: `root`, empty password).
- **If using MySQL Server / Workbench:** Ensure the MySQL service is running and note your `root` password.

### Step 2: Configure Environment
Copy `.env.example` to `.env` and edit `DB_PASSWORD` if your MySQL `root` user has a password:

```bash
cp .env.example .env
```
*(On Windows PowerShell: `copy .env.example .env`)*

Generate a private session key with `python -c "import secrets; print(secrets.token_hex(32))"` and put the result in `SECRET_KEY` in the untracked `.env` file. Set `PUBLIC_URL` to the actual app address for recovery links. Without a persistent key, restarting the server invalidates sessions and reset links.

### Step 3: Install Python Packages
```bash
pip install -r requirements.txt
```

### Step 4: Prepare the database

**Existing database** — To add sign-in while preserving all passenger records and bookings, run this command once.

```bash
python -m flask --app app init-auth
```

**New database only** — The full initializer **deletes and recreates the railway database**, including accounts. Use it only when starting from scratch.

```bash
python init_db.py
```

For a manual installation on an empty database, run `sql/01_schema.sql`, `sql/02_seed_data.sql` and `sql/04_auth.sql` in that order.

### Step 5: Start the Web Application
```bash
python app.py
```
Open **`http://127.0.0.1:5000`** in your browser.

---

## Planning a journey

Search by city, station name or code, or choose a departure from the board. The public `GET /api/timetable` endpoint reads the project's stations, routes, fares and upcoming schedules. The board uses Indian Standard Time and the schedule status saved in MySQL. Select **Refresh** to fetch updates. The route map also includes routes without a scheduled departure.

**Book now** carries the chosen departure and seat count through passenger login or registration. The portal checks availability again and asks for confirmation. The server checks the departure time and remaining seats while holding the schedule lock. PNR details and bookings require authentication.

The sample schedules cover the first two days after database initialization. When they run out, the board shows route times for reference and marks each train unavailable. An administrator can add future departures under **Manage Data → Schedules**. Reinitializing the database erases existing accounts and bookings.

On the landing page, **Login** starts the train and plays synthesized sound when the browser allows audio. Use **Skip** or Escape to go straight to the counters. Reduced motion uses a short, silent fade. Opening `/login` directly bypasses the departure.

## Using the ticket office

Open `/` for the station, `/login` for both counters, or `/login?counter=passenger` for passenger sign-in. The local Mac launcher uses port 5001. Set `CONTACT_URL` to a help address (including `mailto:`) or support page. It defaults to the project's issue tracker.

- Passenger signup creates a new passenger and account together. Existing sample passenger records have no credentials. A matching email or phone blocks registration to prevent taking over earlier bookings.
- The passenger portal at `/portal` supports booking up to six seats, reprinting e-tickets, checking PNRs and cancelling the signed-in passenger's bookings. Payments are simulated.
- Administrators can access management, reports and all bookings. Create an administrator locally using the command below. Use a private password when prompted. No demo administrator is installed.

```bash
python -m flask --app app create-admin admin@example.com
```

For emailed recovery links, configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` and any required `SMTP_USER` and `SMTP_PASSWORD` for a STARTTLS mail server. Links expire after 15 minutes. A successful reset invalidates previous links and sessions. For an offline demo, an administrator can verify the user's identity and generate a private link locally with the same `SECRET_KEY` and `PUBLIC_URL` as the running app.

```bash
python -m flask --app app reset-link passenger user@example.com
```

Use `admin` in place of `passenger` for staff recovery. For HTTPS deployments set `COOKIE_SECURE=1` and disable debugging. Use a production server and add request throttling before serving public traffic.

Photo credits and licenses are in [static/assets/credits.txt](static/assets/credits.txt). Font licenses are alongside the local font files.

## Running Automated Tests
```bash
pytest -v
```
