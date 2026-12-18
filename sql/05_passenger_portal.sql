-- In-place MySQL upgrade. No timetable, pricing or inventory is seeded.
CREATE TABLE IF NOT EXISTS recent_searches (
 passenger_id INT NOT NULL, source_id INT NOT NULL, destination_id INT NOT NULL,
 journey_date DATE NOT NULL, class_code VARCHAR(4) NOT NULL, quota VARCHAR(32) NOT NULL,
 travellers TINYINT UNSIGNED NOT NULL, searched_at DATETIME(6) NOT NULL,
 PRIMARY KEY(passenger_id,source_id,destination_id,journey_date,class_code,quota,travellers),
 FOREIGN KEY(passenger_id) REFERENCES passengers(passenger_id) ON DELETE CASCADE,
 FOREIGN KEY(source_id) REFERENCES stations(station_id) ON DELETE CASCADE,
 FOREIGN KEY(destination_id) REFERENCES stations(station_id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS announcements (
 announcement_id INT AUTO_INCREMENT PRIMARY KEY, message VARCHAR(500) NOT NULL,
 published_at DATETIME NOT NULL, expires_at DATETIME
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS train_stops (
 train_id INT NOT NULL, sequence_no SMALLINT UNSIGNED NOT NULL, station_id INT NOT NULL,
 arrival TIME, departure TIME, day_offset SMALLINT UNSIGNED NOT NULL,
 PRIMARY KEY(train_id,sequence_no), FOREIGN KEY(train_id) REFERENCES trains(train_id) ON DELETE CASCADE,
 FOREIGN KEY(station_id) REFERENCES stations(station_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS train_running_days (
 train_id INT NOT NULL, weekday_no TINYINT UNSIGNED NOT NULL CHECK(weekday_no BETWEEN 0 AND 6),
 PRIMARY KEY(train_id,weekday_no), FOREIGN KEY(train_id) REFERENCES trains(train_id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS quota_inventory (
 schedule_id INT NOT NULL, quota VARCHAR(32) NOT NULL, available INT UNSIGNED NOT NULL,
 queue_kind ENUM('RAC','WL','REGRET'), queue_position INT UNSIGNED,
 PRIMARY KEY(schedule_id,quota), FOREIGN KEY(schedule_id) REFERENCES train_schedules(schedule_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS waitlist (
 schedule_id INT NOT NULL, quota VARCHAR(32) NOT NULL, booking_id INT NOT NULL,
 queue_kind ENUM('RAC','WL') NOT NULL, queue_position INT UNSIGNED NOT NULL,
 PRIMARY KEY(schedule_id,quota,queue_kind,queue_position),
 FOREIGN KEY(schedule_id,quota) REFERENCES quota_inventory(schedule_id,quota),
 FOREIGN KEY(booking_id) REFERENCES bookings(booking_id)
) ENGINE=InnoDB;
-- All component values are rupees per traveller except convenience (per order).
CREATE TABLE IF NOT EXISTS fare_components (
 schedule_id INT NOT NULL, quota VARCHAR(32) NOT NULL DEFAULT '',
 reservation DECIMAL(10,2) UNSIGNED NOT NULL, superfast DECIMAL(10,2) UNSIGNED NOT NULL,
 gst DECIMAL(10,2) UNSIGNED NOT NULL, convenience DECIMAL(10,2) UNSIGNED NOT NULL,
 source_ref VARCHAR(500) NOT NULL, PRIMARY KEY(schedule_id,quota),
 FOREIGN KEY(schedule_id) REFERENCES train_schedules(schedule_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS coach_layouts (
 layout_id INT AUTO_INCREMENT PRIMARY KEY, class_code VARCHAR(4) NOT NULL,
 layout_name VARCHAR(80) NOT NULL, source_ref VARCHAR(500) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS berths (
 layout_id INT NOT NULL, berth_no SMALLINT UNSIGNED NOT NULL,
 kind ENUM('Lower','Middle','Upper','Side Lower','Side Upper','Window','Aisle','Centre') NOT NULL,
 grid_x SMALLINT UNSIGNED NOT NULL, grid_y SMALLINT UNSIGNED NOT NULL,
 PRIMARY KEY(layout_id,berth_no), UNIQUE(layout_id,grid_x,grid_y),
 FOREIGN KEY(layout_id) REFERENCES coach_layouts(layout_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS schedule_coaches (
 coach_id INT AUTO_INCREMENT PRIMARY KEY, schedule_id INT NOT NULL, layout_id INT NOT NULL,
 coach_code VARCHAR(12) NOT NULL, UNIQUE(schedule_id,coach_code), UNIQUE(coach_id,layout_id),
 FOREIGN KEY(schedule_id) REFERENCES train_schedules(schedule_id),
 FOREIGN KEY(layout_id) REFERENCES coach_layouts(layout_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS booking_rules (
 topic VARCHAR(60) PRIMARY KEY, summary VARCHAR(800) NOT NULL, source_url VARCHAR(500) NOT NULL,
 checked_on DATE NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS seat_holds (
 token CHAR(32) PRIMARY KEY, passenger_id INT NOT NULL, schedule_id INT NOT NULL,
 quantity TINYINT UNSIGNED NOT NULL CHECK(quantity BETWEEN 1 AND 6), quota VARCHAR(32) NOT NULL,
 details JSON NOT NULL, quote JSON NOT NULL, rules_version VARCHAR(64) NOT NULL,
 created_at DATETIME(6) NOT NULL, expires_at DATETIME(6) NOT NULL,
 state ENUM('active','released','expired','failed','paid') NOT NULL DEFAULT 'active',
 booking_id INT UNIQUE, INDEX(schedule_id,state,expires_at), INDEX(passenger_id,state),
 FOREIGN KEY(passenger_id) REFERENCES passengers(passenger_id),
 FOREIGN KEY(schedule_id) REFERENCES train_schedules(schedule_id),
 FOREIGN KEY(booking_id) REFERENCES bookings(booking_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS berth_inventory (
 inventory_id INT AUTO_INCREMENT PRIMARY KEY, coach_id INT NOT NULL, layout_id INT NOT NULL,
 berth_no SMALLINT UNSIGNED NOT NULL, quota VARCHAR(32) NOT NULL DEFAULT '',
 blocked BOOLEAN NOT NULL DEFAULT FALSE, hold_token CHAR(32), booking_id INT,
 UNIQUE(coach_id,berth_no), CHECK(hold_token IS NULL OR booking_id IS NULL),
 FOREIGN KEY(coach_id,layout_id) REFERENCES schedule_coaches(coach_id,layout_id),
 FOREIGN KEY(layout_id,berth_no) REFERENCES berths(layout_id,berth_no),
 FOREIGN KEY(hold_token) REFERENCES seat_holds(token), FOREIGN KEY(booking_id) REFERENCES bookings(booking_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS booking_passengers (
 booking_id INT NOT NULL, person_no TINYINT UNSIGNED NOT NULL, full_name VARCHAR(100) NOT NULL,
 age TINYINT UNSIGNED NOT NULL, gender VARCHAR(12) NOT NULL, preference VARCHAR(24) NOT NULL,
 id_type VARCHAR(42) NOT NULL, PRIMARY KEY(booking_id,person_no),
 FOREIGN KEY(booking_id) REFERENCES bookings(booking_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS booking_berths (
 booking_id INT NOT NULL, person_no TINYINT UNSIGNED NOT NULL, inventory_id INT NOT NULL,
 PRIMARY KEY(booking_id,person_no), UNIQUE(booking_id,inventory_id),
 FOREIGN KEY(booking_id,person_no) REFERENCES booking_passengers(booking_id,person_no),
 FOREIGN KEY(inventory_id) REFERENCES berth_inventory(inventory_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS payment_attempts (
 token CHAR(32) PRIMARY KEY, method VARCHAR(24) NOT NULL, succeeded BOOLEAN NOT NULL,
 attempted_at DATETIME NOT NULL, FOREIGN KEY(token) REFERENCES seat_holds(token)
) ENGINE=InnoDB;
ALTER TABLE payments MODIFY payment_mode ENUM('UPI','Credit Card','Debit Card','Net Banking','Wallet','Pay Later') NOT NULL;
