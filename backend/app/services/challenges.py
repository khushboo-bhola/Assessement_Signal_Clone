import hmac
from datetime import timedelta
from math import ceil

from fastapi import HTTPException
from sqlalchemy import delete, or_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.security import matches, proof
from app.models import OTPChallenge, now, uid


def challenge(
    db: Session, identifier: str, value: str, *, attempt_window: timedelta | None = None
):
    key = uid()
    data = {
        "id": key,
        "identifier": identifier,
        "otp_hash": proof(f"challenge:{key}", value),
        "created_at": now(),
        "expires_at": now() + (attempt_window or timedelta(minutes=5)),
        "attempts": 0,
        "consumed": False,
    }
    db.execute(delete(OTPChallenge).where(OTPChallenge.expires_at <= now()))
    renewed = (
        {
            **data,
            "attempts": OTPChallenge.attempts,
            "expires_at": OTPChallenge.expires_at,
        }
        if attempt_window
        else data
    )
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(
        insert(OTPChallenge)
        .values(**data)
        .on_conflict_do_update(index_elements=["identifier"], set_=renewed)
    )
    db.commit()


def consume(
    db: Session,
    identifier: str,
    value: str,
    pin_hash: str | None = None,
    pin: str | None = None,
    *,
    lock_until_expiry: bool = False,
):
    # Acquire a write lock before inspecting counters. Keep consumption and login atomic.
    row = db.scalar(
        update(OTPChallenge)
        .where(
            OTPChallenge.identifier == identifier,
            OTPChallenge.expires_at > now(),
            or_(OTPChallenge.consumed.is_(False), OTPChallenge.attempts >= 5),
        )
        .values(attempts=OTPChallenge.attempts)
        .returning(OTPChallenge)
    )
    if not row:
        db.execute(
            update(OTPChallenge)
            .where(
                OTPChallenge.identifier == identifier, OTPChallenge.expires_at <= now()
            )
            .values(consumed=True)
        )
        db.commit()
        raise HTTPException(
            400,
            {
                "code": "OTP_EXPIRED",
                "message": "Expired or already used. Request a new code.",
            },
        )
    retry_after = (
        str(max(1, ceil((row.expires_at - now()).total_seconds())))
        if lock_until_expiry
        else "30"
    )
    lock_message = (
        "Too many incorrect PIN attempts. Try again later."
        if lock_until_expiry
        else "Challenge locked. Request a new code."
    )
    if row.attempts >= 5:
        raise HTTPException(
            429,
            {
                "code": "OTP_MAX_ATTEMPTS",
                "message": lock_message,
                "remaining_attempts": 0,
            },
            headers={"Retry-After": retry_after},
        )
    valid = hmac.compare_digest(row.otp_hash, proof(f"challenge:{row.id}", value))
    if pin is not None:
        valid = valid and matches(pin_hash, pin)
    if not valid:
        row.attempts += 1
        row.consumed = row.attempts >= 5
        db.commit()
        if row.attempts >= 5:
            raise HTTPException(
                429,
                {
                    "code": "OTP_MAX_ATTEMPTS",
                    "message": lock_message,
                    "remaining_attempts": 0,
                },
                headers={"Retry-After": retry_after},
            )
        raise HTTPException(
            400,
            {
                "code": "INVALID_PIN" if pin else "INVALID_OTP",
                "message": f"Incorrect {'PIN' if pin else 'code'}. Please try again.",
                "remaining_attempts": 5 - row.attempts,
            },
        )
    row.consumed = True
    db.flush()
