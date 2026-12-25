
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.enums import (
    InputType,
    Language,
    WorkflowStatus,
)
from ..db.base import Base
from .common import UUIDMixin, TimestampMixin


class Workflow(UUIDMixin, TimestampMixin, Base):

    __tablename__ = "workflows"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    original_request: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    normalized_request: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    input_type: Mapped[str] = mapped_column(
        String(20),
        default=InputType.TEXT.value,
        nullable=False,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        default=Language.ENGLISH.value,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default=WorkflowStatus.PENDING.value,
        index=True,
        nullable=False,
    )

    intent: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    plan: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    missing_information: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
