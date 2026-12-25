"""YourVoiceOS launch add-on tables (fork, add-only).

New ``yvos_*`` tables only; nothing in Dograh's own code reads them.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)

from api.db.models import Base


def _now():
    return datetime.now(UTC)


class YvosBalanceAlertModel(Base):
    """The last wallet warning emailed to a workspace, so each one is sent
    once. The row goes away when the balance is healthy again."""

    __tablename__ = "yvos_balance_alerts"

    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    # low | empty
    level = Column(String(8), nullable=False)
    balance_paise = Column(BigInteger, nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=False, default=_now)


class YvosTestCaseModel(Base):
    """A saved simulated caller for one agent, with its pass/fail checks."""

    __tablename__ = "yvos_test_cases"

    id = Column(Integer, primary_key=True)
    organization_id = Column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_id = Column(
        Integer,
        ForeignKey("workflows.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(120), nullable=False)
    persona = Column(Text, nullable=False)
    criteria = Column(JSON, nullable=False, default=list)
    max_turns = Column(Integer, nullable=False, default=10)
    last_result = Column(JSON, nullable=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)
