# Murmur: implementation plan

Target effort: about 24 hours. Engineering rules are in `CLAUDE.md`; UI work follows `UI_DESIGN_PROMPT.md`.
Status: not started. Record only verified results here.

## 1. Requirement coverage

| Requirement | Phase |
|---|---|
| Register with phone or username, fixed OTP, name, avatar, login/logout, persistence | 1 |
| Conversation list by activity, search, add contact, unread, preview, presence | 2 |
| Direct messages, timestamps, receipts, typing, statuses, persistence | 3 |
| Groups: create, chat, view members, admin add/remove | 4 |
| Layout, bubbles, modals, filters, toasts, settings placeholders | 5 |
| README, schema, API overview, seed data, hosted demo | 0, 6 |

## 2. High-level design

```mermaid
flowchart LR
  B[Browser: Next.js app]
  P[Next.js host: pages and /api rewrite]
  A[FastAPI: REST]
  W[FastAPI: WebSocket]
  S[Services]
  R[Repositories]
  D[(SQLite, WAL)]
  E[EventPublisher]
  C[ConnectionManager]
  B -->|HTTPS| P --> A --> S --> R --> D
  S -->|after commit| E --> C --> W -->|events| B
  B <-->|WSS with ticket| W
```

**Send flow:** client shows the bubble as `sending` → `POST` with `client_message_id` → service checks membership → one transaction increments `last_seq` and inserts → commit → response marks it `sent` → `message.new` published → recipient acks → watermark updated → sender receives `receipt.updated`.

**Reconnect:** exponential backoff with jitter → new ticket → connect → refetch conversation list → fetch `?after_seq=` for loaded chats → retry unsent messages with the same `client_message_id`. The database is the truth; the socket is only a notification channel.

**Presence:** online while a user has at least one open connection; `last_seen_at` is saved on the last disconnect. Heartbeat every 25 s.

**Cross-origin auth:** REST goes through the Next.js rewrite so the cookie is first-party. The socket connects straight to the backend using a short-lived ticket.

## 3. Scalability and performance

Built now:
- Keyset pagination on `(conversation_id, seq)`; no offset scans.
- Conversation list in a fixed number of queries (no N+1); `last_message_at` kept on the conversation.
- Receipts as two integers per member instead of a row per message per member.
- WAL mode, `busy_timeout`, short transactions.
- Virtualized or windowed message list, memoized rows, lazy-loaded modals, debounced search.
- Throttled typing events (at most one every 3 s).

Documented, not built:
- Single worker only, because connections live in memory. To scale out: PostgreSQL, a Redis publisher implementing the same `EventPublisher`, several API instances, object storage for attachments, a job queue for expiry and notifications.

## 4. Database design

All ids are integers; times are UTC.

| Table | Columns | Constraints and indexes |
|---|---|---|
| users | id, username, phone, display_name, avatar_path, avatar_color, last_seen_at, created_at | unique username, unique phone, at least one present |
| otp_challenges | id, identifier, expires_at, attempts, consumed_at | index identifier |
| sessions | id, user_id, token_hash, expires_at, revoked_at | unique token_hash |
| contacts | owner_id, contact_id, nickname, created_at | PK(owner_id, contact_id), no self |
| conversations | id, type, title, direct_key, created_by, last_seq, last_message_at | unique direct_key, index last_message_at |
| conversation_members | conversation_id, user_id, role, joined_seq, last_delivered_seq, last_read_seq, left_at | PK(conversation_id, user_id), index user_id |
| messages | id, conversation_id, sender_id, seq, kind, body, client_message_id, reply_to_id, created_at, expires_at | unique(conversation_id, seq), unique(sender_id, client_message_id) |
| reactions (bonus) | message_id, user_id, emoji | PK(message_id, user_id) |
| attachments (bonus) | id, message_id, path, mime, size | index message_id |

`kind` is `text` or `system` (for example "Asha added Ravi"). Foreign keys are enforced on every connection.

## 5. Low-level design

