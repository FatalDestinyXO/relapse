from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class IncidentRow(Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    logs: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16))
    signature: Mapped[str] = mapped_column(String(160), index=True)
    failure_mode: Mapped[str] = mapped_column(String(80), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    opened_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    hindsight_synced: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (CheckConstraint("severity in ('low','medium','high','critical')", name="ck_incident_severity"),)


class FixRow(Base):
    __tablename__ = "fixes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    text: Mapped[str] = mapped_column(String(500))
    canonical_key: Mapped[str] = mapped_column(String(200), index=True)
    recommended_at: Mapped[datetime] = mapped_column(DateTime)


class OutcomeRow(Base):
    __tablename__ = "fix_outcomes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fix_id: Mapped[int] = mapped_column(ForeignKey("fixes.id"), index=True)
    result: Mapped[str] = mapped_column(String(16))
    verified_by: Mapped[str] = mapped_column(String(80), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    __table_args__ = (CheckConstraint("result in ('held','failed')", name="ck_outcome_result"),)


class RelapseRow(Base):
    __tablename__ = "relapses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    new_incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    original_incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"))
    fix_id: Mapped[int] = mapped_column(ForeignKey("fixes.id"), index=True)
    outcome_id: Mapped[int] = mapped_column(ForeignKey("fix_outcomes.id"))
    days_since_fix: Mapped[int] = mapped_column(Integer)
    within_window: Mapped[bool] = mapped_column(Boolean)
    detected_at: Mapped[datetime] = mapped_column(DateTime)
