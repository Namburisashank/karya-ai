
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base
from .common import UUIDMixin, TimestampMixin


class Artifact(UUIDMixin, TimestampMixin, Base):

    __tablename__ = "artifacts"

    __table_args__ = (
        UniqueConstraint(
            "storage_path",
            name="uq_artifact_storage_path",
        ),
        CheckConstraint(
            "file_size >= 0",
            name="ck_artifact_file_size",
        ),
    )

    action_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("actions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    artifact_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    storage_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    mime_type: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    file_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    checksum_sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
