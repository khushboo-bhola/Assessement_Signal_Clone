from datetime import timedelta
from secrets import token_hex

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import SlidingWindow, get_limiter
from app.core.security import (
    decode,
    encode_pin,
    get_current_user,
    matches,
    proof,
    sign,
    unauthorized,
)
from app.models import OTPChallenge, User
from app.schemas import (
    DemoOTP,
    DemoPhone,
    DemoPINProof,
    PinChange,
    ProfileComplete,
    ProfileUpdate,
    RefreshRequest,
)
from app.services import challenges, sessions

router = APIRouter(prefix="/api/auth", tags=["auth"])


def local_demo_login(request: Request) -> bool:
    return (
        settings.app_env == "development"
        and request.client is not None
        and request.client.host in {"127.0.0.1", "::1"}
        and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        and not any(
            name in request.headers
            for name in ("forwarded", "x-forwarded-for", "x-forwarded-host")
        )
    )


def demo_account(db: Session, phone: str):
    return db.scalar(select(User).where(User.demo_phone_number == phone))


@router.post("/demo-otp/request")
def request_demo_otp(
    body: DemoPhone,
    request: Request,
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    limits.check(request, "request-demo-otp", 10)
    existing = demo_account(db, body.phone_number)
    if db.scalar(select(User.id).where(User.phone_number == body.phone_number)):
        raise HTTPException(
            409,
            {
                "code": "PHONE_ALREADY_EXISTS",
                "message": "This phone number already has an account.",
            },
        )
    if existing and not existing.pin_hash and not local_demo_login(request):
        raise HTTPException(
            409,
            "Set a sign-in PIN from an existing signed-in session first.",
        )
    challenges.challenge(db, "demo:" + body.phone_number, "123456")
    return {
        "requires_profile": existing is None,
        **({"pin_available": True} if existing and existing.pin_hash else {}),
    }


@router.post("/demo-otp", status_code=201)
def demo_otp(
    body: DemoOTP,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    limits.check(request, "demo-otp", 12)
    challenges.consume(db, "demo:" + body.phone_number, body.code)
    returning = demo_account(db, body.phone_number)
    if returning:
        response.status_code = 200
        returning = sessions.lock_user(db, returning.id)
        if returning is None:
            raise unauthorized()
        if returning.pin_hash:
            token = sign(
                returning.id,
                "demo-pin",
                returning.token_version,
                credential=proof(
                    "demo-pin-credential:" + returning.id, returning.pin_hash
                ),
            )
            challenges.challenge(
                db, "demo-pin:" + returning.id, token, attempt_window=timedelta(hours=1)
            )
            return {
                "requires_demo_pin": True,
                "demo_pin_challenge": token,
            }
        if local_demo_login(request):
            return sessions.issue(db, returning)
        raise HTTPException(
            409, "Set a sign-in PIN from an existing signed-in session first."
        )
    existing = (
        select(User.id)
        .where(
            or_(
                User.demo_phone_number == body.phone_number,
                User.phone_number == body.phone_number,
            )
        )
        .limit(1)
    )
    duplicate = HTTPException(409, "This phone number already has an account.")
    if db.scalar(existing):
        raise duplicate
    if not body.display_name:
        token = sign(body.phone_number, "demo-profile", 0)
        challenges.challenge(db, "demo-profile:" + body.phone_number, token)
        return {
            "requires_profile": True,
            "profile_token": token,
        }
    return create_demo_profile(db, body.phone_number, body.display_name, body.username)


def create_demo_profile(db, phone, name, username, *, avatar_color="#2C6BED"):
    if db.scalar(
        select(User.id).where(
            or_(User.demo_phone_number == phone, User.phone_number == phone)
        )
    ):
        raise HTTPException(409, "This phone number already has an account.")
    user = User(
        username=username or "demo_" + token_hex(12),
        demo_phone_number=phone,
        display_name=name,
        avatar_color=avatar_color,
        avatar_initials="".join(part[0] for part in name.split())[:2].upper()[:4],
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "The phone number or username is already in use."
        ) from None
    return sessions.issue(db, user)


def private_demo_pin(value: str) -> bool:
    return (
        len(value) == 6
        and len(set(value)) > 1
        and value
        not in {
            "123456",
            "654321",
            "012345",
            "987654",
            "123123",
            "121212",
            "112233",
        }
    )


@router.post("/demo-pin")
def demo_pin(
    body: DemoPINProof,
    request: Request,
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    limits.check(request, "demo-pin", 20)
    claims = decode(body.challenge, "demo-pin")
    user = sessions.lock_user(db, claims["sub"])
    if (
        user is None
        or user.demo_phone_number is None
        or user.token_version != claims["tv"]
        or not user.pin_hash
        or proof("demo-pin-credential:" + user.id, user.pin_hash)
        != claims.get("credential")
    ):
        raise unauthorized()

    identifier = "demo-pin:" + user.id
    challenges.consume(
        db,
        identifier,
        body.challenge,
        user.pin_hash if private_demo_pin(body.pin) else None,
        body.pin,
        lock_until_expiry=True,
    )
    db.execute(delete(OTPChallenge).where(OTPChallenge.identifier == identifier))
    return sessions.issue(db, user)


@router.post("/complete-profile")
def complete(body: ProfileComplete, db: Session = Depends(get_db)):
    phone = decode(body.profile_token, "demo-profile")["sub"]
    challenges.consume(db, "demo-profile:" + phone, body.profile_token)
    return create_demo_profile(
        db,
        phone,
        body.display_name,
        body.username,
        avatar_color=body.avatar_color,
    )


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return sessions.private_user(user)


@router.patch("/me")
def update_me(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(user, key, value.strip())
    if body.display_name:
        user.avatar_initials = "".join(p[0] for p in user.display_name.split())[
            :2
        ].upper()[:4]
    db.commit()
    return sessions.private_user(user)


@router.post("/pin")
def set_pin(
    body: PinChange,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    limits.check(request, "manage-pin", 10, user.id)
    user = sessions.lock_user(db, user.id)
    if user is None:
        raise unauthorized()
    if user.demo_phone_number is None:
        raise HTTPException(403, "PIN management requires a demo phone profile.")
    if user.pin_hash and (
        not body.current_pin or not matches(user.pin_hash, body.current_pin)
    ):
        raise HTTPException(400, "Incorrect current PIN")
    if not private_demo_pin(body.pin):
        raise HTTPException(
            400,
            "Choose a private six-digit PIN different from the demo code or common sequences.",
        )
    user.pin_hash = encode_pin(body.pin)
    db.commit()
    updated = sessions.private_user(user)
    return {**updated, "user": updated}


@router.post("/refresh")
def refresh(
    body: RefreshRequest,
    request: Request,
    db: Session = Depends(get_db),
    limits: SlidingWindow = Depends(get_limiter),
):
    limits.check(request, "refresh", 20)
    return sessions.rotate(db, body.refresh_token)


@router.post("/ws-ticket")
def ticket(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return sessions.issue_ticket(db, user, request.state.family)


@router.post("/logout")
def logout(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sessions.lock_user(db, user.id)
    sessions.revoke(db, user.id, request.state.family)
    return {"message": "Logged out"}
