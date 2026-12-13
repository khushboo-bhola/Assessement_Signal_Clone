from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User
from app.schemas import ContactCreate
from app.services.contacts import (
    ContactError,
    add_contact,
    list_contacts,
    search_contacts,
)

router = APIRouter(prefix="/api", tags=["contacts"])


@router.get("/users/search")
def search(
    q: Annotated[str, Query(max_length=120)] = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return search_contacts(db, user, q)


@router.get("/contacts")
def contacts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list_contacts(db, user)


@router.post("/contacts", status_code=201)
def create_contact(
    body: ContactCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return add_contact(db, user, body)
    except ContactError as error:
        raise HTTPException(error.http_status, error.detail) from error
