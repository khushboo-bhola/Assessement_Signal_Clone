# Signal-style Messenger

A web messaging assignment inspired by Signal Desktop. It uses Next.js, React,
TypeScript, Tailwind CSS, and Zustand on the frontend, with FastAPI, SQLAlchemy,
Alembic, SQLite, and WebSockets on the backend. It is not affiliated with Signal.

## Assignment scope

- **Core:** demo phone onboarding, display name and initials avatar, persistent
  login/logout, contacts, recent and unread chat filters, search, direct and group
  conversations, group admin controls, presence, typing, timestamps, and receipts.
- **Bonuses:** image/document attachments, emoji reactions, quoted replies,
  disappearing messages, dark mode, responsive layout, and keyboard shortcuts.
- **Out of scope:** live calls, stories, device pairing, sticker packs,
  voice notes, and end-to-end encryption. Notification preferences are a
  Coming Soon placeholder. Do not use this demo for private or sensitive
  communications.
- **Assumptions:** phone verification is simulated and does not prove ownership
  of a number. Use fictitious numbers. An avatar is colored initials rather
  than an uploaded photo. A delivered receipt reflects a recipient connection,
  not proof that the recipient opened the message. Quoted replies are inline,
  not separate discussion threads.

## Run locally

Install **Python 3.12** (with SQLite 3.35+ support), **Node.js 24**, and npm.
No separate database, media service, or SMS provider is needed.

In the first terminal, from the repository root:

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Set these values in `.env`. Generate `SECRET_KEY` with
`python -c "import secrets; print(secrets.token_hex(32))"`.

```dotenv
APP_ENV=development
SECRET_KEY=<generated value>
DATABASE_URL=sqlite:///./signal.db
ALLOWED_ORIGINS=http://127.0.0.1:3000,http://localhost:3000
MEDIA_STORAGE=database
```

```sh
python -m app.core.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 147456 --reload
```

Seeding is optional, creates the schema if needed, and is intended for a local
demo database. It creates five profiles, direct and group conversations, and
sample messages. Sign in as **Alice (`+12025550101`)** or **Bob (`+12025550102`)**
with demo code **`123456`**. Use separate browser profiles to test live messages
between them. Create an account PIN when prompted. The shared OTP is not a
password; the private PIN protects returning accounts in the hosted demo.
Running the local seed again keeps existing sample data.

In the second terminal, from the repository root:

```sh
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The frontend environment
defaults to `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000`.
The API is ready when [its health endpoint](http://127.0.0.1:8000/health)
reports `status: ok`. Keep backend secrets out of frontend environment variables.

Run `curl -i http://127.0.0.1:8000/health` to check the HTTP status and response body.
If the API returns HTTP 503, check the `db`, `missing_tables`, and `storage` fields.

## Architecture

The browser uses HTTP for authentication, contacts, group management, chat
history, and attachment uploads. After signing in it requests a single-use
WebSocket ticket. FastAPI checks conversation membership for chat actions and
commits messages and receipts before broadcasting updates. Typing events and
live connections are transient. An expiration worker removes disappearing
messages after their deadline. SQLAlchemy manages reads and transactions;
Alembic manages schema changes. SQLite attachment bytes are stored separately
from message rows, so fetching chat history does not fetch the files.

### Database schema

| Tables | Relationship and purpose |
| --- | --- |
| `users`, `contacts` | A contact links an owner to another user; profiles keep identifiers, display name and avatar settings. |
| `conversations`, `conversation_members` | Users join conversations through membership rows with roles. A unique normalized pair identifies a direct chat. |
| `messages`, `message_reactions`, `message_receipts` | Each message belongs to a conversation and sender, and can reference another message for a quote. Reactions and delivery/read records reference a message and user. |
| `message_attachments`, `message_attachment_content` | Attachment metadata references a message. In SQLite mode, the file bytes are stored in an associated BLOB row. |
| `otp_challenges`, `refresh_sessions`, `websocket_tickets` | Expiring verification challenges, persistent sessions, and single-use socket tickets. Secret values are stored as hashes. |

**Upgrading an older checkout? Back up your database before starting.**
The forward migration removes call, story, and encryption-key tables, plus
legacy voice, call, and encrypted timeline entries. It preserves ordinary
messages, image/document attachments, and active session data. The retired
data cannot be restored by downgrading; restore the backup if needed.
Historical Alembic revisions are retained only as the upgrade path.

### API overview

| Endpoint | Purpose |
| --- | --- |
| `/api/auth/*` | Onboarding, verification, session refresh, profile, logout, and socket tickets |
| `/api/users/search`, `/api/contacts` | Look up and manage contacts |
| `/api/conversations/*` | Direct and group chats, membership, roles, timers, message history and uploads |
| `/api/attachments/{id}` | Authorized attachment downloads |
| `/ws` | Live message updates, typing, receipts, and presence |
| `/health`, `/ready` | Backend readiness |

Development exposes the full OpenAPI interface at
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## Deploy the assignment demo

Deploy the included `render.yaml` Blueprint with a **paid persistent disk**.
It uses one FastAPI instance and persists SQLite at `/var/data/signal.db`.
Render Free cannot keep a SQLite file across redeploys; use a host with an
equivalent persistent volume if you do not want to use the paid plan. Docker
Compose is another backend option and mounts a named volume for SQLite.
Switching an existing PostgreSQL deployment to this configuration does not
copy its data; keep a backup and migrate explicitly if you need that history.

1. Set a randomly generated backend `SECRET_KEY` and set `ALLOWED_ORIGINS`
   to the exact HTTPS URL of the deployed frontend.
2. Deploy `frontend/` on Vercel with Node.js 24. Set `NEXT_PUBLIC_API_URL`
   to the backend HTTPS origin.
3. Check `/health` publicly and test two fictitious accounts in separate
   browser profiles. This public demo uses fixed OTP for onboarding, not real
   phone verification. Do not use real phone numbers or sensitive content.
4. Submit the public GitHub source URL and the verified live frontend URL.

## Checks

Backend (`backend/`, virtual environment activated):

```sh
python -m ruff check app tests migrations
python -m pytest -q
```

Frontend (`frontend/`):

```sh
npm run lint
npm run typecheck
npx playwright install chromium
npm test
```
