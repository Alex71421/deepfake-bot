import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, String, Boolean, true, func, ForeignKey, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase): pass


class UserDB(Base):
    """Модель пользователя в PostgreSQL"""
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str | None] = mapped_column(String)
    first_name: Mapped[str | None] = mapped_column(String)
    is_allowed: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    jobs: Mapped[list["JobDB"]] = relationship(back_populates="user")


class JobDBStatus(StrEnum):
    QUEUED = 'queued'
    RUNNING = 'running'
    DONE = 'done'
    FAILED = 'failed'


class JobDB(Base):
    """Модель задачи в PostgreSQL"""
    __tablename__ = 'jobs'

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    photo_file_id: Mapped[str] = mapped_column(String)
    video_file_id: Mapped[str] = mapped_column(String)
    mode: Mapped[str] = mapped_column(String)
    status: Mapped[JobDBStatus] = mapped_column(String(20), default=JobDBStatus.QUEUED,
                                                server_default=JobDBStatus.QUEUED, index=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    error_message: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    done_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["UserDB"] = relationship(back_populates="jobs")
