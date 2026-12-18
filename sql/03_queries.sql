-- ============================================================================
-- Railway Reservation Management System
-- File: sql/03_queries.sql
-- Purpose: Analytical, reporting, and transactional SQL queries
--          (JOINs, Aggregates, Subqueries, EXPLAIN, and ACID Transactions).
-- ============================================================================

USE railway_reservation_db;

-- ----------------------------------------------------------------------------
-- QUERY 1: Search Available Trains Between Two Stations (Multi-Table INNER JOIN)
-- Joins the stations table twice using aliases (src and dst).
-- ----------------------------------------------------------------------------
SELECT
    ts.schedule_id,
    t.train_number,
    t.train_name,
    t.train_type,
    src.station_code AS source_code,
    dst.station_code AS destination_code,
    t.departure_time,
    t.arrival_time,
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
WHERE src.station_code = 'NDLS'
  AND dst.station_code = 'BCT'
  AND ts.journey_date >= CURDATE()
  AND ts.available_seats > 0
ORDER BY ts.journey_date, t.departure_time;


-- ----------------------------------------------------------------------------
-- QUERY 2: Complete PNR Ticket Lookup (6-Table JOIN)
-- Retrieves passenger, train, route, class, and payment details in one query.
-- ----------------------------------------------------------------------------
SELECT
    b.pnr_number,
    b.booking_status,
    b.seats_booked,
    b.total_fare,
    p.full_name       AS passenger_name,
    p.phone,
    t.train_number,
    t.train_name,
    src.station_code  AS from_station,
    dst.station_code  AS to_station,
    ts.journey_date,
    tc.class_code,
    pay.payment_mode,
    pay.payment_status,
    pay.transaction_ref
FROM bookings b
INNER JOIN passengers p     ON b.passenger_id = p.passenger_id
INNER JOIN train_schedules ts ON b.schedule_id = ts.schedule_id
INNER JOIN trains t         ON ts.train_id = t.train_id
INNER JOIN train_classes tc ON ts.class_id = tc.class_id
INNER JOIN stations src     ON t.source_station_id = src.station_id
INNER JOIN stations dst     ON t.destination_station_id = dst.station_id
LEFT  JOIN payments pay     ON b.booking_id = pay.booking_id
WHERE b.pnr_number = 'PNR1002001';


-- ----------------------------------------------------------------------------
-- QUERY 3: Revenue & Confirmed Tickets Per Train (GROUP BY + HAVING + Aggregate)
-- Aggregates revenue only for Confirmed bookings using SUM and COUNT.
-- ----------------------------------------------------------------------------
SELECT
    t.train_number,
    t.train_name,
    COUNT(b.booking_id) AS confirmed_bookings,
    COALESCE(SUM(b.seats_booked), 0) AS total_seats_sold,
    COALESCE(SUM(b.total_fare), 0.00) AS total_revenue
FROM trains t
INNER JOIN train_schedules ts ON t.train_id = ts.train_id
INNER JOIN bookings b         ON ts.schedule_id = b.schedule_id
WHERE b.booking_status = 'Confirmed'
GROUP BY t.train_id, t.train_number, t.train_name
HAVING total_revenue > 1000
ORDER BY total_revenue DESC;


-- ----------------------------------------------------------------------------
-- QUERY 4: Seat Occupancy Percentage Per Train Schedule (Calculated Metrics)
-- ----------------------------------------------------------------------------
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
ORDER BY occupancy_pct DESC, ts.journey_date ASC;


-- ----------------------------------------------------------------------------
-- QUERY 5: Trains Earning Above Average Train Revenue (Scalar Subquery)
-- Uses a nested subquery in HAVING to compare against the global average.
-- ----------------------------------------------------------------------------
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
);


-- ----------------------------------------------------------------------------
-- QUERY 6: Frequent Passengers With More Than 1 Booking (Correlated Subquery)
-- ----------------------------------------------------------------------------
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
ORDER BY total_bookings DESC;


-- ----------------------------------------------------------------------------
-- QUERY 7: Stations With Zero Departing Trains (LEFT JOIN + IS NULL)
-- Finds stations that currently have no departing trains scheduled.
-- ----------------------------------------------------------------------------
SELECT
    s.station_id,
    s.station_code,
    s.station_name,
    s.city
FROM stations s
LEFT JOIN trains t ON s.station_id = t.source_station_id
WHERE t.train_id IS NULL;


-- ----------------------------------------------------------------------------
-- QUERY 8: Query Optimization Check Using EXPLAIN (Uses idx_trains_route)
-- Verifies composite index usage instead of a full table scan.
-- ----------------------------------------------------------------------------
EXPLAIN
SELECT
    t.train_number,
    t.train_name,
    t.departure_time
FROM trains t
WHERE t.source_station_id = 1
  AND t.destination_station_id = 2;


-- ----------------------------------------------------------------------------
-- QUERY 9: Atomic Ticket Booking Transaction (Prevents Overbooking)
-- Uses START TRANSACTION + SELECT ... FOR UPDATE row locking.
-- Note: Wrap in application logic to ROLLBACK if available_seats < requested.
-- ----------------------------------------------------------------------------
START TRANSACTION;

-- Step A: Lock the schedule row so two users cannot grab the last seat together
SELECT available_seats
FROM train_schedules
WHERE schedule_id = 1
FOR UPDATE;

-- Step B: Deduct seats (CHECK constraint available_seats >= 0 also protects DB)
UPDATE train_schedules
SET available_seats = available_seats - 1
WHERE schedule_id = 1 AND available_seats >= 1;

-- Step C: Insert booking and payment (example values)
INSERT INTO bookings (pnr_number, passenger_id, schedule_id, seats_booked, total_fare, booking_status)
VALUES ('PNR9990001', 5, 1, 1, 2150.00, 'Confirmed');

INSERT INTO payments (booking_id, amount, payment_mode, payment_status, transaction_ref)
VALUES (LAST_INSERT_ID(), 2150.00, 'UPI', 'Success', 'TXN9990001');

-- Rollback in this static script so sample data remains unmodified when run manually
ROLLBACK;
