"""Explicit local-only initialization of a dedicated demo user, without inference."""
from backend.app.core.config import get_settings


def main() -> int:
    if get_settings().APP_ENV != "development":
        raise SystemExit("Demo user initialization is development-only.")
    from sqlalchemy import select
    from backend.app.db.session import SessionLocal
    from backend.app.models import User

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "karya-demo@example.invalid"))
        if user is None:
            user = User(email="karya-demo@example.invalid", full_name="Karya Local Demo")
            db.add(user)
            db.flush()
        if not user.is_active or user.google_subject is not None:
            raise SystemExit("Dedicated local demo account is unavailable.")
        user_id = user.id
        db.commit()
    print(user_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
