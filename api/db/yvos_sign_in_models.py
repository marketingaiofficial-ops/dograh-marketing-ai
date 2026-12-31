"""YourVoiceOS platform-wide settings and Google sign-in links (fork, add-only).
Nothing in Dograh's own code reads or writes these tables."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String

from api.db.models import Base


class YvosPlatformSettingModel(Base):
    """One platform-wide setting. Not for secrets: values are plain."""

    __tablename__ = "yvos_platform_settings"

    key = Column(String(64), primary_key=True)
    value = Column(JSON, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class YvosGoogleAccountModel(Base):
    """The Google account a person signs in with. Google's own id for it, not
    the email, which can move to somebody else."""

    __tablename__ = "yvos_google_accounts"

    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    google_id = Column(String(255), nullable=False, unique=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
