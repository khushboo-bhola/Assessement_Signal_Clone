# CLAUDE.md: Murmur (secure messaging platform) engineering rules

Source of truth for AI coding agents in this repository. Read before changing anything.
The owner must be able to explain every line in an interview. Prefer explicit, readable code over clever code.

## 1. Objective

A real-time, privacy-focused messenger: onboarding, contacts, conversation list, 1:1 and group chat,
receipts, typing, presence. "Murmur" is a placeholder name with its own visual identity.

**Stack:** Next.js (App Router), TypeScript strict, Tailwind CSS, Zod · FastAPI, Pydantic, SQLAlchemy, SQLite, Alembic · native WebSockets.

**Priority order**
1. Mocked auth and persistent session
2. Conversation list and contacts
3. 1:1 real-time messaging with statuses, receipts, typing
4. Groups with admin controls
5. Settings placeholders, toasts, modals, search, UI polish
6. README, seed data, deployment (deploy a skeleton early)
7. Bonus, only if time remains: dark mode, responsive, reply, reactions, attachments, disappearing messages, shortcuts

**Placeholders ("Coming Soon"):** calls, stories, linked devices, real end-to-end encryption.
Encryption is simulated. UI and README must say so and must never claim messages are actually encrypted.

## 2. Architecture

### Backend
```
Router / WS handler -> Pydantic schema -> Service -> Repository -> SQLite
                                             |
                                             -> EventPublisher (after commit)
```
- Routers and WS handlers: transport only. No queries, no business rules.
- Services: rules, authorization, transactions. Raise domain errors, never HTTPException.
- Repositories: all SQL. No business rules.
- Publish events only after a successful commit.
- Services depend on the `EventPublisher` and `Clock` interfaces, not on WebSocket objects or `datetime.now()`.
- Never run blocking database calls on the event loop. Use sync `def` routes, or `run_in_threadpool` from async WS code.

### Frontend
```
Zod input -> api-client -> Zod response / typed error
WebSocket -> realtime client -> Zod event -> store -> components
```
- Components never call `fetch` or open sockets.
- One socket per tab, owned by `lib/realtime/`.
- REST and socket data merge into one store, deduplicated by message id and `client_message_id`.

## 3. Structure
```
frontend/
  app/                 (auth)/, (chat)/c/[conversationId], settings/
  components/ui/       Button, Avatar, Modal, Toast, Input, Menu
  features/            auth/, contacts/, conversations/, messages/, groups/, settings/
  lib/                 api-client.ts, api-error.ts, realtime/
backend/
  app/
    main.py
    core/              config.py, errors.py, clock.py, security.py
    db/                session.py, base.py, seed.py
    models/ schemas/ repositories/ services/ routers/
    realtime/          connection_manager.py, publisher.py, events.py, handler.py
  alembic/  tests/
```
No empty folders or speculative abstractions.

## 4. Patterns (only where they solve a problem)

| Pattern | Where | Why |
|---|---|---|
| Repository | data access | isolates SQL, testable |
| Service layer | use cases | one place for rules |
| Dependency injection | FastAPI `Depends` | fakes in tests |
| Publish/subscribe (Observer) | `EventPublisher` | services unaware of sockets; Redis can replace memory |
| Command dispatch | client WS events | one handler per event type, no long if-chain |
| State machine | client message status | prevents impossible transitions |

No generic base repository, hand-written singletons, or factories without a second implementation.

## 5. API and realtime contracts
- REST under `/api`; explicit response models; never return ORM objects.
- Errors: `{"error": {"code": "NOT_A_MEMBER", "message": "..."}}`. Codes: `UNAUTHENTICATED` 401, `FORBIDDEN`/`NOT_A_MEMBER` 403, `NOT_FOUND` 404, `CONFLICT` 409, `VALIDATION_ERROR` 422, `RATE_LIMITED` 429.
- Every socket event is `{ "type": "...", "data": {...} }`, validated on both sides.
- Lists use cursor pagination with a maximum limit. No offset paging for messages.
- Messages are sent over REST (validated, idempotent). The socket delivers events and carries typing and delivery acks.

## 6. Domain rules
- Sender identity comes from the session, never from the request body.
- Every conversation read, write and event requires active membership.
- `seq` is assigned by the server, increasing per conversation. Order by `seq`, not client time.
- `(sender_id, client_message_id)` is unique. A retry returns the existing message.
- Status: `sending` (client only) → `sent` (stored) → `delivered` (all other members' clients acked) → `read` (all other members read). `failed` is client only, with retry.
- Delivered and read are per-member watermarks that only move forward.
- Unread = messages from others with `seq > last_read_seq`.
- A member sees only messages from their `joined_seq` onward. Removed members lose access and events immediately.
- Only admins add or remove members. A group always keeps at least one admin.
- One direct conversation per pair (`direct_key` unique).
- Typing events are never stored; they expire after 5 s.

## 7. Security
- Fixed OTP `123456`, documented as mock. Rate-limit attempts.
- Random session token in an httpOnly, Secure, SameSite=Lax cookie; store only its hash.
- WebSocket auth uses a single-use ticket valid for 30 s; check `Origin`.
- Render message text as text. No `dangerouslySetInnerHTML`.
- Never log message bodies, OTPs or tokens. Secrets in env; commit `.env.example` only.

## 8. UI rules
- Follow the tokens and specs produced from `UI_DESIGN_PROMPT.md`. No raw hex in components.
- Original name, logo, colors and component styling. Use only open-licensed fonts and icons; record licenses in README.
- Every screen handles loading, empty, error and offline states.
- Keyboard operable, visible focus, WCAG AA contrast, respects `prefers-reduced-motion`.

## 9. Code quality
- Small cohesive files, descriptive names, type hints, no `any`.
- No dead code, debug prints, or non-actionable TODOs.
- Python: ruff, mypy, pytest. TypeScript: ESLint, Prettier, `tsc --noEmit`, Vitest.

## 10. Testing (highest value first)
- Membership authorization, including removed members
- Idempotent send and `seq` ordering
- Receipt watermarks in direct and group chats; unread counts
- Admin rules
- WebSocket: two clients exchange a message; reconnect recovers missed messages
- Frontend: status reducer, deduplication, response validation

## 11. Git and agent workflow
- Never work directly on `main`. One `feature/`, `fix/`, `docs/`, `test/` or `chore/` branch at a time, from updated `main`. Conventional Commits.
- Inspect `git status` first; never discard user work. No force-push or destructive commands without permission. Do not push or merge unless authorized.
- State a short plan for multi-file changes; make the smallest complete change.
- After editing: run checks, then report files changed, checks actually run, and limitations. Never claim an unrun check passed.

## 12. Definition of done
- [ ] Schema, service, repository and router separated
- [ ] Authorization checked and tested
- [ ] Data persists across restart
- [ ] Works between two browser sessions in real time
- [ ] UI states handled
- [ ] Checks pass; README updated
