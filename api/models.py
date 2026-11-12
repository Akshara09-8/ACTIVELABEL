"""Database tables. Types are portable, so the same schema runs on SQLite and Postgres."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    """Filled from the auth provider on first sign-in; admins change roles."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    auth_id: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)  # "sub"
    role: Mapped[str] = mapped_column(String(20), default="guest")  # admin/annotator/guest
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    dataset: Mapped[str] = mapped_column(String(200))
    strategy: Mapped[str] = mapped_column(String(40))
    budget_pct: Mapped[float] = mapped_column(Float, default=5.0)
    batch_size: Mapped[int] = mapped_column(Integer, default=20)
    label_set: Mapped[list] = mapped_column(JSON)  # class names; a label value is an index
    seed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProjectMember(Base):
    """Who can see a project. Admins see every project; everyone else only their own."""

    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class Clip(Base):
    __tablename__ = "clips"
    __table_args__ = (UniqueConstraint("project_id", "clip_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    clip_key: Mapped[str] = mapped_column(String(200))  # the dataset's own clip id
    storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)  # Phase 4
    split: Mapped[str] = mapped_column(String(10))  # "pool" or "test"
    features: Mapped[bytes] = mapped_column(LargeBinary)  # float32 vector
    gold_label: Mapped[int | None] = mapped_column(Integer, nullable=True)  # test clips only


class Label(Base):
    """One row per human answer; the latest per clip counts."""

    __tablename__ = "labels"
    id: Mapped[int] = mapped_column(primary_key=True)
    clip_id: Mapped[int] = mapped_column(ForeignKey("clips.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    value: Mapped[int] = mapped_column(Integer)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Round(Base):
    """One row per retrain."""

    __tablename__ = "rounds"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    n_labelled: Mapped[int] = mapped_column(Integer)
    strategy: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Metric(Base):
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"), unique=True)
    accuracy: Mapped[float] = mapped_column(Float)
    macro_f1: Mapped[float] = mapped_column(Float)
    per_class_json: Mapped[dict] = mapped_column(JSON)


class QueueItem(Base):
    """What the strategy picked and why. status: queued -> assigned -> done (or stale)."""

    __tablename__ = "queue_items"
    __table_args__ = (Index("ix_queue_round_status_rank", "round_id", "status", "rank"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"))
    clip_id: Mapped[int] = mapped_column(ForeignKey("clips.id"), index=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
