import logging
from email.utils import format_datetime
from urllib.parse import quote

from anyio import CancelScope
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import SlidingWindow, get_limiter
from app.core.security import get_current_user
from app.models import (
    Conversation,
    Message,
    MessageAttachment,
    MessageAttachmentContent,
    MessageReceipt,
    User,
    now,
)
from app.schemas import ReactionUpdate
from app.schemas.encryption import EncryptionEnvelope, validate_ciphertext
from app.services.chat import member_or_403, message_dict
from app.services.media_service import (
    DatabaseAttachmentResponse,
    cloudinary_public_id,
    download_mime,
    save,
)
from app.services.media_service import target as media_target
from app.services.media_service import waveform as media_waveform
from app.services.message_encryption import validated_envelope
from app.services.message_state import (
    conversation_users,
    expired,
    stamp_message,
    toggle_message_reaction,
    validate_reply,
)
from app.services.messages import get_history
from app.services.receipts import advance, notify
from app.services.storage_service import (
    CloudinaryStorageError,
    get_cloudinary_storage,
)
from app.services.ws_manager import manager

router = APIRouter(prefix="/api/conversations", tags=["messages"])
attachments_router = APIRouter(prefix="/api/attachments", tags=["attachments"])
logger = logging.getLogger(__name__)


@router.get("/{chat_id}/messages")
def messages(
    chat_id: str,
    before: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_history(db, chat_id, user.id, before)


@router.post("/{chat_id}/messages/{message_id}/reactions")
async def react(
    chat_id: str,
    message_id: str,
    body: ReactionUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = toggle_message_reaction(db, user, chat_id, message_id, body.emoji)
    await manager.broadcast(conversation_users(db, chat_id), event)
    return event


@router.post("/{chat_id}/read")
async def read(
    chat_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    member_or_403(db, chat_id, user.id)
    updates = advance(db, user.id, chat_id)
    await notify(updates)
    return {"updated": len(updates)}


@router.post("/{chat_id}/messages/media", status_code=201)
async def upload_media(
    chat_id: str,
    request: Request,
    file: UploadFile = File(...),
    attachment_type: str = Form(...),
    content: str = Form(""),
    encryption_metadata: str | None = Form(None),
    duration_ms: int | None = Form(None),
    waveform: str | None = Form(None),
    client_temp_id: str | None = Form(None),
    reply_to_message_id: str | None = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    member_or_403(db, chat_id, user.id)
    limits.check(request, "media", 20, user.id)
    client_temp_id = (client_temp_id or "").strip() or None
    envelope = None
    if encryption_metadata is not None:
        try:
            envelope = EncryptionEnvelope.model_validate_json(encryption_metadata)
            validate_ciphertext(content)
        except ValueError:
            raise HTTPException(400, "Invalid encrypted attachment envelope") from None
        if waveform:
            raise HTTPException(400, "Encrypted waveform must be in the envelope")
    if (
        (envelope is None and len(content) > 2000)
        or "\x00" in content
        or (client_temp_id and (len(client_temp_id) > 100 or "\x00" in client_temp_id))
    ):
        raise HTTPException(400, "Invalid caption or message ID")
    if attachment_type == "voice":
        if duration_ms is None or not 0 < duration_ms <= 300000:
            raise HTTPException(400, "Invalid voice duration")
    elif duration_ms is not None:
        raise HTTPException(400, "Duration only applies to voice notes")
    normalized_waveform = media_waveform(waveform, attachment_type)
    validate_reply(db, chat_id, reply_to_message_id)
    if client_temp_id:
        existing = db.scalar(
            select(Message).where(
                Message.conversation_id == chat_id,
                Message.sender_id == user.id,
                Message.client_temp_id == client_temp_id,
            )
        )
        if existing:
            if expired(existing):
                raise HTTPException(404, "Message unavailable")
            return message_dict(db, existing)
    db.rollback()
    staged_key, name, mime, size, attachment_type = await save(
        file, attachment_type, encrypted=envelope is not None
    )
    path = media_target(staged_key)
    storage = (
        get_cloudinary_storage() if settings.media_storage == "cloudinary" else None
    )
    database_fallback = settings.media_storage == "database"
    key = staged_key
    uploaded = False
    try:
        member_or_403(db, chat_id, user.id)
        validate_reply(db, chat_id, reply_to_message_id)
        chat = db.get(Conversation, chat_id)
        if storage is not None:
            public_id = cloudinary_public_id("attachments", chat.id)
            db.rollback()
            with CancelScope(shield=True):
                try:
                    key = await storage.upload_file(public_id, path, mime)
                    uploaded = True
                except CloudinaryStorageError:
                    # Keep message delivery available during Cloudinary outages.
                    # The SQLite database is already the durable source for chat data.
                    logger.warning(
                        "Cloudinary attachment upload failed; using SQLite fallback",
                        exc_info=True,
                    )
                    database_fallback = True
                    key = staged_key
            member_or_403(db, chat_id, user.id)
            validate_reply(db, chat_id, reply_to_message_id)
            chat = db.get(Conversation, chat_id)
        peers = conversation_users(db, chat_id)
        metadata = validated_envelope(db, user.id, peers, envelope)
        message = Message(
            is_encrypted=metadata is not None,
            encryption_metadata=metadata,
            conversation_id=chat_id,
            sender_id=user.id,
            content=content.strip(),
            message_type=attachment_type,
            client_temp_id=client_temp_id,
            reply_to_message_id=reply_to_message_id,
            is_reply=reply_to_message_id is not None,
        )
        stamp_message(message, chat.disappearing_timer_seconds)
        db.add(message)
        db.flush()
        attachment = MessageAttachment(
            message_id=message.id,
            storage_key=key,
            original_filename=name,
            mime_type=mime,
            attachment_type=attachment_type,
            size_bytes=size,
            duration_ms=duration_ms,
            waveform_json=normalized_waveform,
        )
        db.add(attachment)
        if database_fallback:
            data = path.read_bytes()
            db.flush()
            db.add(MessageAttachmentContent(attachment_id=attachment.id, data=data))
        for peer in peers:
            if peer != user.id:
                db.add(
                    MessageReceipt(
                        message_id=message.id,
                        user_id=peer,
                        status="delivered" if peer in manager.connections else "sent",
                    )
                )
        chat.updated_at = now()
        db.commit()
    except BaseException as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        if uploaded and storage is not None:
            try:
                with CancelScope(shield=True):
                    await storage.delete_file(key)
            except CloudinaryStorageError:
                logger.warning("Could not clean up failed attachment upload")
        if isinstance(exc, CloudinaryStorageError):
            raise HTTPException(503, "Attachment storage unavailable") from None
        raise
    finally:
        if storage is not None or settings.media_storage == "database":
            path.unlink(missing_ok=True)
    result = message_dict(db, message)
    await manager.broadcast(peers, {"type": "message:new", "message": result})
    return result


@attachments_router.get("/{attachment_id}")
async def get_attachment(
    attachment_id: str,
    request: Request,
    download: int = 0,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    attachment = db.get(MessageAttachment, attachment_id)
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    message = db.get(Message, attachment.message_id)
    if not message or expired(message):
        raise HTTPException(404, "Attachment not found")
    member_or_403(db, message.conversation_id, user.id)
    filename = attachment.original_filename.replace('"', "").replace("\\", "")
    disposition = (
        "attachment" if download or attachment.attachment_type == "file" else "inline"
    )
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'",
        "Cache-Control": "private, no-store"
        if message.expires_at
        else "private, max-age=3600",
    }
    response_options = {
        "media_type": download_mime(filename, attachment.mime_type)
        if disposition == "attachment"
        else attachment.mime_type,
        "filename": filename,
        "content_disposition_type": disposition,
        "headers": headers,
    }
    if attachment.storage_key.startswith("cloudinary:"):
        try:
            item = await get_cloudinary_storage().download_file(
                attachment.storage_key, request.headers.get("range")
            )
        except CloudinaryStorageError:
            raise HTTPException(503, "Attachment storage unavailable") from None
        if item.status_code == 404:
            raise HTTPException(404, "Attachment unavailable")
        if item.status_code == 416:
            raise HTTPException(416, "Range not satisfiable")
        headers.update(item.headers)
        headers["Content-Disposition"] = (
            f"{disposition}; filename*=UTF-8''{quote(filename, safe='')}"
        )
        return Response(
            item.content,
            status_code=item.status_code,
            media_type=response_options["media_type"],
            headers=headers,
        )
    stored = db.get(MessageAttachmentContent, attachment.id)
    if stored is not None:
        headers["ETag"] = f'"{attachment.id}"'
        headers["Last-Modified"] = format_datetime(attachment.created_at, usegmt=True)
        return DatabaseAttachmentResponse(stored.data, **response_options)
    path = media_target(attachment.storage_key)
    if not path.is_file():
        raise HTTPException(404, "Attachment unavailable")
    return FileResponse(path, **response_options)
