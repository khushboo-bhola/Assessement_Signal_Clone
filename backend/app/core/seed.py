from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Contact,
    Conversation,
    ConversationMember,
    Message,
    MessageReaction,
    MessageReceipt,
    User,
    now,
    uid,
)

PEOPLE = [
    ("Alice Chen", "+12025550101", "alice", "#5B6DDE"),
    ("Bob Rivera", "+12025550102", "bob", "#E78B5D"),
    ("Maya Patel", "+12025550103", "maya", "#9C6ADE"),
    ("David Kim", "+12025550104", "david", "#3AAE9D"),
    ("Elena Brooks", "+12025550105", "elena", "#D8739E"),
]


def seed(db: Session) -> None:
    phones = {person[1] for person in PEOPLE}
    existing = set(
        db.scalars(
            select(User.demo_phone_number).where(User.demo_phone_number.in_(phones))
        )
    )
    if existing == phones:
        return
    if existing or db.scalar(
        select(User.id).where(User.phone_number.in_(phones)).limit(1)
    ):
        raise RuntimeError(
            "Sample numbers are already in use; use a fresh demo database"
        )
    reserved = set(
        db.scalars(
            select(User.username).where(User.username.in_([p[2] for p in PEOPLE]))
        )
    )
    users = [
        User(
            display_name=name,
            demo_phone_number=phone,
            username=username
            if username not in reserved
            else "demo_" + username + "_" + uid()[:6],
            avatar_color=color,
            avatar_initials="".join(part[0] for part in name.split()),
        )
        for name, phone, username, color in PEOPLE
    ]
    db.add_all(users)
    db.flush()
    for owner in users:
        db.add_all(
            Contact(owner_id=owner.id, contact_user_id=other.id)
            for other in users
            if other.id != owner.id
        )
    specs = [
        ([0, 1], None),
        ([0, 2], None),
        ([0, 4], None),
        ([0, 1, 2, 3], "Engineering Team"),
    ]
    samples = [
        "Hey, how's your morning going?",
        "Good! Just wrapped up the design review.",
        "That sounds great. Any updates for the team?",
        "I'll share the notes in a bit.",
        "Perfect, thanks!",
        "Are we still on for the call later?",
        "Yes, 3 pm works for me.",
        "See you there!",
    ]
    for chat_index, (indices, title) in enumerate(specs):
        chat = Conversation(
            type="group" if title else "direct",
            name=title,
            direct_key=None
            if title
            else ":".join(sorted(users[i].id for i in indices)),
            created_by=users[0].id,
            avatar_color="#6472C2" if title else None,
        )
        db.add(chat)
        db.flush()
        db.add_all(
            ConversationMember(
                conversation_id=chat.id,
                user_id=users[i].id,
                role="admin" if i == 0 else "member",
            )
            for i in indices
        )
        previous = None
        for n in range(8 if title else 6):
            sender = users[indices[n % len(indices)]]
            msg = Message(
                conversation_id=chat.id,
                sender_id=sender.id,
                content=samples[(n + chat_index) % len(samples)],
                created_at=now() - timedelta(hours=(8 - n) * 3 + chat_index),
                reply_to_message_id=previous if chat_index == 0 and n == 3 else None,
                is_reply=chat_index == 0 and n == 3,
            )
            db.add(msg)
            db.flush()
            previous = msg.id
            if chat_index == 0 and n in (2, 3, 4):
                db.add(
                    MessageReaction(
                        message_id=msg.id,
                        user_id=users[indices[(n + 1) % 2]].id,
                        emoji=("👍", "❤️", "😂")[n - 2],
                    )
                )
            db.add_all(
                MessageReceipt(
                    message_id=msg.id,
                    user_id=users[i].id,
                    status="read" if n < 4 else "delivered" if n < 6 else "sent",
                )
                for i in indices
                if users[i].id != sender.id
            )
        chat.updated_at = msg.created_at
    db.commit()


def main():
    import argparse

    from app.core.config import settings
    from app.core.database import SessionLocal, engine, ensure_database_schema

    parser = argparse.ArgumentParser(
        description="Create sample accounts and content on a disposable database"
    )
    parser.parse_args()
    if settings.app_env != "development":
        parser.error("Local sample accounts require APP_ENV=development")
    ensure_database_schema(engine)
    with SessionLocal() as db:
        seed(db)


if __name__ == "__main__":
    main()
