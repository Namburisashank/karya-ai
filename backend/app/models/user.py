
from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from ..core.enums import Language
from ..db.base import Base
from .common import UUIDMixin, TimestampMixin


class User(UUIDMixin, TimestampMixin, Base):

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(320),
        unique=True,
        index=True,
        nullable=False,
    )

    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    preferred_language: Mapped[str] = mapped_column(
        String(10),
        default=Language.ENGLISH.value,
        nullable=False,
    )

    google_subject: Mapped[str | None] = mapped_column(
        String(255),
        unique=True,
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
