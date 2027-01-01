import asyncio
import json
import logging

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import ALLOWED_ORIGINS, PRODUCTION
from app.core.database import SessionLocal
from app.core.rate_limit import allowed, client_ip
from app.core.security import active_session, needs_pin
from app.models import (
    Conversation,
    ConversationMember,
    Message,
    MessageReceipt,
    User,
    now,
)
from app.schemas import MessageSend
from app.services.chat import member_or_403, message_dict
from app.services.message_state import (
    expired,
    stamp_message,
    toggle_message_reaction,
    validate_reply,
)
from app.services.presence import presence
from app.services.receipts import advance, notify
from app.services.sessions import consume_ticket
from app.services.ws_manager import manager

router = APIRouter()


def members(db, chat_id: str) -> list[str]:
    return list(
        db.scalars(
            select(ConversationMember.user_id).where(
                ConversationMember.conversation_id == chat_id
            )
        )
    )


@router.websocket("/ws")
async def websocket_endpoint(socket: WebSocket):
    protocols = socket.scope.get("subprotocols", [])
    subprotocol = None
    ticket = None
    if not socket.query_params and len(protocols) == 2 and protocols[0] == "signal":
        if protocols[1].startswith("ticket."):
            ticket = protocols[1].removeprefix("ticket.")
            subprotocol = "signal"
    elif not PRODUCTION and list(socket.query_params.keys()) == ["ticket"]:
        values = socket.query_params.getlist("ticket")
        if len(values) == 1:
            ticket = values[0]
    if (
        socket.headers.get("origin") not in ALLOWED_ORIGINS
        or not ticket
        or not allowed("connect", client_ip(socket), 60)
    ):
        await socket.close(code=1008)
        return
    with SessionLocal() as db:
        session = consume_ticket(db, ticket)
    if not session or len(manager.connections.get(session.user_id, ())) >= 8:
        await socket.close(code=1008)
        return
    user_id = session.user_id
    key = session.token_family_id
    await manager.connect(
        user_id, socket, key, session.expires_at.timestamp(), subprotocol
    )
    try:
        # A revocation could have committed during the awaited handshake.
        with SessionLocal() as db:
            account = db.get(User, user_id)
            valid = (
                active_session(db, key, user_id)
                if account and not needs_pin(account)
                else None
            )
        if not valid:
            await socket.close(code=4401)
            return
        if len(manager.connections[user_id]) == 1:
            await presence(user_id, True)
        while True:
            try:
                frame = await asyncio.wait_for(socket.receive(), timeout=30)
            except TimeoutError:
                frame = None
            if frame and frame["type"] == "websocket.disconnect":
                break
            with SessionLocal() as db:
                account = db.get(User, user_id)
                valid = (
                    active_session(db, key, user_id)
                    if account and not needs_pin(account)
                    else None
                )
            if not valid:
                await socket.close(code=4401)
                break
            manager.expiry[socket] = valid.expires_at.timestamp()
            if not frame:
                continue
            raw = frame.get("text")
            size = len(raw.encode()) if raw else 0
            if not size or size > 65536 or not allowed("events", user_id, 240):
                await socket.close(code=1008)
                break
            send_error_context = {}
            try:
                event = json.loads(raw)
                if not isinstance(event, dict):
                    raise TypeError("Object expected")
                kind = event.get("type")
                chat_id = event.get("conversation_id", "")
                if not isinstance(chat_id, str) or len(chat_id) != 36:
                    raise ValueError
                temp_id = event.get("client_temp_id")
                if (
                    kind == "message:send"
                    and isinstance(temp_id, str)
                    and len(temp_id) <= 100
                ):
                    send_error_context = {
                        "conversation_id": chat_id,
                        "client_temp_id": temp_id,
                    }
                if size > 32768:
                    raise ValueError("Invalid event")
                if kind not in {
                    "message:send",
                    "message:react",
                    "message:read",
                    "typing:start",
                    "typing:stop",
                }:
                    raise ValueError("Unknown event")
                with SessionLocal() as db:
                    member_or_403(db, chat_id, user_id)
                    peer_ids = members(db, chat_id)
                    if kind == "message:send":
                        body = MessageSend.model_validate(event)
                        validate_reply(db, chat_id, body.reply_to_message_id)
                        if "\x00" in body.content or "\x00" in (
                            body.client_temp_id or ""
                        ):
                            raise ValueError
                        if body.client_temp_id:
                            previous = db.scalar(
                                select(Message).where(
                                    Message.sender_id == user_id,
                                    Message.conversation_id == chat_id,
                                    Message.client_temp_id == body.client_temp_id,
                                )
                            )
                            if previous:
                                if expired(previous):
                                    raise HTTPException(404, "Message unavailable")
                                await socket.send_json(
                                    jsonable_encoder(
                                        {
                                            "type": "message:new",
                                            "message": message_dict(db, previous),
                                        }
                                    )
                                )
                                continue
                        chat = db.get(Conversation, chat_id)
                        msg = Message(
                            conversation_id=chat_id,
                            sender_id=user_id,
                            content=body.content,
                            client_temp_id=body.client_temp_id,
                            reply_to_message_id=body.reply_to_message_id,
                            is_reply=body.reply_to_message_id is not None,
                        )
                        stamp_message(msg, chat.disappearing_timer_seconds)
                        db.add(msg)
                        db.flush()
                        for peer_id in peer_ids:
                            if peer_id != user_id:
                                db.add(
                                    MessageReceipt(
                                        message_id=msg.id,
                                        user_id=peer_id,
                                        status="delivered"
                                        if peer_id in manager.connections
                                        else "sent",
                                    )
                                )
                        chat.updated_at = now()
                        db.commit()
                        payload = {
                            "type": "message:new",
                            "message": message_dict(db, msg),
                        }
                    elif kind == "message:react":
                        message_id = event.get("message_id")
                        if not isinstance(message_id, str) or len(message_id) != 36:
                            raise ValueError("Invalid message identifier")
                        payload = toggle_message_reaction(
                            db, user_id, chat_id, message_id, event.get("emoji")
                        )
                    elif kind == "message:read":
                        updates = advance(db, user_id, chat_id)
                    else:
                        payload = {
                            "type": kind,
                            "conversation_id": chat_id,
                            "user_id": user_id,
                        }
                if kind in {"message:send", "message:react"}:
                    await manager.broadcast(peer_ids, payload)
                elif kind == "message:read":
                    await notify(updates)
                else:
                    await manager.broadcast(peer_ids, payload, exclude=user_id)
            except (
                ValueError,
                TypeError,
                ValidationError,
                json.JSONDecodeError,
            ):
                await socket.send_json(
                    {"type": "error", "message": "Invalid event", **send_error_context}
                )
            except HTTPException as exc:
                await socket.send_json(
                    {"type": "error", "message": exc.detail, **send_error_context}
                )
            except WebSocketDisconnect:
                break
            except (SQLAlchemyError, RecursionError) as exc:
                logging.getLogger(__name__).error(
                    "Event handling failed (%s)", type(exc).__name__
                )
                await socket.send_json(
                    {
                        "type": "error",
                        "message": "Unable to process event",
                        **send_error_context,
                    }
                )
    except WebSocketDisconnect:
        pass
    finally:
        offline = manager.disconnect(user_id, socket)
        # ASGI can cancel a socket handler while its disconnect is being processed.
        with CancelScope(shield=True):
            if offline and not manager.sockets(user_id):
                await presence(user_id, False)
