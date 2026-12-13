from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Conversation,
    ConversationMember,
    Message,
    MessageAttachment,
    MessageReceipt,
    User,
    now,
)


def find_member(
    db: Session, conversation_id: str, user_id: str
) -> ConversationMember | None:
    return db.scalar(
        select(ConversationMember).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id,
        )
    )


def find_direct(db: Session, direct_key: str) -> Conversation | None:
    return db.scalar(select(Conversation).where(Conversation.direct_key == direct_key))


def create_direct(
    db: Session, direct_key: str, creator_id: str, peer_id: str
) -> Conversation:
    conversation = Conversation(
        type="direct", created_by=creator_id, direct_key=direct_key
    )
    db.add(conversation)
    db.flush()
    db.add_all(
        [
            ConversationMember(
                conversation_id=conversation.id, user_id=creator_id, role="admin"
            ),
            ConversationMember(conversation_id=conversation.id, user_id=peer_id),
        ]
    )
    db.flush()
    return conversation


@dataclass(slots=True)
class ConversationListRows:
    conversations: list[Conversation]
    members_by_conversation: dict[str, list[ConversationMember]]
    users_by_id: dict[str, User]
    latest_by_conversation: dict[str, Message]
    receipts_by_message: dict[str, list[str]]
    attachments_by_message: dict[str, list[MessageAttachment]]
    unread_by_conversation: dict[str, int]


def list_rows_for_user(db: Session, user_id: str) -> ConversationListRows:
    """Load conversation-list data in a bounded set of queries."""
    conversations = db.scalars(
        select(Conversation)
        .join(ConversationMember)
        .where(ConversationMember.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    if not conversations:
        return ConversationListRows([], {}, {}, {}, {}, {}, {})

    conversation_ids = [chat.id for chat in conversations]
    members = db.scalars(
        select(ConversationMember).where(
            ConversationMember.conversation_id.in_(conversation_ids)
        )
    ).all()
    users = {
        user.id: user
        for user in db.scalars(
            select(User).where(User.id.in_({member.user_id for member in members}))
        ).all()
    }

    visible_message = (Message.expires_at.is_(None)) | (Message.expires_at > now())
    latest_id = (
        select(Message.id)
        .where(
            Message.conversation_id == Conversation.id,
            visible_message,
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    latest_ids = [
        message_id
        for message_id in db.scalars(
            select(latest_id).where(Conversation.id.in_(conversation_ids))
        ).all()
        if message_id
    ]
    latest = (
        {
            message.conversation_id: message
            for message in db.scalars(
                select(Message).where(Message.id.in_(latest_ids))
            ).all()
        }
        if latest_ids
        else {}
    )

    latest_message_ids = [message.id for message in latest.values()]
    receipts_by_message: dict[str, list[str]] = {}
    attachments_by_message: dict[str, list[MessageAttachment]] = {}
    if latest_message_ids:
        for receipt in db.scalars(
            select(MessageReceipt).where(
                MessageReceipt.message_id.in_(latest_message_ids)
            )
        ).all():
            receipts_by_message.setdefault(receipt.message_id, []).append(
                receipt.status
            )
        for attachment in db.scalars(
            select(MessageAttachment).where(
                MessageAttachment.message_id.in_(latest_message_ids)
            )
        ).all():
            attachments_by_message.setdefault(attachment.message_id, []).append(
                attachment
            )

    unread_rows = db.execute(
        select(Message.conversation_id, func.count())
        .join(MessageReceipt, MessageReceipt.message_id == Message.id)
        .where(
            Message.conversation_id.in_(conversation_ids),
            MessageReceipt.user_id == user_id,
            MessageReceipt.status != "read",
            visible_message,
        )
        .group_by(Message.conversation_id)
    ).all()

    members_by_conversation = {chat.id: [] for chat in conversations}
    for member in members:
        members_by_conversation[member.conversation_id].append(member)

    return ConversationListRows(
        conversations=conversations,
        members_by_conversation=members_by_conversation,
        users_by_id=users,
        latest_by_conversation=latest,
        receipts_by_message=receipts_by_message,
        attachments_by_message=attachments_by_message,
        unread_by_conversation=dict(unread_rows),
    )
