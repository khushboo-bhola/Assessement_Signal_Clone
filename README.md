# Signal Clone

A desktop-style messaging app built with Next.js, React, TypeScript, FastAPI, SQLAlchemy, and SQLite. It supports direct and group conversations, encrypted browser messaging, attachments, stories, and WebRTC calls.

> This is an independent project and is not affiliated with Signal. The encryption and key-management code has not received an independent cryptographic audit; do not use it for sensitive communications.

## Features

- Phone or email verification, password sign-in, optional account PIN, rotating refresh tokens, and device-session management.
- Direct and group chats with typing indicators, presence, delivery/read receipts, reactions, quoted replies, and disappearing messages.
- Browser-side message encryption for new messages, key bundles, and safety-number verification. Older messages retain their original storage format.
- Image, document, and voice-note attachments. Cloudinary stores production media; the backend authorizes downloads.
- Access-controlled stories, contacts, group administration, and search.
- Direct and group voice/video calls using WebRTC and WebSockets. Group calls use a mesh and support up to six participants.
- Responsive interface, keyboard shortcuts, and live updates over WebSockets.

## Stack

| Area | Technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Zustand |
| Backend | FastAPI, SQLAlchemy, Alembic, Python 3.12 |
| Local database | SQLite |
| Production database | PostgreSQL recommended for Render Free |
| Media | Cloudinary |
| Realtime and calls | WebSockets and WebRTC |

## Requirements

- Python 3.12
- Node.js 24 and npm
- SQLite 3.35 or newer for local development

## Run locally

Open two terminals from the repository root.

### 1. Configure the backend

Create the virtual environment and install the development dependencies.

**Windows PowerShell**

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

**macOS/Linux**

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Edit `backend/.env` for local demo mode:

```dotenv
APP_ENV=development
SECRET_KEY=<random value from the command below>
DATABASE_URL=sqlite:///./signal.db
MEDIA_STORAGE=database
OTP_PROVIDER=demo
```

Generate a secret key with `python -c "import secrets; print(secrets.token_hex(32))"`. In demo mode, the verification code is `123456`. `MEDIA_STORAGE=database` avoids requiring Cloudinary for local testing. To test real media uploads or email delivery, configure Cloudinary and an email provider instead.

Start the API from `backend/`:

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 147456 --reload
```

The local SQLite database defaults to `backend/signal.db`. Relative SQLite paths resolve from the backend directory, independent of the shell's current directory. Startup applies the schema as needed and preserves existing database files.

### 2. Configure and start the frontend

In the second terminal:

```sh
cd frontend
npm ci
```

Copy `frontend/.env.example` to `frontend/.env.local`, then set:

```dotenv
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
NEXT_PUBLIC_DEMO_OTP=1
```

Start Next.js:

```sh
npm run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). In demo mode, create a profile with a phone number and enter `123456` as the verification code.

## Environment variables

### Backend

| Variable | Purpose |
| --- | --- |
| `APP_ENV` | Use `development` locally and `production` when deployed. |
| `SECRET_KEY` | Random secret used to sign access tokens. Keep it in the backend host's secret store. |
| `DATABASE_URL` | SQLAlchemy database URL. Local example: `sqlite:///./signal.db`. |
| `MIGRATION_DATABASE_URL` | Optional separate URL for migrations. If omitted, Alembic uses `DATABASE_URL`. For SQLite, point both to the same file. |
| `ALLOWED_ORIGINS` | Comma-separated frontend origins. Production requires exact HTTPS origins. |
| `MEDIA_STORAGE` | Use `database` for local demo mode or `cloudinary` for production media. |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Required when `MEDIA_STORAGE=cloudinary`. |
| `OTP_PROVIDER` | `demo`, `resend`, or `smtp`. Use `demo` only for local testing. |
| `RESEND_API_KEY`, `EMAIL_FROM` | Required for Resend email verification. The sender must be verified with Resend. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` | Alternative SMTP email settings. Some hosts block SMTP ports. |
| `UPLOAD_DIR` | Temporary upload staging directory. Production Cloudinary uploads need a writable directory. |
| `TURN_URLS`, `TURN_USERNAME`, `TURN_CREDENTIAL` | Optional TURN relay settings for calls. STUN-only works without them. |
| `TRUST_PROXY_HEADERS`, `TRUSTED_PROXY_CIDRS` | Keep proxy header trust disabled unless the trusted proxy chain is configured. |

### Frontend

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | Public API origin. The frontend derives its secure WebSocket URL from this value. |
| `NEXT_PUBLIC_DEMO_OTP` | Set to `1` only when the backend uses demo OTP. Use `0` for real email verification. |
| `NEXT_PUBLIC_MAX_FILE_SIZE_MB` | Optional frontend upload limit; keep it aligned with backend `MAX_FILE_SIZE_MB`. |

Do not put backend secrets in frontend variables. `NEXT_PUBLIC_*` values are embedded in the browser bundle.

## Database and Render storage

The Render Free service has an ephemeral filesystem and cannot attach a persistent disk. SQLite files on it can disappear during a restart, redeploy, or spin-down. The repository's [Render Blueprint](render.yaml) uses PostgreSQL for durable production data. Keep that database configuration for a Free deployment.

### SQLite on Render

Use SQLite on Render only when the service plan supports persistent disks. The current Docker image runs as UID `10001` and prepares `/app/data` for the database.

1. In the Render Dashboard, open the backend service and choose **Disks → Add Disk**.
2. Set the mount path to `/app/data`, choose a disk size, and save. A persistent disk requires a paid Render service plan and may incur charges; do not add one if you need to stay on Render Free.
3. Set `DATABASE_URL` to `sqlite:////app/data/signal.db`. This is an absolute path inside the container.
4. Leave `MIGRATION_DATABASE_URL` unset or set it to the same SQLite URL. The application and Alembic must use the same file.
5. Before deploying, confirm the mounted path is writable by the service's non-root runtime user.

