"""Isolated browser fixture. Never imported by the deployed app."""

from sqlalchemy import update

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.rate_limit import SlidingWindow, get_limiter
from app.core.security import encode_pin
from app.core.seed import seed
from app.main import app
from app.models import User

if settings.app_env != "test":
    raise RuntimeError("Browser fixture requires APP_ENV=test")

# All simulated users share one IP. Production keeps the normal rate window.
test_limiter = SlidingWindow(window=2)
app.dependency_overrides[get_limiter] = lambda: test_limiter
with SessionLocal() as db:
    seed(db)
    db.execute(
        update(User)
        .where(
            User.demo_phone_number.in_([f"+120255501{i:02d}" for i in range(1, 6)]),
            User.pin_hash.is_(None),
        )
        .values(pin_hash=encode_pin("493827"))
    )
    db.commit()
