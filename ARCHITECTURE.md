# SEVYA MVP: Technical Architecture

This document explains how the SEVYA MVP is built: how it is structured, what data it stores, the main workflows, how security works, and what still needs to change before production. It describes the code as of commit `c9f8457`. File references are relative to the repository root.

For setup instructions see [`README.md`](README.md). For the product description see [`SEVYA_Product_Overview.md`](SEVYA_Product_Overview.md).

---

## Contents

1. [System overview](#1-system-overview)
2. [Technology stack](#2-technology-stack)
3. [Backend structure](#3-backend-structure)
4. [Configuration](#4-configuration)
5. [Authentication & sessions](#5-authentication--sessions)
6. [Authorization (RBAC)](#6-authorization-rbac)
7. [Data model](#7-data-model)
8. [Booking lifecycle](#8-booking-lifecycle)
9. [Payments](#9-payments)
10. [Live location tracking](#10-live-location-tracking)
11. [Care Partner hiring pipeline](#11-care-partner-hiring-pipeline)
12. [Organizations & financial ledger](#12-organizations--financial-ledger)
13. [Supporting services](#13-supporting-services) (storage, maps, notifications, audit)
14. [Frontend architecture](#14-frontend-architecture)
15. [Known limitations & risks](#15-known-limitations--risks)
16. [Testing & migrations](#16-testing--migrations)
17. [API reference (route map)](#17-api-reference-route-map)

---

## 1. System overview

SEVYA has four kinds of users:

- **Customers** (families) book care.
- **Employees** (Care Partners) deliver care.
- **Organizations** are partner agencies with their own Care Partners.
- **Admins** are SEVYA's operations team.

The system is a **modular monolith**: one FastAPI process serves REST and WebSocket traffic, backed by PostgreSQL and S3-compatible object storage. The frontend is a set of static pages that talk to the API directly from the browser.

```mermaid
flowchart LR
    subgraph Browser
        FE["Static frontend<br/>HTML + vanilla JS + Leaflet"]
    end

    subgraph API["FastAPI app (single process)"]
        REST["REST /api/v1/*"]
        WS["WebSocket /api/v1/location/ws/*"]
        MEM[("In-memory state<br/>• OTP rate limiter<br/>• WS subscriber registry")]
    end

    PG[("PostgreSQL<br/>all business data")]
    S3[("MinIO / S3<br/>private documents")]
    NOM["Nominatim<br/>(geocoding)"]
    OSRM["OSRM<br/>(routing)"]
    TILES["Esri tile server<br/>(map tiles)"]

    FE -- "JSON + Bearer JWT" --> REST
    FE -- "auth frame + JSON" --> WS
    FE -- "tiles" --> TILES
    REST --> PG
    WS --> PG
    REST --> S3
    REST -- "server-side proxy" --> NOM
    REST -- "server-side proxy" --> OSRM
    REST --- MEM
    WS --- MEM
```

**Design choices worth knowing:**

- **Managed marketplace, not gig.** Care Partners can't take work until an admin has interviewed, onboarded and verified them (`verification_status = approved`). Every assignment path checks this.
- **Snapshotting.** A booking copies the service name and computed price when it is created (`service_name_snapshot`, `service_price_snapshot`), so later catalog edits don't change existing bookings or payments.
- **Geocoding and routing go through the backend.** The browser never calls Nominatim or OSRM directly, so the provider can be swapped and the required User-Agent can be set in one place.

---

## 2. Technology stack

| Layer | Choice | Notes |
|---|---|---|
| Web framework | FastAPI + Uvicorn (`uvicorn[standard]`) | Sync route handlers for REST; async for WebSockets and outbound HTTP |
| ORM | SQLAlchemy 2.x (typed `Mapped[...]` declarative) | Sync `Session`, one per request |
| DB driver | `psycopg` 3 (binary) | URL scheme `postgresql+psycopg://` |
| Migrations | Alembic | 17 linear revisions, `0001` → `0017` |
| Validation | Pydantic v2 + `pydantic-settings` | `extra="forbid"` on most request models |
| Auth | `python-jose` (JWT HS256), HMAC-SHA256 for OTPs, SHA-256 for refresh token hashes | `passlib[bcrypt]` is imported but no passwords exist |
| Object storage | `minio` Python SDK | Any S3-compatible endpoint |
| Maps | Leaflet 1.9.4 (unpkg CDN), Esri World Street Map tiles, Nominatim, OSRM | |
| Frontend | Plain HTML/CSS/JS, no bundler or framework | Served by any static file server |
| Tests | pytest + FastAPI `TestClient` + in-memory SQLite | 61 tests |

---

## 3. Backend structure

### 3.1 Layout

```
backend/app/
├── main.py                 FastAPI app, CORS, lifespan, /health
├── api/v1/router.py        Mounts every module router under /api/v1/<prefix>
├── core/
│   ├── config.py           Settings (pydantic-settings, reads backend/.env)
│   ├── database.py         engine, SessionLocal, Base, get_db()
│   ├── security.py         JWT, OTP hashing, sliding-window rate limiter
│   └── dependencies.py     get_current_user, require_roles(...)
├── infrastructure/
│   ├── storage/            MinioClientManager, StorageService, file validation
│   └── maps/               GeocodingProvider / RoutingProvider + Nominatim / OSRM impls
└── modules/
    ├── auth/               OTP login, refresh, logout        (users, otp_challenges, refresh_sessions)
    ├── users/              profile, admin user management
    ├── services/           service catalog                     (services)
    ├── bookings/           booking lifecycle & assignments     (bookings, booking_assignments)
    ├── payments/           mock payment gateway                (payments)
    ├── employees/          Care Partner profiles & documents   (employees, employee_documents)
    ├── employee_applications/  hiring pipeline                 (employee_applications, …_documents)
    ├── organizations/      partner agencies, ledger, reports   (organizations, organization_memberships, financial_ledger_entries)
    ├── location/           live tracking, geocode/route proxy  (employee_locations)
    ├── notifications/      in-app notifications                (notifications)
    ├── storage/            file metadata + authorization       (file_objects)
    └── audit/              audit log writer                    (audit_logs)
```

### 3.2 Layering inside a module

Every domain module uses the same four layers:

```mermaid
flowchart TB
    R["router.py<br/>HTTP shape: path, query params,<br/>Depends(get_db), Depends(require_roles)"]
    S["schemas.py<br/>Pydantic request/response models<br/>+ field-level business rules"]
    SV["service.py<br/>Business rules, state transitions,<br/>cross-module orchestration, commit()"]
    RP["repository.py<br/>SQLAlchemy queries only"]
    M["models.py<br/>ORM tables"]
    R --> S
    R --> SV
    SV --> RP
    RP --> M
```

- **Routers are thin.** They resolve dependencies and call one service method.
- **Services own the transaction.** Repositories `add`/`flush`, and the service calls `commit()` once at the end. Side effects such as notifications, audit logs and ledger entries are added to the same session before that commit, so they succeed or fail together with the main change.
- **Cross-module calls happen at the service level.** For example, `BookingService.employee_update_status` calls `OrganizationService.record_booking_completion_ledger` and `NotificationService.create_notification`. Some of these imports sit inside functions to avoid circular imports.
- **Errors** are raised as `fastapi.HTTPException` directly from services. Storage raises its own exceptions (`InvalidFileError`, `StorageUnavailableError`, `StorageObjectNotFoundError`), which the storage module turns into HTTP errors.

### 3.3 Request lifecycle

1. CORS middleware (`allow_origins=settings.CORS_ORIGINS`, default `["*"]`, no credentials).
2. Route matched under `/api/v1`.
3. `get_db()` opens a `SessionLocal` (autocommit off, autoflush off) and closes it after the response.
4. `require_roles(...)` → `get_current_active_user` → `get_current_user` decodes the Bearer JWT and loads the `User` row. The user must exist, have `is_active` set, and have `is_verified` set.
5. The service runs and commits.
6. FastAPI serializes the response through the module's `response_model`.

### 3.4 Startup

`main.py`'s `lifespan` calls `Base.metadata.create_all(bind=engine)` on every start, **in addition to** Alembic. This creates any missing tables but never alters existing ones. Treat **Alembic as the source of truth** (see [§15](#15-known-limitations--risks)).

---

## 4. Configuration

`backend/app/core/config.py` defines one `Settings` object. It is read from `backend/.env`, environment variables override it, and unknown keys are ignored.

| Group | Keys | Defaults / notes |
|---|---|---|
| Core | `APP_NAME`, `API_V1_PREFIX` | `"Sevya API"`, `/api/v1` |
| Database | `DATABASE_URL` | **required** |
| Secrets | `SECRET_KEY` (JWT signing), `OTP_SECRET` (OTP HMAC key), `ALGORITHM` | **required**, **required**, `HS256` |
| Token TTLs | `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | 15 min, 7 days |
| OTP | `OTP_EXPIRE_MINUTES`, `OTP_MAX_ATTEMPTS`, `OTP_RATE_LIMIT_*`, `OTP_VERIFY_RATE_LIMIT_*` | 5 min, 5 attempts, 5 sends/60 s, 10 verifies/60 s |
| Dev | `DEV_MODE`, `CORS_ORIGINS` | `false`, `["*"]` |
| Uploads | `MAX_DOCUMENT_SIZE_BYTES`, `ALLOWED_DOCUMENT_EXTENSIONS`, `ALLOWED_DOCUMENT_CONTENT_TYPES` | 5 MB; pdf/jpg/jpeg/png/webp |
| Storage | `MINIO_ENDPOINT`, `MINIO_PUBLIC_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET`, `MINIO_SECURE`, `MINIO_REGION`, `MINIO_PRESIGNED_URL_EXPIRY` | `localhost:9000`, bucket `sevya-private`, 300 s presigned URLs |
| Maps | `MAP_TILE_URL`, `MAP_ATTRIBUTION`, `GEOCODING_PROVIDER/BASE_URL/USER_AGENT/LANGUAGE`, `ROUTING_PROVIDER/BASE_URL` | Esri tiles, public Nominatim, public OSRM |
| Tracking | `LOCATION_MIN_UPDATE_INTERVAL_SECONDS`, `LOCATION_MIN_MOVEMENT_METERS`, `LOCATION_MAX_ACCURACY_METERS`, `LOCATION_STALE_AFTER_SECONDS`, `LOCATION_ARRIVAL_RADIUS_METERS` | 5 s, 10 m, 150 m, 60 s, 150 m |

`MINIO_PUBLIC_ENDPOINT` lets presigned URLs use a different hostname from the one the API uses internally, for example `minio:9000` inside Docker and `files.example.com` for browsers. That's why `MinioClientManager` keeps a separate client for presigning.

---

## 5. Authentication & sessions

There are no passwords. Login is mobile number + one-time password (OTP), and it issues a pair of JWTs.

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as API (AuthService)
    participant DB as PostgreSQL

    B->>A: POST /auth/send-otp {mobile_number}
    A->>A: rate limit "send_otp:<mobile>" (5 / 60s, in-memory)
    A->>A: otp = 6 random digits (secrets.randbelow)
    A->>DB: mark previous OTPs used; insert otp_challenges(otp_hash = HMAC-SHA256(OTP_SECRET, otp), expires_at = now+5m)
    alt DEV_MODE
        A-->>A: print "[SEVYA DEV OTP] <mobile>: <otp>" to stdout
        A->>DB: commit
        A-->>B: 200 "OTP sent"
    else production
        A->>DB: rollback
        A-->>B: 503 "OTP delivery provider is not configured"
    end

    B->>A: POST /auth/verify-otp {mobile_number, otp}
    A->>A: rate limit "verify_otp:<mobile>" (10 / 60s)
    A->>DB: latest unused challenge
    A->>A: expired? attempts ≥ 5? constant-time HMAC compare
    A->>DB: mark used; create user (role=customer) if new; set is_verified
    A->>DB: insert refresh_sessions(token_hash = SHA-256(refresh_jwt))
    A-->>B: {access_token, refresh_token, role, user_id, is_new_user, user}
```

**Mobile normalization:** spaces and dashes are removed. A bare 10-digit number gets `+91` prepended, and the result must match `^\+?[1-9]\d{9,14}$`.

**Tokens:**

| Token | Claims | Lifetime | Stored server-side? |
|---|---|---|---|
| Access | `sub`, `role`, `type="access"`, `iat`, `exp` | 15 min | No (stateless) |
| Refresh | `sub`, `type="refresh"`, `iat`, `exp`, `jti` (random) | 7 days | Yes, as a SHA-256 hash in `refresh_sessions` |

**Refresh rotation and reuse detection** (`POST /auth/refresh`):

1. Decode the JWT and require `type == "refresh"`.
2. Look up the session by token hash.
3. If the session is already **revoked**, the token is being reused, which suggests it was stolen. **All** of that user's sessions are revoked and the request returns 401.
4. If it's expired, revoke it and return 401.
5. Otherwise revoke the old session, then issue a new refresh token and a new access token.

**Logout** revokes the presented refresh session. Access tokens stay valid until they expire (up to 15 min).

**Role in the token:** `get_current_user` reloads the `User` row on every request, and `require_roles` checks the **DB** role, so a role change takes effect on the API immediately. The frontend, though, keeps the role it received at login, so users need to sign in again before their pages change.

---

## 6. Authorization (RBAC)

Roles are stored in `users.role`:

| Role | Who | Created by |
|---|---|---|
| `customer` | Families | Automatically on first OTP login |
| `employee` | Care Partners | Admin onboarding an application, admin `POST /employees`, or organization `POST /organizations/me/employees` |
| `organization_admin` (alias `organization`) | Partner agency owner | Organization application/creation (`_provision_org`) |
| `admin` | SEVYA operations | **Manually**; no API path creates admins |

Enforcement:

- `require_roles("admin")`, `require_roles("customer")` and so on are FastAPI dependencies on each route. Role-specific route prefixes (`/admin/...`, `/employee/...`, `/me/...`) make the split easy to see.
- **Row-level checks happen in services**, for example: a customer can read only bookings where `customer_id == user.id`; an employee only bookings they hold an active assignment for; an organization only its own employees and bookings; a location viewer must be the booking's customer, the assigned employee, or an admin; file access goes through `StorageService._authorize_file_access`.
- Converting roles has guards. An `admin` can't be turned into an employee or organization owner, and an existing `employee` can't become an organization owner.

---

## 7. Data model

There are 16 tables. Every primary key is a UUID stored as `String(36)`. Timestamps are `timestamptz` in UTC. Money is `Numeric` and computed as Python `Decimal`.

```mermaid
erDiagram
    users ||--o{ otp_challenges : "by mobile_number (no FK)"
    users ||--o{ refresh_sessions : has
    users ||--o| employees : "employee_profile"
    users ||--o{ bookings : "customer_id"
    users ||--o{ notifications : receives
    users ||--o{ organizations : "owner_user_id"

    organizations ||--o{ organization_memberships : has
    organizations ||--o{ employees : "organization_id (nullable)"
    organizations ||--o{ bookings : "organization_id (nullable)"
    organizations ||--o{ financial_ledger_entries : earns

    services ||--o{ bookings : "booked as"

    bookings ||--o{ booking_assignments : "assignment history"
    bookings ||--o{ payments : "paid by"
    bookings ||--o| employee_locations : "latest position"
    bookings ||--o| financial_ledger_entries : "booking_earning"

    employees ||--o{ booking_assignments : assigned
    employees ||--o{ employee_documents : uploads
    employees ||--o{ employee_locations : shares

    employee_applications ||--o{ employee_application_documents : uploads
    employee_applications |o--o| employees : "onboarded_employee_id"

    file_objects }o--|| users : "owner_user_id"
    employee_documents |o--o| file_objects : "file_object_id"
    employee_application_documents |o--o| file_objects : "file_object_id"
```

### 7.1 Key tables

| Table | Purpose | Notable columns |
|---|---|---|
| `users` | Every account | `mobile_number` (unique), `email` (unique, nullable), `role`, `is_active`, `is_verified`, `profile_completed` |
| `otp_challenges` | Issued OTPs | `otp_hash` (HMAC), `expires_at`, `attempts`, `is_used` |
| `refresh_sessions` | Refresh-token allow-list | `token_hash` (unique), `revoked`, `expires_at` |
| `services` | Catalog | `slug` (unique), `base_price`, `booking_unit` (`visit` \| `day`), `min_booking_days`, `includes_driver`, `requires_live_tracking`, `is_active`, `is_bookable` |
| `bookings` | A booked job | `booking_reference` (`SEV-XXXXXXXX`), `status`, price/name **snapshots**, `scheduled_date` / `booking_days` / `scheduled_end_date`, pickup address + `latitude/longitude`, optional destination (`destination_*`), `tracking_consent`, `service_details` (JSON), rating fields, `organization_id` |
| `booking_assignments` | Who was asked or assigned, over time | `employee_id`, `assigned_by`, `employee_response_status` (`pending` / `accepted` / `rejected` / `superseded`) |
| `payments` | Payment attempts | `payment_reference` (`PAY-XXXXXXXX`), `amount`, `currency=INR`, `payment_method`, `gateway_provider="sevya_mock_gateway"`, `status` (`created` / `paid` / `failed` / `refunded`) |
| `employees` | Care Partner profile | `employee_code` (`EMP-XXXXXX`), `verification_status`, `is_available`, `account_status`, `organization_id` |
| `employee_documents` | ID/address/photo proofs | `document_type`, `verification_status`, `file_object_id` |
| `employee_applications` | Hiring pipeline | `application_reference`, `status`, `interview_status`, `interview_score` (1–10), `onboarded_employee_id` |
| `organizations` | Partner agencies | `organization_code`, `status`, `commission_rate_percent` (default 15.00), `employee_share_percent` (default 70.00), `owner_user_id` |
| `organization_memberships` | User ↔ org | `membership_role`, `status` |
| `financial_ledger_entries` | Earnings and settlements | `entry_type`, `gross_amount`, `platform_commission_amount`, `organization_share_amount`, `employee_payable_amount`, `status` (`payable` → settled), `settlement_reference` |
| `employee_locations` | **Latest** position per booking (upserted, not a history) | `latitude/longitude` `Numeric(9,6)`, `accuracy`, `recorded_at` (device), `received_at` (server) |
| `notifications` | In-app inbox | `notification_type`, `title`, `message`, `is_read`, `booking_id` |
| `file_objects` | Metadata for every stored object | `entity_type/entity_id/document_type`, `bucket_name`, `object_key`, `checksum` (SHA-256), `verification_status` |
| `audit_logs` | Who did what | `actor_user_id`, `action`, `entity_type`, `entity_id`, `metadata_json` |

---

## 8. Booking lifecycle

### 8.1 State machine

```mermaid
stateDiagram-v2
    [*] --> pending : customer POST /bookings
    pending --> confirmed : payment verified (auto)<br/>or admin
    confirmed --> assigned : admin / org assigns employee
    confirmed --> accepted : employee self-claims (POST /employee/{id}/claim)
    assigned --> accepted : employee accepts
    assigned --> confirmed : employee rejects (back to pool)
    accepted --> in_progress : employee "Start"
    in_progress --> completed : employee "Complete"
    pending --> cancelled
    confirmed --> cancelled
    assigned --> cancelled
    accepted --> cancelled
    completed --> [*]
    cancelled --> [*]
```

The customer UI shows six steps: **Booked → Confirmed → Partner Assigned → Accepted → Started → Completed**. These map to the statuses `pending → confirmed → assigned → accepted → in_progress → completed`.

Rules, from `backend/app/modules/bookings/service.py`:

| Actor | Allowed |
|---|---|
| Admin (`PATCH /bookings/admin/{id}/status`) | Exactly the `ALLOWED_ADMIN_TRANSITIONS` table above. Moving to `confirmed` sends job notifications to eligible employees |
| Customer cancel | Only while `pending`, `confirmed`, `assigned` or `accepted` |
| Employee progress | `accepted → in_progress → completed` only, and only with an **accepted** active assignment |
| Customer rating | 1–5 stars + feedback, after completion |

### 8.2 Creating a booking: pricing and minimums

`BookingService.create_booking`:

1. Booking for someone else (`recipient_user_id` ≠ self) is **rejected**: family management isn't built yet.
2. The service must have `is_active` and `is_bookable` set.
3. `booking_days ≥ service.min_booking_days`, otherwise 422. Home Nurse uses `min_booking_days = 7`, which is where the "minimum 1 week" rule comes from.
4. `scheduled_end_date = scheduled_date + (booking_days − 1)`.
5. **Price** = `base_price × booking_days` when `booking_unit == "day"`, otherwise `base_price`. The result is stored as `service_price_snapshot`.
6. A unique `SEV-` reference is generated (up to 10 random attempts) and the booking starts in `pending`.

### 8.3 Three ways a Care Partner gets a job

```mermaid
flowchart LR
    C[confirmed booking] -->|"Admin: POST /bookings/admin/{id}/assign"| AS[assigned<br/>assignment = pending]
    C -->|"Org: POST /organizations/me/bookings/{id}/assign"| AS
    C -->|"Employee: POST /bookings/employee/{id}/claim"| AC[accepted<br/>assignment = accepted]
    AS -->|employee accepts| AC
    AS -->|employee rejects| C
```

- **Admin assign** needs status `confirmed` and no active assignment. **Reassign** marks the previous assignment `superseded`.
- **Organization assign** can only use the org's own employees (who must be active, approved and available), and only for bookings not owned by another org. It sets `bookings.organization_id`, which later decides who gets the ledger entry.
- **Self-claim** locks the row (`get_by_id_for_update`, i.e. `SELECT … FOR UPDATE`), so two employees can't claim the same booking. It notifies the customer, and the employee's organization if they have one.
- Every path runs the **eligibility check** (`_validate_eligible_employee`): the user is active, `verification_status == "approved"`, and `is_available` is set.

### 8.4 On completion

When an employee marks a booking `completed` and `booking.organization_id` is set, `OrganizationService.record_booking_completion_ledger` writes the earnings split ([§12](#12-organizations--financial-ledger)). It runs in the same transaction, and a second call returns the existing entry instead of writing another.

---

## 9. Payments

There is **no real payment provider**. `PaymentService` simulates one (`gateway_provider = "sevya_mock_gateway"`).

```mermaid
sequenceDiagram
    participant C as Customer
    participant P as PaymentService
    participant N as NotificationService
    C->>P: POST /payments/initiate {booking_id, payment_method}
    P->>P: own booking? not cancelled/completed? not already paid?
    P-->>C: payment (status=created, gateway_order_id=order_xxx, amount = price snapshot)
    C->>P: POST /payments/{id}/verify {gateway_payment_id?, simulate_failure?}
    alt simulate_failure
        P-->>C: 402, payment.status = failed
    else success
        P->>P: status = paid, paid_at = now
        P->>P: booking pending → confirmed
        P->>N: notify_eligible_agents_for_booking (new_job_request to every approved+available employee)
        P-->>C: payment (paid)
    end
```

- `cash_on_delivery` is accepted as a method and skips the order id.
- Admin `POST /payments/{id}/refund` works only on `paid` payments.
- **Integrating a real gateway** (e.g. Razorpay/Stripe) means: create the order with the provider in `initiate`, and replace `verify` with **server-side signature verification** or a **webhook**. Right now the customer's own client marks the payment as paid ([§15](#15-known-limitations--risks)).

---

## 10. Live location tracking

### 10.1 Components

| Piece | File |
|---|---|
| WebSocket endpoints + REST fallbacks | `backend/app/modules/location/router.py` |
| Throttling, arrival detection, access rules | `backend/app/modules/location/service.py` |
| Per-booking subscriber registry (in-memory) | `backend/app/modules/location/connection_manager.py` |
| Browser: GPS watch, WS clients, reconnect, heartbeat | `frontend/js/maps/map-service.js` |
| Browser: map rendering | `frontend/js/maps/live-tracking-map.js`, `location-picker.js` |

### 10.2 Protocol

Both sockets **authenticate with the first message**, not the URL, so the token doesn't end up in proxy or access logs:

```mermaid
sequenceDiagram
    autonumber
    participant E as Employee browser
    participant S as API
    participant M as WS manager (memory)
    participant C as Customer browser

    C->>S: WS /location/ws/customer/{booking_id}
    C->>S: {"type":"auth","token":"<access JWT>"}
    S->>S: decode JWT, check viewer may see booking
    S->>M: subscribe(booking_id, socket)
    S-->>C: {"type":"location_snapshot", latitude, longitude, is_stale, ...}

    E->>S: WS /location/ws/employee
    E->>S: {"type":"auth","token":"<access JWT>"}
    S-->>E: {"type":"authenticated","user_id":...}
    loop navigator.geolocation.watchPosition
        E->>S: {"type":"location","booking_id","latitude","longitude","accuracy","recorded_at"}
        S->>S: validate: employee holds ACCEPTED assignment, booking in accepted/in_progress, tracking consent
        S->>S: reject if accuracy > 150 m
        S->>S: skip if < 5 s AND < 10 m since last stored point
        S->>S: upsert employee_locations (latest only)
        S->>M: broadcast location_update
        M-->>C: {"type":"location_update", ...}
        opt within 150 m of booking pickup lat/lng, first time
            S->>S: create "partner_arrived" notification
            M-->>C: {"type":"partner_arrived","distance_meters":...}
        end
        S-->>E: {"type":"ack","data":...}
    end
    E->>S: {"type":"stop","booking_id"}
    S-->>E: {"type":"stopped"}
```

Both sockets support `{"type":"ping"}` → `{"type":"pong"}` heartbeats. Close codes: **4401** (auth frame missing or invalid) and **4403** (authenticated but not allowed).

REST equivalents exist for clients without WebSockets: `POST /location/employee/update`, `POST /location/employee/stop`, and `GET /location/bookings/{id}/latest`. A position older than 60 s is reported with `is_stale: true`.

### 10.3 Notes

- **Arrival is measured against the booking's pickup coordinates** (`bookings.latitude/longitude`), not the `destination_*` fields. The `partner_arrived` notification is created at most once per booking.
- **ETA** ("Arriving in ~X min") is calculated in the browser from the OSRM route returned by `GET /location/route`.
- **Only the latest point is stored**, so there is no route history for later review.
- `LocationConnectionManager` is a Python dict inside one process. With more than one Uvicorn worker or instance, a customer connected to worker A **won't receive** updates sent to worker B. The code comment suggests switching to Redis Pub/Sub ([§15](#15-known-limitations--risks)).

---

## 11. Care Partner hiring pipeline

```mermaid
stateDiagram-v2
    [*] --> submitted : public POST /employee-applications (+ document uploads)
    submitted --> under_review
    under_review --> shortlisted
    submitted --> interview_scheduled : admin action=schedule
    under_review --> interview_scheduled
    shortlisted --> interview_scheduled
    interview_scheduled --> interview_passed : action=pass (score >= 7/10 required)
    interview_scheduled --> rejected : action=fail
    interview_passed --> approved : admin status update
    approved --> onboarded : POST /admin/{id}/onboard
    onboarded --> [*]
    rejected --> [*]
```

- **The strict interview rule is enforced in the schema.** `EmployeeApplicationInterviewRequest` rejects `action="pass"` without `interview_score ≥ 7`. The service also refuses `approved` unless `interview_status == "passed"`.
- **Onboarding** (`EmployeeApplicationService.onboard_application`):
  1. Reuses the user with that mobile number (changing their role to `employee`) or creates a new user.
  2. Creates an `employees` row with an `EMP-XXXXXX` code, `verification_status = "pending"` and `is_available = false`.
  3. Links the application through `onboarded_employee_id` and writes an audit log.
  4. Turns any `IntegrityError` (duplicate email or mobile) into a 409.
- **After onboarding** the admin still has to **verify** the employee (`PATCH /employees/{id}/verification` → `approved`) and the employee has to switch **availability** on (`PATCH /employees/me/availability`). Only then do they appear in eligible lists or job notifications.
- Applicants upload documents to `POST /employee-applications/{id}/documents`, which goes through the storage pipeline ([§13.1](#131-document-storage)).

---

## 12. Organizations & financial ledger

Organizations are partner agencies that bring their own Care Partners and get a share of the bookings those Care Partners complete.

### 12.1 Onboarding

- **Public application:** `POST /organizations/apply` creates the org with status `submitted`. An admin approves it with `PATCH /organizations/{id}/status`.
- **Admin creation:** `POST /organizations` creates it already approved.
- `_provision_org` creates the owner user, or upgrades an existing customer with that mobile number, to `organization_admin`. It then generates an `organization_code`, adds an `organization_memberships` row and writes an audit log.
- Org admins onboard their own agents with `POST /organizations/me/employees`. These agents still need **SEVYA verification** (`verification_status == approved`) before they can be assigned.

### 12.2 Revenue split (per completed booking)

`record_booking_completion_ledger` writes one `booking_earning` entry, using the org's rates (configurable per org with `PATCH /organizations/admin/{id}/financial-config`):

```
gross               = booking.service_price_snapshot
platform_commission = round(gross × commission_rate_percent / 100)   # default 15%
employee_payable    = round(gross × employee_share_percent  / 100)   # default 70%
organization_share  = gross − platform_commission − employee_payable  # default 15%
status              = "payable"
```

Example: a ₹1,000 booking at the default rates gives SEVYA ₹150, the employee ₹700 and the organization ₹150. All amounts are `Decimal`, rounded by `_money()`.

### 12.3 Settlement & reporting

- Orgs see their earnings (`/me/earnings`, `/me/earnings/summary`), request payouts (`POST /me/settlements/request`), and get reports, including CSV export (`/me/reports`).
- Admins move ledger entries through statuses with `PATCH /organizations/admin/earnings/{entry_id}/status`.
- The org dashboard has a live map of its agents (`/me/agent-locations`).

**Important:** there is **no ledger entry for bookings without an organization**, i.e. SEVYA's own employees. Platform revenue for those exists only as `payments` rows.

---

## 13. Supporting services

### 13.1 Document storage

```mermaid
flowchart LR
    U[UploadFile] --> V{"validate_upload_file"}
    V -->|ext allow-list| V2
    V2{"declared content-type<br/>== expected for ext"} --> V3
    V3{"size <= 5 MB, non-empty"} --> V4
    V4{"magic bytes match<br/>(PDF / JPEG / PNG / WEBP)"} --> K
    K["object key:<br/>{entity-prefix}/{entity_id}/{document_type}/{uuid}{ext}"] --> P["MinIO put_object<br/>(private bucket, auto-created)"]
    P --> F["file_objects row<br/>(checksum SHA-256, owner, status)"]
```

- The original filename is sanitized and saved only as metadata. The stored name is a random UUID, so paths can't be guessed.
- Downloads go either **through the API** (`GET /storage/files/{id}/download`) or through a **short-lived presigned URL** (`POST /storage/files/{id}/download-url`, 300 s). Both check `_authorize_file_access` first: admins can access everything, owners their own files, and organizations their own employees' files.
- Tests swap in `InMemoryStorageService`, so no MinIO is needed.

### 13.2 Maps, geocoding, routing

`backend/app/infrastructure/maps/` defines `GeocodingProvider` and `RoutingProvider` interfaces, with `NominatimProvider` and `OsrmProvider` implementations called through `httpx`.

| Endpoint | Purpose |
|---|---|
| `GET /location/config` | Tile URL, attribution, tracking thresholds for the frontend (no auth) |
| `GET /location/geocode/search?q=` | Address search (location picker) |
| `GET /location/geocode/reverse?lat=&lon=` | Pin → address |
| `GET /location/route?...` | Road route + distance/duration (ETA, employee navigation) |

> The public Nominatim and OSRM servers are for **light use only** and have usage policies (rate limits, a User-Agent that identifies you). Production needs self-hosted or commercial providers. Change `GEOCODING_*` / `ROUTING_*` to switch.

### 13.3 Notifications

- `notifications` is an **in-app inbox only**. There is no SMS, email or push.
- It's written inside the same transaction as the event that caused it. Notification types: `new_job_request` (sent to every approved + available employee when a booking becomes `confirmed`), `partner_assigned`, `org_agent_claimed_job`, `service_in_progress`, `service_completed`, `partner_arrived`.
- `has_booking_notification` prevents duplicates (e.g. one arrival alert per booking).
- The frontend **polls** `GET /notifications/my` for the navbar bell (`initNavbarNotifications` in `api.js`). The only real-time push is `partner_arrived` over the tracking WebSocket.

### 13.4 Audit log

`record_audit_log(db, actor_user_id, action, entity_type, entity_id, metadata)` adds an `audit_logs` row in the caller's transaction. It's used for hiring actions, onboarding, organization creation and approval, assignments, claims, and ledger status changes. There's **no API to read it** yet; query it directly in the DB.

---

## 14. Frontend architecture

### 14.1 Shape

- **One HTML file per screen**, each with inline `<script>` page logic. There's no router, bundler or framework, and `frontend/` can be hosted on any static host or CDN.
- **Shared code:**
  - `js/api.js`: the `apiRequest()` fetch wrapper, `AuthStorage`, silent token refresh, RBAC navbar, page guard, notification bell, and HTML escaping helpers.
  - `js/maps/map-service.js`: the API base URL, a WS URL builder, `EmployeeLocationSharer` (GPS + WebSocket + heartbeat + reconnect), and the customer tracking client (stale-timer + reconnect).
  - `js/maps/location-picker.js`: address search, GPS, and a draggable pin used when booking.
  - `js/maps/live-tracking-map.js`: draws the partner marker, destination and route.
- **Styling:** a single `css/styles.css`. It includes the senior-friendly **Large Text (A+)** mode.

### 14.2 Pages by role

| Role | Pages |
|---|---|
| Public | `index.html`, `about.html`, `contact.html`, `services.html` (catalog + booking), `login.html`, `partners.html`, `partners-apply.html`, `organization-apply.html` |
| Customer | `customer-dashboard.html` (status timeline, partner card, live map, rating), `bookings.html`, `profile.html` |
| Employee | `employee.html` (open jobs, my jobs, accept/reject, start/complete, location sharing) |
| Organization | `organization-dashboard.html`, `organization-employees.html`, `organization-earnings.html` |
| Admin | `admin.html`, `admin-dashboard.html` (analytics), `admin-bookings.html` (assign/reassign + live map), `admin-applications.html` (hiring), `admin-employees.html`, `admin-organizations.html`, `admin-services.html` |

### 14.3 Auth on the client

- After `verify-otp`, `AuthStorage.setSession` stores `sevya_access_token`, `sevya_refresh_token` and `sevya_user` in **localStorage**.
- `apiRequest` adds `Authorization: Bearer …`. On a **401** it calls `/auth/refresh` once, saves the rotated tokens and retries the request. If the refresh fails, it clears the session.
- `enforcePageAccess([...roles], contentEl, gateEl)` hides a page's content from the wrong role. This is **only for UX**; the API enforces the real access rules.
- `login.html` sends each role to its landing page after login, and new customers go to profile onboarding.

---

## 15. Known limitations & risks

Ordered roughly by how much they matter before going live.

| # | Area | Issue | Impact | Suggested fix |
|---|---|---|---|---|
| 1 | Payments | **The customer's own client confirms payment** (`POST /payments/{id}/verify`). There's no gateway signature check | Anyone can mark their own booking paid without paying | Integrate a real gateway; confirm through a server-side signature check or webhook only |
| 2 | Auth | No SMS provider; OTP works only with `DEV_MODE=true`, which prints OTPs to stdout | Can't sign in in production; OTPs leak into logs if `DEV_MODE` is left on | Integrate an SMS provider; make sure `DEV_MODE=false` in prod |
| 3 | Scaling | OTP rate limiter and WebSocket subscriber registry live **in process memory** | Rate limits reset on restart and aren't shared between workers; live tracking breaks with more than one worker or instance | Move both to Redis (counters + Pub/Sub) |
| 4 | Schema | `create_all()` on startup **and** Alembic | Schema drift: tables can be created outside migrations, and migrations can then fail | Remove `create_all` from `lifespan`; run `alembic upgrade head` on deploy |
| 5 | Security | `CORS_ORIGINS=["*"]`; tokens stored in `localStorage` | Any XSS can steal the 7-day refresh token | Restrict CORS to known origins; consider httpOnly cookies for the refresh token; add a CSP |
| 6 | Ops | No admin bootstrap | Manual DB step on every new environment | Add a CLI command, e.g. `python -m app.create_admin <mobile>` |
| 7 | Maps | Public Nominatim/OSRM servers | Rate limiting / ToS violations under real traffic | Self-host or use a commercial provider |
| 8 | Ledger | Only org bookings create ledger entries | No unified revenue ledger for SEVYA-employed staff | Write entries for all completed bookings |
| 9 | Tracking | Only the latest location is stored | No trip history for disputes or audits | Append-only location history with a retention policy |
| 10 | Infra | Docker Hub `minio/minio` image no longer freely available | Local setup friction | Document an alternative S3-compatible server, or use managed S3 |
| 11 | Code hygiene | Two seed scripts (`backend/seed_services.py` has a hard-coded `/mnt/e/...` path; `app/seed_services.py`) | Confusing; overlapping data | Merge into one `python -m app.seed_services` |
| 12 | Deprecation | `HTTP_422_UNPROCESSABLE_ENTITY` warning from Starlette | Will break on a future Starlette upgrade | Use `HTTP_422_UNPROCESSABLE_CONTENT` |

**Not present yet** (worth planning): containerization (Dockerfile/compose), CI pipeline, structured logging and request IDs, health checks for DB and storage, backups, and an observability stack.

---

## 16. Testing & migrations

### 16.1 Tests

- `backend/tests/conftest.py` sets env defaults (`DATABASE_URL=sqlite+pysqlite:///:memory:`, test secrets, `DEV_MODE=true`) **before** importing the app. It uses a `StaticPool` in-memory SQLite engine with `PRAGMA foreign_keys=ON`, overrides `get_db`, swaps `StorageService` for `InMemoryStorageService`, and resets the OTP rate limiter.
- Suites: `test_auth`, `test_users`, `test_employees`, `test_services`, `test_bookings`, `test_payments`, `test_hiring_and_audit`, `test_storage`, `test_location`, `test_organizations`, plus `test_e2e_journey` (apply → interview → onboard → book → pay → assign → track → complete).
- Run: `cd backend && python -m pytest -q` (61 passed at the time of writing).
- **Caveat:** SQLite ignores some PostgreSQL behaviour, such as `SELECT … FOR UPDATE` row locking and some type and timezone handling. Concurrency paths like self-claim aren't really exercised. Consider a Postgres-backed CI job.

### 16.2 Migrations

Linear history in `backend/alembic/versions/`:

| Rev | Change |
|---|---|
| 0001–0003 | `users`, `otp_challenges`, `refresh_sessions`; `updated_at`; profile fields |
| 0004 | `employees`, `employee_documents` |
| 0005 | `services` |
| 0006 | `bookings`, `booking_assignments` |
| 0007 | `payments` |
| 0008 | `employee_applications` (+ documents), `audit_logs` |
| 0009 | `file_objects` |
| 0010 | Booking location fields, `employee_locations` |
| 0011 | Service rules (`min_booking_days`, `booking_unit`, driver/tracking flags), strict interview fields |
| 0012 | `notifications` |
| 0013 | Booking rating |
| 0014 | `bookings.service_details` (JSON) |
| 0015 | `organizations`, `organization_id` FKs, destination ("From/To") fields |
| 0016 | Org `license_number`, `tax_id` |
| 0017 | Org workforce extensions, `organization_memberships`, `financial_ledger_entries` |

Workflow for schema changes:

```bash
cd backend
# 1. edit app/modules/<domain>/models.py
python -m alembic revision --autogenerate -m "describe change"
# 2. review the generated file in alembic/versions/ (autogenerate is not perfect)
python -m alembic upgrade head
```

`alembic/env.py` reads `DATABASE_URL` from app settings and imports every module's models so autogenerate can see all tables. **New modules must be added to the imports there, and in `app/main.py` and `tests/conftest.py`.**

---

## 17. API reference (route map)

All routes live under `/api/v1`. Live schemas: <http://localhost:8000/docs>.

| Module (prefix) | Customer | Employee | Organization (`/me`) | Admin | Public |
|---|---|---|---|---|---|
| **auth** `/auth` | | | | | `POST send-otp`, `verify-otp`, `refresh`, `logout` |
| **users** `/users` | `GET/PUT /me` | `GET/PUT /me` | | `GET /`, `GET /{id}`, `PATCH /{id}/status` | |
| **services** `/services` | | | | `GET /admin`, `GET /admin/{id}`, `POST /`, `PUT /{id}`, `PATCH /{id}/status`, `PATCH /{id}/bookability` | `GET /`, `GET /{id}` |
| **bookings** `/bookings` | `POST /`, `GET /my`, `GET /{id}`, `PATCH /{id}/cancel`, `POST /{id}/rate` | `GET /employee/available`, `POST /employee/{id}/claim`, `GET /employee/my`, `GET /employee/{id}`, `PATCH /employee/{id}/response`, `PATCH /employee/{id}/status` | | `GET /admin`, `GET /admin/analytics`, `GET /admin/{id}`, `GET /admin/{id}/assignments`, `GET /admin/{id}/eligible-employees`, `POST /admin/{id}/assign`, `POST /admin/{id}/reassign`, `PATCH /admin/{id}/status` | |
| **payments** `/payments` | `POST /initiate`, `POST /{id}/verify`, `GET /my`, `GET /booking/{id}` | | | `GET /admin`, `POST /{id}/refund` | |
| **employees** `/employees` | | `GET/PUT /me`, `GET/POST /me/documents`, `PATCH /me/availability` | | `GET /`, `POST /`, `GET/PATCH /{id}`, `PATCH /{id}/status`, `PATCH /{id}/verification`, `GET /{id}/documents`, `PATCH /{id}/documents/{doc_id}` | |
| **employee-applications** `/employee-applications` | | | | `GET /admin`, `GET /admin/{id}`, `PATCH /admin/{id}/status`, `PATCH /admin/{id}/interview`, `POST /admin/{id}/onboard` | `POST /`, `/{id}/documents` |
| **organizations** `/organizations` | | | `GET/PUT /me`, `dashboard`, `employees` (CRUD, status, documents, jobs, earnings), `bookings` (list, detail, eligible, assign, reassign), `available-bookings`, `assignments`, `agent-locations`, `earnings`, `earnings/summary`, `settlements`, `settlements/request`, `reports` | `GET /`, `POST /`, `GET /{id}/details`, `PATCH /{id}/status`, `PATCH /admin/{id}/financial-config`, `PATCH /admin/earnings/{entry_id}/status` | `POST /apply` |
| **location** `/location` | `GET /bookings/{id}/latest`, `WS /ws/customer/{booking_id}` | `POST /employee/update`, `POST /employee/stop`, `WS /ws/employee` | | (latest location) | `GET /config`. Any signed-in user: `geocode/search`, `geocode/reverse`, `route` |
| **notifications** `/notifications` | `GET /my`, `PATCH /{id}/read`, `POST /read-all` (all roles) | ↔ | ↔ | ↔ | |
| **storage** `/storage` | `POST /upload`, `GET /files/{id}`, `GET /files/{id}/download`, `POST /files/{id}/download-url`, `DELETE /files/{id}` (authorization in service) | ↔ | ↔ | ↔ | |

Plus `GET /health` (outside `/api/v1`).