The app resolves relative SQLite URLs against `backend/` for local development, rejects relative SQLite file paths in production, creates missing parent directories before opening the engine, and checks access to the directory and any existing database file. It does not delete or recreate a database. A persistent disk is local to one Render instance; use one instance and one worker with SQLite. SQLite is not suitable for horizontal scaling or high write concurrency.

Render Free cannot persist SQLite. If staying on Free, use the PostgreSQL setup already defined in `render.yaml`; changing `DATABASE_URL` to PostgreSQL is a deliberate deployment choice and does not migrate existing SQLite data automatically. Back up and migrate any existing data before changing database providers. [Render Free service limits](https://render.com/docs/free) · [Render persistent disks](https://render.com/docs/disks)

## Deploy with the included configuration

The repository includes a Render Blueprint for the FastAPI API and a Vercel configuration for the Next.js frontend.

1. Provision a PostgreSQL database and store its application and migration URLs as backend secrets. The runtime and migration URLs must point to the same database.
2. Create the backend service from `render.yaml`. Set the required `SECRET_KEY`, `ALLOWED_ORIGINS`, database URLs, Cloudinary credentials, and email provider values in Render's secret environment settings. Keep one service instance and one Uvicorn worker because presence and call coordination are process-local.
3. Import the repository into Vercel with **Root Directory** set to `frontend`, framework **Next.js**, and Node.js 24. Set `NEXT_PUBLIC_API_URL` to the Render API's HTTPS origin and disable demo OTP for real email verification.
4. Add the exact Vercel production origin to Render's `ALLOWED_ORIGINS`. Include `https://` and omit any path or trailing slash.
5. Deploy both services. Check `https://<your-api-host>/health`; the response should report `status`, `db`, and `storage` as `ok`.

Render Free services sleep after 15 minutes without inbound traffic and may take about a minute to wake. Their filesystem is ephemeral. Keep persistent data in PostgreSQL and Cloudinary; clients should reconnect and reload state after a WebSocket disconnect. The Render Blueprint's current free configuration uses PostgreSQL rather than SQLite.

## Tests and checks

Backend, from `backend/` with the virtual environment activated:

```sh
python -m ruff check app tests migrations
python -m pytest -q
```

Frontend, from `frontend/`:

```sh
npm ci
npm run lint
npm run typecheck
npm run build
```

Browser tests use Playwright. Install the required browser once with `npx playwright install chromium`, then run `npm test` from `frontend/`.

## Project layout

```text
backend/
  app/core/       Settings, database engine, security, and startup
  app/models/     SQLAlchemy models
  app/routers/    REST and WebSocket endpoints
  app/services/   Authentication, media, calls, and messaging workflows
  migrations/     Alembic revisions
  tests/          Backend tests
frontend/
  src/app/        Next.js routes and root layout
  src/features/   Messenger, auth, chat, contacts, calls, stories, and settings UI
  src/lib/        API, encryption, media, and WebSocket clients
  e2e/            Playwright browser tests
render.yaml       Free Render backend Blueprint
```

## Useful endpoints

- `GET /health` — liveness and dependency status.
- `GET /ready` — readiness and missing-table status.
- `/api/*` — authenticated REST API.
- `/ws` — authenticated WebSocket connection, issued through a short-lived ticket.

FastAPI docs are available in development. The production app disables `/docs`, `/redoc`, and `/openapi.json`.
