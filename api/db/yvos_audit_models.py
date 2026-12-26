"""YourVoiceOS audit log table (fork, add-only). Nothing in Dograh's own code
reads or writes it."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)

from api.db.models import Base


class YvosAuditLogModel(Base):
    """One thing somebody did in a workspace. Rows are only ever added.

    The person's email is copied, so the entry still says who did it after
    they leave. Secret values never reach ``changes``: a changed key is
    recorded as changed, without its old or new value.
    """

    __tablename__ = "yvos_audit_logs"
    __table_args__ = (
        Index("ix_yvos_audit_logs_org_created", "organization_id", "created_at", "id"),
        Index("ix_yvos_audit_logs_org_resource", "organization_id", "resource_id"),
    )

    id = Column(BigInteger, primary_key=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    # What was touched: see api/services/yvos/audit_rules.py.
    module = Column(String(32), nullable=False)
    action = Column(String(32), nullable=False)
    resource_id = Column(String(64), nullable=True)
    resource_name = Column(String(300), nullable=True)
    user_id = Column(Integer, nullable=True)
    user_email = Column(String(320), nullable=True)
    # dashboard | api_key | mcp | ai_builder | support_login | platform_admin
    source = Column(String(20), nullable=False)
    api_key_prefix = Column(String(16), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    # [{"field": label, "before": text|null, "after": text|null, "secret": bool}]
    changes = Column(JSON, nullable=False, default=list)
    meta = Column(JSON, nullable=False, default=dict)
