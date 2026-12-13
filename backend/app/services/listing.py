from sqlalchemy.orm import Session

from app.repositories.conversations import list_rows_for_user
from app.services.chat import message_dict, user_dict
from app.services.message_state import message_details


def list_for_user(db: Session, user_id: str) -> list[dict]:
    """Assemble the conversation-list response from repository data."""
    rows = list_rows_for_user(db, user_id)
    details = message_details(db, list(rows.latest_by_conversation.values()))
    result = []

    for chat in rows.conversations:
        members = rows.members_by_conversation[chat.id]
        other = next(
            (
                rows.users_by_id[member.user_id]
                for member in members
                if member.user_id != user_id
            ),
            None,
        )
        last = rows.latest_by_conversation.get(chat.id)
        last_payload = (
            message_dict(
                db,
                last,
                rows.receipts_by_message.get(last.id, []),
                rows.attachments_by_message.get(last.id, []),
                details[last.id],
            )
            if last
            else None
        )
        result.append(
            {
                "id": chat.id,
                "type": chat.type,
                "name": chat.name or (other.display_name if other else "Chat"),
                "avatar_color": chat.avatar_color
                or (other.avatar_color if other else "#2C6BED"),
                "updated_at": chat.updated_at,
                "members": [
                    {
                        **user_dict(rows.users_by_id[member.user_id]),
                        "role": member.role,
                    }
                    for member in members
                ],
                "last_message": last_payload,
                "unread_count": rows.unread_by_conversation.get(chat.id, 0),
                "disappearing_timer_seconds": chat.disappearing_timer_seconds,
            }
        )
    return result
