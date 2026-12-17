-- ============================================================================
-- Railway Reservation Management System (1BCS303)
-- File: sql/01_schema.sql
-- Purpose: Creates the normalized (3NF) MySQL database, tables, constraints,
--          and performance indexes.
-- Compatible with: MySQL 8.0+ and MariaDB 10.4+ (XAMPP)
-- ============================================================================

DROP DATABASE IF EXISTS railway_reservation_db;
CREATE DATABASE railway_reservation_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE railway_reservation_db;

-- ----------------------------------------------------------------------------
-- 1. STATIONS: Master list of railway stations (3NF: city/state depend only on station_id)
-- ----------------------------------------------------------------------------
CREATE TABLE stations (
    station_id   INT AUTO_INCREMENT PRIMARY KEY,
    station_code VARCHAR(10)  NOT NULL UNIQUE,
    station_name VARCHAR(100) NOT NULL,
    city         VARCHAR(60)  NOT NULL,
    state        VARCHAR(60)  NOT NULL
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 2. TRAINS: Master list of trains and their primary route & timings
-- ----------------------------------------------------------------------------
CREATE TABLE trains (
    train_id               INT AUTO_INCREMENT PRIMARY KEY,
    train_number           VARCHAR(10)  NOT NULL UNIQUE,
    train_name             VARCHAR(100) NOT NULL,
    train_type             ENUM('Rajdhani', 'Shatabdi', 'Express', 'Superfast', 'Local') NOT NULL,
    source_station_id      INT          NOT NULL,
    destination_station_id INT          NOT NULL,
    departure_time         TIME         NOT NULL,
    arrival_time           TIME         NOT NULL,
    -- MySQL disallows cascading updates on columns used by chk_different_stations.
    CONSTRAINT fk_trains_source
        FOREIGN KEY (source_station_id) REFERENCES stations(station_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_trains_destination
        FOREIGN KEY (destination_station_id) REFERENCES stations(station_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_different_stations
        CHECK (source_station_id <> destination_station_id)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 3. TRAIN_CLASSES: Seat capacity & base fare per class for each train (1NF/2NF)
-- ----------------------------------------------------------------------------
CREATE TABLE train_classes (
    class_id    INT AUTO_INCREMENT PRIMARY KEY,
    train_id    INT            NOT NULL,
    class_code  ENUM('SL', '3A', '2A', '1A', 'CC') NOT NULL,
    total_seats INT            NOT NULL,
    base_fare   DECIMAL(10, 2) NOT NULL,
    CONSTRAINT fk_classes_train
        FOREIGN KEY (train_id) REFERENCES trains(train_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT uq_train_class
        UNIQUE (train_id, class_code),
    CONSTRAINT chk_total_seats
        CHECK (total_seats > 0),
    CONSTRAINT chk_base_fare
        CHECK (base_fare > 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 4. TRAIN_SCHEDULES: Daily running instances & real-time seat availability
-- ----------------------------------------------------------------------------
CREATE TABLE train_schedules (
    schedule_id     INT AUTO_INCREMENT PRIMARY KEY,
    train_id        INT  NOT NULL,
    class_id        INT  NOT NULL,
    journey_date    DATE NOT NULL,
    available_seats INT  NOT NULL,
    status          ENUM('Scheduled', 'Delayed', 'Cancelled') NOT NULL DEFAULT 'Scheduled',
    CONSTRAINT fk_schedules_train
        FOREIGN KEY (train_id) REFERENCES trains(train_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_schedules_class
        FOREIGN KEY (class_id) REFERENCES train_classes(class_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT uq_train_class_date
        UNIQUE (train_id, class_id, journey_date),
    CONSTRAINT chk_available_seats
        CHECK (available_seats >= 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 5. PASSENGERS: Registered passenger profiles (eliminates duplicate contact data)
-- ----------------------------------------------------------------------------
CREATE TABLE passengers (
    passenger_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name    VARCHAR(100) NOT NULL,
    email        VARCHAR(120) NOT NULL UNIQUE,
    phone        VARCHAR(15)  NOT NULL UNIQUE,
    age          INT          NOT NULL,
    gender       ENUM('Male', 'Female', 'Other') NOT NULL,
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_passenger_age
        CHECK (age BETWEEN 1 AND 120)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 6. BOOKINGS: Ticket reservations linking passengers to a specific schedule
-- ----------------------------------------------------------------------------
CREATE TABLE bookings (
    booking_id     INT AUTO_INCREMENT PRIMARY KEY,
    pnr_number     VARCHAR(12)    NOT NULL UNIQUE,
    passenger_id   INT            NOT NULL,
    schedule_id    INT            NOT NULL,
    seats_booked   INT            NOT NULL,
    total_fare     DECIMAL(10, 2) NOT NULL,
    booking_status ENUM('Confirmed', 'Waitlisted', 'Cancelled') NOT NULL DEFAULT 'Confirmed',
    booking_date   TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_bookings_passenger
        FOREIGN KEY (passenger_id) REFERENCES passengers(passenger_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_bookings_schedule
        FOREIGN KEY (schedule_id) REFERENCES train_schedules(schedule_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_seats_booked
        CHECK (seats_booked BETWEEN 1 AND 6),
    CONSTRAINT chk_total_fare
        CHECK (total_fare >= 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 7. PAYMENTS: Payment and refund tracking (3NF: isolated from booking details)
-- ----------------------------------------------------------------------------
CREATE TABLE payments (
    payment_id      INT AUTO_INCREMENT PRIMARY KEY,
    booking_id      INT            NOT NULL,
    amount          DECIMAL(10, 2) NOT NULL,
    payment_mode    ENUM('UPI', 'Credit Card', 'Debit Card', 'Net Banking') NOT NULL,
    payment_status  ENUM('Success', 'Failed', 'Refunded') NOT NULL DEFAULT 'Success',
    transaction_ref VARCHAR(40)    NOT NULL UNIQUE,
    paid_at         TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_payments_booking
        FOREIGN KEY (booking_id) REFERENCES bookings(booking_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT uq_booking_payment
        UNIQUE (booking_id),
    CONSTRAINT chk_payment_amount
        CHECK (amount >= 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- PERFORMANCE INDEXES (CO3: Query Optimization)
-- ----------------------------------------------------------------------------
-- Speeds up searching trains between a source and destination station
CREATE INDEX idx_trains_route
    ON trains (source_station_id, destination_station_id);

-- Speeds up filtering schedules by journey date and train
CREATE INDEX idx_schedule_date_train
    ON train_schedules (journey_date, train_id, class_id);

-- Speeds up passenger booking history lookups
CREATE INDEX idx_bookings_passenger
    ON bookings (passenger_id);

-- Speeds up status-filtered booking reports
CREATE INDEX idx_bookings_status
    ON bookings (booking_status);
