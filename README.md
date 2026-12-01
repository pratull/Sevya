# SEVYA — Managed Care & Assistance Platform (MVP)

SEVYA lets families book vetted, interviewed, and live-tracked Care Partners for elderly parents (hospital visits, diagnostic visits, multi-day home nursing, everyday help).

The MVP has two parts:

| Part | Tech | Location |
|---|---|---|
| **Backend API** | Python, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, MinIO (S3) | [`backend/`](backend/) |
| **Frontend** | Static HTML + vanilla JS + Leaflet maps (no build step) | [`frontend/`](frontend/) |

- Product overview: [`SEVYA_Product_Overview.md`](SEVYA_Product_Overview.md)
- Technical deep dive: [`ARCHITECTURE.md`](ARCHITECTURE.md)

---

## 1. Prerequisites

| Tool | Version | Why |
|---|---|---|
| Python | 3.12+ (tested on 3.12 and 3.14) | Backend runtime |
| Docker | any recent | Runs PostgreSQL locally (recommended) |
| PostgreSQL | 16+ | Main database (Docker or native) |
| S3-compatible object storage | MinIO or equivalent | Document uploads only. **Optional** — the API starts without it; only upload/download endpoints fail |
| A modern browser | — | Frontend; location sharing needs Geolocation permission |

---

## 2. Quick start (local development)

All commands are run from the repository root unless stated otherwise.

### 2.1 Configure environment

```bash
cp backend/.env.example backend/.env
```

Fill in `backend/.env`. Minimal working values for local development:

```dotenv
APP_NAME=Sevya API
DATABASE_URL=postgresql+psycopg://sevya:sevya_dev_password@localhost:5434/sevya
SECRET_KEY=<generate: python3 -c "import secrets;print(secrets.token_urlsafe(48))">
OTP_SECRET=<generate a different one the same way>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
OTP_EXPIRE_MINUTES=5
OTP_MAX_ATTEMPTS=5

MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=sevya-minio
MINIO_SECRET_KEY=<at least 8 characters>
MINIO_BUCKET=sevya-private
MINIO_SECURE=false
MINIO_REGION=us-east-1
MINIO_PRESIGNED_URL_EXPIRY=300

# REQUIRED locally: there is no SMS provider yet. With DEV_MODE=true the OTP
# is printed to the API server's console. With false, /auth/send-otp returns 503.
DEV_MODE=true
```

> **Never commit `backend/.env`.** It is git-ignored. Use different secrets in every environment.
>
> Every setting and its default lives in [`backend/app/core/config.py`](backend/app/core/config.py). Map, geocoding, routing and live-tracking thresholds have sensible defaults and can be left out.

### 2.2 Start PostgreSQL

User, password, database and port **must match `DATABASE_URL`**:

```bash
docker run -d --name sevya-postgres \
  -p 5434:5432 \
  -e POSTGRES_USER=sevya \
  -e POSTGRES_PASSWORD=sevya_dev_password \
  -e POSTGRES_DB=sevya \
  -v sevya-pgdata:/var/lib/postgresql/data \
  postgres:16-alpine
```

Next time just run `docker start sevya-postgres`.

### 2.3 (Optional) Start object storage

Document uploads (partner applications, employee documents) go to an S3-compatible bucket. Point `MINIO_ENDPOINT` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` at any MinIO or S3-compatible server you have access to. The bucket is created automatically on first upload.

> MinIO no longer publishes free public Docker images, so `docker pull minio/minio` may fail. Use an existing MinIO deployment or another S3-compatible server. Without storage, the rest of the app works; upload/download endpoints return a storage error.

### 2.4 Install backend dependencies

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

> Don't copy a virtualenv between machines (or from Windows/WSL to Linux). Always create it fresh.

### 2.5 Create the database schema

```bash
# still inside backend/ with the venv active
python -m alembic upgrade head
```

### 2.6 Seed the service catalog

```bash
python -m app.seed_services   # 3 core services: Hospital, Diagnostic, Home Nurse (7-day minimum)
python seed_services.py       # optional: adds Companionship, Errands, Home Assistance, Transportation
```

Both scripts are idempotent (safe to re-run).

### 2.7 Run the API

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Health check: <http://localhost:8000/health>
- Interactive API docs (Swagger): <http://localhost:8000/docs>

### 2.8 Run the frontend

In a second terminal:

```bash
cd frontend
python3 -m http.server 5500
```

Open <http://localhost:5500/index.html>.

The frontend calls `http://localhost:8000/api/v1` by default. To point it at a different API, run this in the browser console:

```js
localStorage.setItem("sevya_api_base", "https://your-api-host/api/v1");
```

---

## 3. Signing in and creating users for each role

Login is **mobile number + 6-digit OTP**. A 10-digit number is treated as Indian (`+91` is added).

1. Go to `login.html`, enter a mobile number, click **Send OTP**.
2. Look at the **API server console** for a line like `[SEVYA DEV OTP] +919876543210: 123456`.
3. Enter the OTP. A new number is created as a **customer**.

