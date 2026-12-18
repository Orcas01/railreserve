-- ============================================================================
-- Railway Reservation Management System
-- File: sql/02_seed_data.sql
-- Purpose: Populates sample data for testing and local development.
--          Uses CURDATE() offsets so schedules stay in the future.
-- ============================================================================

USE railway_reservation_db;

-- 1. Stations (PNBE has no departing trains in the initial seed set)
INSERT INTO stations (station_id, station_code, station_name, city, state) VALUES
(1, 'NDLS', 'New Delhi Railway Station',  'New Delhi', 'Delhi'),
(2, 'BCT',  'Mumbai Central',             'Mumbai',    'Maharashtra'),
(3, 'HWH',  'Howrah Junction',            'Kolkata',   'West Bengal'),
(4, 'SBC',  'KSR Bengaluru City',         'Bengaluru', 'Karnataka'),
(5, 'MAS',  'MGR Chennai Central',        'Chennai',   'Tamil Nadu'),
(6, 'JP',   'Jaipur Junction',            'Jaipur',    'Rajasthan'),
(7, 'PUNE', 'Pune Junction',              'Pune',      'Maharashtra'),
(8, 'PNBE', 'Patna Junction',             'Patna',     'Bihar');

-- 2. Trains
INSERT INTO trains (train_id, train_number, train_name, train_type, source_station_id, destination_station_id, departure_time, arrival_time) VALUES
(1, '12951', 'Mumbai Rajdhani Express',  'Rajdhani',  1, 2, '16:55:00', '08:35:00'),
(2, '12301', 'Howrah Rajdhani Express',  'Rajdhani',  1, 3, '16:50:00', '09:55:00'),
(3, '12002', 'Jaipur Shatabdi Express',  'Shatabdi',  1, 6, '06:00:00', '10:30:00'),
(4, '12627', 'Karnataka Express',        'Superfast', 1, 4, '20:20:00', '12:00:00'),
(5, '12124', 'Deccan Queen Superfast',   'Superfast', 7, 2, '07:15:00', '10:25:00'),
(6, '12607', 'Lalbagh Express',          'Express',   5, 4, '15:30:00', '21:35:00');

-- 3. Train Classes (Seat capacity & base fare per train/class)
INSERT INTO train_classes (class_id, train_id, class_code, total_seats, base_fare) VALUES
(1,  1, '3A', 72,  2150.00),
(2,  1, '2A', 48,  3050.00),
(3,  1, '1A', 24,  4950.00),
(4,  2, '3A', 72,  2250.00),
(5,  2, '2A', 48,  3200.00),
(6,  3, 'CC', 78,  1150.00),
(7,  3, '1A', 20,  2400.00),
(8,  4, 'SL', 144,  890.00),
(9,  4, '3A', 72,  2350.00),
(10, 5, 'CC', 78,   420.00),
(11, 5, '2A', 48,   850.00),
(12, 6, 'SL', 120,  310.00),
(13, 6, 'CC', 72,   680.00);

-- 4. Train Schedules (Upcoming dates relative to today)
--    available_seats reflects confirmed bookings below!
INSERT INTO train_schedules (schedule_id, train_id, class_id, journey_date, available_seats, status) VALUES
(1,  1, 1,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 69,  'Scheduled'),
(2,  1, 2,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 46,  'Scheduled'),
(3,  1, 3,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 24,  'Scheduled'),
(4,  1, 1,  DATE_ADD(CURDATE(), INTERVAL 2 DAY), 72,  'Scheduled'),
(5,  2, 4,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 70,  'Scheduled'),
(6,  2, 5,  DATE_ADD(CURDATE(), INTERVAL 2 DAY), 48,  'Scheduled'),
(7,  3, 6,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 74,  'Scheduled'),
(8,  3, 7,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 20,  'Scheduled'),
(9,  4, 8,  DATE_ADD(CURDATE(), INTERVAL 1 DAY), 142, 'Scheduled'),
(10, 4, 9,  DATE_ADD(CURDATE(), INTERVAL 2 DAY), 72,  'Delayed'),
(11, 5, 10, DATE_ADD(CURDATE(), INTERVAL 1 DAY), 78,  'Scheduled'),
(12, 6, 12, DATE_ADD(CURDATE(), INTERVAL 1 DAY), 120, 'Scheduled');

-- 5. Passengers
INSERT INTO passengers (passenger_id, full_name, email, phone, age, gender) VALUES
(1, 'Aarav Sharma', 'aarav.sharma@example.com', '9876543210', 24, 'Male'),
(2, 'Priya Patel',  'priya.patel@example.com',  '9876543211', 28, 'Female'),
(3, 'Rohan Verma',  'rohan.verma@example.com',  '9876543212', 31, 'Male'),
(4, 'Ananya Iyer',  'ananya.iyer@example.com',  '9876543213', 22, 'Female'),
(5, 'Kabir Singh',  'kabir.singh@example.com',  '9876543214', 45, 'Male'),
(6, 'Meera Nair',   'meera.nair@example.com',   '9876543215', 35, 'Female');

-- 6. Bookings (Includes Confirmed and Cancelled records)
INSERT INTO bookings (booking_id, pnr_number, passenger_id, schedule_id, seats_booked, total_fare, booking_status) VALUES
(1, 'PNR1002001', 1, 1, 3, 6450.00, 'Confirmed'),
(2, 'PNR1002002', 2, 2, 2, 6100.00, 'Confirmed'),
(3, 'PNR1002003', 1, 5, 2, 4500.00, 'Confirmed'),
(4, 'PNR1002004', 3, 7, 4, 4600.00, 'Confirmed'),
(5, 'PNR1002005', 4, 9, 2, 1780.00, 'Confirmed'),
(6, 'PNR1002006', 2, 3, 1, 4950.00, 'Cancelled');

-- 7. Payments
INSERT INTO payments (payment_id, booking_id, amount, payment_mode, payment_status, transaction_ref) VALUES
(1, 1, 6450.00, 'UPI',         'Success',  'TXN9001001'),
(2, 2, 6100.00, 'Credit Card', 'Success',  'TXN9001002'),
(3, 3, 4500.00, 'Net Banking', 'Success',  'TXN9001003'),
(4, 4, 4600.00, 'Debit Card',  'Success',  'TXN9001004'),
(5, 5, 1780.00, 'UPI',         'Success',  'TXN9001005'),
(6, 6, 4950.00, 'UPI',         'Refunded', 'TXN9001006');
