from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User
from app.repositories import contacts as contact_repository
from app.repositories.users import (
    USER_NOT_FOUND,
    find_user_by_identifier,
    matches_phone,
    normalize_username,
    search_users,
)
from app.schemas import ContactCreate
from app.services.chat import user_dict

DUPLICATE_CONTACT = "This user is already in your contacts."


class ContactError(Exception):
    def __init__(self, http_status: int, detail: str):
        super().__init__(detail)
        self.http_status = http_status
        self.detail = detail


def search_contacts(db: Session, owner: User, query: str) -> list[dict]:
    users = search_users(db, query, {owner.id})
    saved = contact_repository.contact_ids_for_users(
        db, owner.id, [user.id for user in users]
    )
    return [
        {
            **user_dict(other),
            "is_online": False,
            "last_seen": None,
            "bio": "",
            "is_contact": other.id in saved,
            "demo_phone_number": other.demo_phone_number,
            "phone_number": other.phone_number
            if (other.id in saved or matches_phone(other.phone_number, query))
            else None,
        }
        for other in users
    ]


def list_contacts(db: Session, owner: User) -> list[dict]:
    return [
        {
            **user_dict(other),
            "phone_number": other.phone_number,
            "demo_phone_number": other.demo_phone_number,
            "nickname": contact.nickname,
        }
        for contact, other in contact_repository.list_contacts_for_owner(db, owner.id)
    ]


def add_contact(db: Session, owner: User, body: ContactCreate) -> dict:
    identifier = body.identifier or body.phone_number
    if identifier is None and body.username:
        identifier = "@" + normalize_username(body.username)
    if not body.user_id and not identifier:
        raise ContactError(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a phone number or username."
        )

    other = (
        contact_repository.get_user(db, body.user_id)
        if body.user_id
        else find_user_by_identifier(db, identifier)
    )
    if other is None:
        raise ContactError(status.HTTP_404_NOT_FOUND, USER_NOT_FOUND)
    if other.id == owner.id:
        raise ContactError(
            status.HTTP_400_BAD_REQUEST, "You cannot add yourself as a contact."
        )
    if contact_repository.contact_exists(db, owner.id, other.id):
        raise ContactError(status.HTTP_409_CONFLICT, DUPLICATE_CONTACT)

    nickname = (body.nickname or "").strip() or None
    contact_repository.add_contact(db, owner.id, other.id, nickname)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if contact_repository.contact_exists(db, owner.id, other.id):
            raise ContactError(status.HTTP_409_CONFLICT, DUPLICATE_CONTACT) from None
        raise
    return {
        **user_dict(other),
        "phone_number": other.phone_number,
        "demo_phone_number": other.demo_phone_number,
        "nickname": nickname,
    }