```
AuthService          request_otp, verify_otp, logout, current_user
ContactService       add, list, search
ConversationService  open_direct, create_group, list_for_user
GroupService         add_member, remove_member, leave
MessageService       send, history
ReceiptService       mark_delivered, mark_read
PresenceService      connect, disconnect, typing

EventPublisher (Protocol)   publish(user_ids, event)
  InMemoryPublisher -> ConnectionManager: dict[user_id, set[WebSocket]]
Clock (Protocol)            now()
```

```python
def send(self, sender_id: int, conversation_id: int, data: MessageIn) -> Message:
    self.members.require_active(conversation_id, sender_id)
    existing = self.messages.find_by_client_id(sender_id, data.client_message_id)
    if existing:
        return existing
    with self.uow:
        seq = self.conversations.next_seq(conversation_id, self.clock.now())  # atomic UPDATE ... RETURNING
        message = self.messages.add(conversation_id, sender_id, seq, data)
        self.members.advance_read(conversation_id, sender_id, seq)
    self.publisher.publish(self.members.active_ids(conversation_id), message_new(message))
    return message
```

Also handle the unique-constraint error from two concurrent retries by rolling back and returning the stored row. A retry that reuses an id for a different conversation returns 409.

Client status machine: `sending → sent → delivered → read`, `sending → failed → sending`. Status never moves backward.

## 6. API overview

| Method | Path | Purpose |
|---|---|---|
| POST | /api/auth/request-otp, /api/auth/verify-otp, /api/auth/logout | auth |
| GET, PATCH | /api/me | profile |
| PUT | /api/me/avatar | avatar upload (type and size checked) |
| GET | /api/users/search?q= | find people |
| GET, POST | /api/contacts | list, add |
| GET | /api/conversations | list with preview and unread |
| POST | /api/conversations/direct, /api/conversations/group | create |
| GET | /api/conversations/{id} | details and members |
| GET, POST | /api/conversations/{id}/messages | history (`before_seq`, `after_seq`), send |
| POST | /api/conversations/{id}/read | `{up_to_seq}` |
| POST, DELETE | /api/conversations/{id}/members, .../members/{userId} | admin controls; self-delete means leave |
| POST | /api/realtime/ticket | socket ticket |

Socket, server to client: `message.new`, `receipt.updated`, `typing`, `presence`, `conversation.updated`, `conversation.removed`.
Client to server: `typing.start`, `typing.stop`, `message.delivered`, `ping`.

## 7. Phases

| # | Branch | Hours | Work | Done when |
|---|---|---|---|---|
| 0 | chore/setup | 2 | Projects, lint, config, deploy a health check | Hosted frontend reaches hosted backend |
| 1 | feature/auth | 3 | Schema, migrations, OTP, session, profile | Refresh keeps login; logout revokes it |
| 2 | feature/conversations | 4 | UI tokens and shell, contacts, list, search, seed | Seeded account shows sorted list and unread |
| 3 | feature/realtime-messaging | 6 | Messages, socket, receipts, typing, presence, reconnect | Two browsers show all statuses; restart loses nothing |
| 4 | feature/groups | 3 | Create, members, admin rules, system messages | Removed member gets nothing further |
| 5 | feature/ui-polish | 3 | States, toasts, settings placeholders, UI audit | Audit checklist passes |
| 6 | docs/release | 3 | Tests sweep, README, final deploy | Demo verified in a private window |

Bonus, in order of value: dark mode, responsive layout, reply, reactions, shortcuts, attachments, disappearing messages.

## 8. Seed data

Six users with documented login details, direct chats and two groups, varied timestamps, some unread, mixed receipt states. Seeding is deterministic and runs only on an empty database.

## 9. Deployment

Frontend on Vercel; backend on a host that supports WebSockets (Render, Railway). Many free tiers have temporary disks, so SQLite data can vanish on restart: attach a persistent volume, or seed on startup and state this in the README. Set CORS and allowed origins explicitly.

## 10. Assumptions

Mocked OTP and encryption; one backend instance; text-only core; group receipts count only members who could see the message; visual design is original, following common messenger layout conventions.
