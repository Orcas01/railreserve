# Entity-Relationship (ER) Diagram & Conceptual Design

## 1. Visual ER Diagram (Mermaid)

```mermaid
erDiagram
    STATIONS ||--o{ TRAINS : "source_station"
    STATIONS ||--o{ TRAINS : "destination_station"
    TRAINS ||--|{ TRAIN_CLASSES : "offers"
    TRAINS ||--o{ TRAIN_SCHEDULES : "runs_on"
    TRAIN_CLASSES ||--o{ TRAIN_SCHEDULES : "allocates_seats"
    PASSENGERS ||--o{ BOOKINGS : "makes"
    TRAIN_SCHEDULES ||--o{ BOOKINGS : "reserves"
    BOOKINGS ||--|| PAYMENTS : "paid_by"

    STATIONS {
        int station_id PK
        varchar station_code UK
        varchar station_name
        varchar city
        varchar state
    }
    TRAINS {
        int train_id PK
        varchar train_number UK
        varchar train_name
        enum train_type
        int source_station_id FK
        int destination_station_id FK
        time departure_time
        time arrival_time
    }
    TRAIN_CLASSES {
        int class_id PK
        int train_id FK
        enum class_code
        int total_seats
        decimal base_fare
    }
    TRAIN_SCHEDULES {
        int schedule_id PK
        int train_id FK
        int class_id FK
        date journey_date
        int available_seats
        enum status
    }
    PASSENGERS {
        int passenger_id PK
        varchar full_name
        varchar email UK
        varchar phone UK
        int age
        enum gender
        timestamp created_at
    }
    BOOKINGS {
        int booking_id PK
        varchar pnr_number UK
        int passenger_id FK
        int schedule_id FK
        int seats_booked
        decimal total_fare
        enum booking_status
        timestamp booking_date
    }
    PAYMENTS {
        int payment_id PK
        int booking_id FK
        decimal amount
        enum payment_mode
        enum payment_status
        varchar transaction_ref UK
        timestamp paid_at
    }
```

> Tip: For a printable high-resolution diagram for slides or PDF submission, open [er_diagram.html](er_diagram.html) in any browser and press `Ctrl+P` -> **Save as PDF**.

---

## 2. Relationships & Cardinality Summary

| Relationship | Cardinality | Explanation |
| :--- | :---: | :--- |
| `STATIONS` → `TRAINS` (Source) | **1 : N** | One station can be the starting point for many trains; each train has one source station. |
| `STATIONS` → `TRAINS` (Destination) | **1 : N** | One station can be the destination for many trains; each train has one destination station. |
| `TRAINS` → `TRAIN_CLASSES` | **1 : N** | One train offers multiple coach classes (`SL`, `3A`, `2A`, `1A`, `CC`); each class configuration belongs to one train. |
| `TRAINS` → `TRAIN_SCHEDULES` | **1 : N** | One train runs on many journey dates. |
| `TRAIN_CLASSES` → `TRAIN_SCHEDULES` | **1 : N** | Each class configuration has separate seat availability per journey date. |
| `PASSENGERS` → `BOOKINGS` | **1 : N** | One passenger can book many tickets over time; each booking belongs to one passenger. |
| `TRAIN_SCHEDULES` → `BOOKINGS` | **1 : N** | One scheduled train+class+date can hold many ticket bookings. |
| `BOOKINGS` ↔ `PAYMENTS` | **1 : 1** | Each booking has one corresponding payment/refund record (`UNIQUE(booking_id)`). |