| Role | How to get one | Lands on |
|---|---|---|
| `customer` | Any new mobile number that signs in | `services.html` (or profile onboarding) |
| `admin` | **No sign-up path.** Sign in once as a customer, then promote in the DB (below) | `admin-dashboard.html` |
| `employee` (Care Partner) | Apply on `partners-apply.html` → admin schedules interview → passes (score ≥ 7/10) → approves → onboards → verifies. Or created by an admin / organization directly | `employee.html` |
| `organization_admin` | Apply on `organization-apply.html` → admin approves on `admin-organizations.html` | `organization-dashboard.html` |

**Promote your first admin:**

```bash
docker exec -it sevya-postgres psql -U sevya -d sevya \
  -c "UPDATE users SET role='admin' WHERE mobile_number='+919876543210';"
```

Then sign out and sign in again so the new role is in your token.

### Trying the full booking flow

1. **Customer:** pick a service on `services.html`, choose date/time and location on the map, book, then pay. Payment is a **mock gateway**, so no real money moves. A successful payment moves the booking from `pending` to `confirmed`.
2. **Admin** assigns an approved, available employee on `admin-bookings.html`, **or** the **employee** takes the job from *Available Open Jobs* on `employee.html`.
3. **Employee** accepts, starts **Live Location Sharing**, marks the job *Started* and then *Completed*.
4. **Customer** watches the live map / ETA on `customer-dashboard.html` and rates the visit afterwards.

---

## 4. Running tests

```bash
cd backend
source .venv/bin/activate
python -m pytest -q
```

Tests use an **in-memory SQLite** database and an in-memory storage fake, so Postgres and MinIO are not needed. Expected result: `61 passed`.

---

## 5. Project layout

```
sevya-mvp/
├── README.md                    ← you are here
├── ARCHITECTURE.md              ← technical deep dive
├── SEVYA_Product_Overview.md    ← product description
├── backend/
│   ├── .env.example             ← copy to .env
│   ├── requirements.txt
│   ├── alembic.ini, alembic/    ← database migrations (0001 … 0017)
│   ├── seed_services.py         ← optional extra services
│   ├── app/
│   │   ├── main.py              ← FastAPI app, CORS, /health
│   │   ├── core/                ← config, DB session, JWT/OTP security, auth dependencies
│   │   ├── api/v1/router.py     ← mounts every module under /api/v1
│   │   ├── infrastructure/      ← MinIO storage + map providers (Nominatim, OSRM)
│   │   ├── modules/<domain>/    ← router / schemas / service / repository / models per domain
│   │   └── seed_services.py     ← core services seed
│   └── tests/                   ← pytest suite
└── frontend/
    ├── *.html                   ← one page per screen (customer / employee / org / admin)
    ├── css/styles.css
    ├── js/api.js                ← fetch wrapper, token storage/refresh, RBAC page guard
    ├── js/maps/                 ← Leaflet map service, location picker, live tracking
    └── assets/                  ← images
```

---

## 6. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `/auth/send-otp` returns **503 "OTP delivery provider is not configured"** | `DEV_MODE` is not `true` in `backend/.env`. |
| Can't find the OTP | It's printed in the **uvicorn terminal**, not the browser. |
| `connection refused` on port **5434** | Postgres isn't running (`docker start sevya-postgres`), or the port in `DATABASE_URL` doesn't match. |
| `password authentication failed` | The container was first created with different credentials. They are fixed when the volume is created: `docker rm -f sevya-postgres && docker volume rm sevya-pgdata`, then re-run step 2.2. **This deletes local data.** |
| Upload/download returns a storage error | Object storage isn't reachable at `MINIO_ENDPOINT` (see 2.3). |
| `Permission denied` running `venv/bin/python` | The virtualenv was copied from another machine. Delete it and recreate it (step 2.4). |
| `source .env` prints `$'\r': command not found` | The file has Windows (CRLF) line endings. The app reads it fine; to source it in a shell, convert it first: `sed -i 's/\r$//' backend/.env`. |
| Frontend shows network/CORS errors | API not running on `:8000`, or `sevya_api_base` in localStorage points somewhere else. |
| Admin pages say "access denied" right after promotion | Sign out and back in. The role is read from the JWT issued at login. |
| `429 Too Many Requests` on OTP | Rate limit: 5 sends / 10 verifies per number per 60 s. Wait, or restart the API (the limiter is in memory). |

---

## 7. Status & caveats

This is an **MVP**, not production-ready. Main gaps (details in [`ARCHITECTURE.md` §15](ARCHITECTURE.md#15-known-limitations--risks)):

- No SMS provider. OTP only works in `DEV_MODE`.
- Payments use a mock gateway. No real payment provider is integrated.
- Rate limiting and live-tracking WebSockets are in-memory, so run a **single** API process.
- No admin bootstrap; the first admin is promoted by hand in the DB.
