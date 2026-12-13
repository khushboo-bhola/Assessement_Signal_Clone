from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Contact, User


def contact_ids_for_users(db: Session, owner_id: str, user_ids: list[str]) -> set[str]:
    if not user_ids:
        return set()
    return set(
        db.scalars(
            select(Contact.contact_user_id).where(
                Contact.owner_id == owner_id,
                Contact.contact_user_id.in_(user_ids),
            )
        )
    )


def list_contacts_for_owner(db: Session, owner_id: str) -> list[tuple[Contact, User]]:
    return list(
        db.execute(
            select(Contact, User)
            .join(User, Contact.contact_user_id == User.id)
            .where(Contact.owner_id == owner_id)
            .order_by(User.display_name, User.id)
        ).all()
    )


def get_user(db: Session, user_id: str) -> User | None:
    return db.get(User, user_id)


def contact_exists(db: Session, owner_id: str, contact_user_id: str) -> bool:
    return (
        db.scalar(
            select(Contact.id).where(
                Contact.owner_id == owner_id,
                Contact.contact_user_id == contact_user_id,
            )
        )
        is not None
    )


def add_contact(
    db: Session, owner_id: str, contact_user_id: str, nickname: str | None
) -> Contact:
    contact = Contact(
        owner_id=owner_id, contact_user_id=contact_user_id, nickname=nickname
    )
    db.add(contact)
    return contact
