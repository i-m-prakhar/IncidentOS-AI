from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, ForeignKey, String, Text, Integer, select, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from .settings import get_settings

class Base(DeclarativeBase):
    pass

class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open")
    priority: Mapped[str] = mapped_column(String(16), default="untriaged")
    resolution_note: Mapped[str] = mapped_column(Text, default=
    "")

class Workflow(Base):
    __tablename__ = "workflows"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    ticket_id: Mapped[int] = mapped_column(Integer, ForeignKey("tickets.id"))
    stage: Mapped[str] = mapped_column(String(32), default="created")
    severity: Mapped[str] = mapped_column(String(16), default="unknown")
    evidence: Mapped[str] = mapped_column(Text, default="[]")
    recommendation: Mapped[str] = mapped_column(Text, default=
    "")
    approval_actor: Mapped[str] = mapped_column(String(128), default=
    "")
    requested_at: Mapped[str] = mapped_column(String(64), default=lambda:
    datetime.now(timezone.utc).isoformat())

class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    workflow_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(60))
    details: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[str] = mapped_column(String(64), default=lambda:
    datetime.now(timezone.utc).isoformat())

def create_session_factory(url: str | None = None):
    target = url or get_settings().database_url
    if target.startswith("sqlite:///") and ":memory:" not in target:
        Path(target.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(target, connect_args={"check_same_thread": False} if
        target.startswith("sqlite:") else {}, future=True)
        Base.metadata.create_all(engine)
        return sessionmaker(engine, expire_on_commit=False)

def add_audit(db, tenant: str, workflow_id: str, action: str, details: str):
    db.add(Audit(tenant_id=tenant, workflow_id=workflow_id, action=action, details=details))