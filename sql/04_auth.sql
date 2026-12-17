-- Apply to the selected railway database. Existing reservations stay untouched.
-- Passenger credentials use the email on their passenger profile.
CREATE TABLE IF NOT EXISTS accounts (
    account_id      INT AUTO_INCREMENT PRIMARY KEY,
    role            ENUM('passenger','admin') NOT NULL,
    passenger_id    INT UNIQUE,
    admin_email     VARCHAR(120) UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    auth_version    INT NOT NULL DEFAULT 1,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_account_passenger FOREIGN KEY (passenger_id)
      REFERENCES passengers(passenger_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_account_identity CHECK (
      (role = 'passenger' AND passenger_id IS NOT NULL AND admin_email IS NULL)
      OR (role = 'admin' AND passenger_id IS NULL AND admin_email IS NOT NULL)
    )
) ENGINE=InnoDB;
