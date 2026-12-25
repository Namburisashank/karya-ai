
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.enums import LogLevel
from ..db.base import Base
from .common import UUIDMixin, utc_now


class ExecutionLog(UUIDMixin, Base):

    __tablename__ = "execution_logs"

    workflow_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workflows.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    action_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("actions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    level: Mapped[str] = mapped_column(
        String(20),
        default=LogLevel.INFO.value,
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(80),
        index=True,
        nullable=False,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    details: Mapped[dict] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        index=True,
        nullable=False,
    )
