"""YourVoiceOS blocked users (fork, add-only). Nothing in Dograh's own code
reads or writes this table."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from api.db.models import Base


class YvosUserBlockModel(Base):
    """One row per person who is blocked now; unblocking removes it.

    The password hash is kept here while blocked, so the ordinary sign-in
    refuses them without knowing about blocks, and is put back afterwards.
    """

    __tablename__ = "yvos_user_blocks"

    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Also the archived_at of the API keys switched off by this block.
    blocked_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    reason = Column(String(300), nullable=False)
    blocked_by = Column(Integer, nullable=True)
    password_hash = Column(String, nullable=True)
