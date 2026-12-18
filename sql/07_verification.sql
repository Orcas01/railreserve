-- One pending email challenge per passenger address. No unverified account or password is stored.
CREATE TABLE IF NOT EXISTS signup_codes (
    email_key BINARY(32) PRIMARY KEY,
    challenge BINARY(32) NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    issued_at DATETIME(6) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    INDEX (expires_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS signup_limits (
    bucket BINARY(32) PRIMARY KEY,
    reset_at DATETIME NOT NULL,
    sends SMALLINT UNSIGNED NOT NULL,
    INDEX (reset_at)
) ENGINE=InnoDB;

-- An Aadhaar reference consists only of its final four digits.
CREATE TABLE IF NOT EXISTS booking_identity (
    booking_id INT NOT NULL,
    person_no TINYINT UNSIGNED NOT NULL,
    suffix CHAR(4) NOT NULL,
    encrypted_number VARBINARY(512),
    PRIMARY KEY(booking_id,person_no),
    FOREIGN KEY (booking_id,person_no) REFERENCES booking_passengers(booking_id,person_no)
      ON DELETE CASCADE
) ENGINE=InnoDB;

-- A single verified outgoing sender, configured by an authenticated administrator.
CREATE TABLE IF NOT EXISTS smtp_sender (
    sender_id TINYINT PRIMARY KEY CHECK (sender_id = 1),
    address VARCHAR(120) NOT NULL,
    encrypted_secret VARBINARY(512) NOT NULL,
    connected_at DATETIME NOT NULL
) ENGINE=InnoDB;
