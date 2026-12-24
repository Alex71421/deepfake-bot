from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from db.models import UserDB, JobDB, JobDBStatus


class Repository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self.session_factory = session_factory

    async def upsert_user(self, user_id: int, username: str | None = None, first_name: str | None = None) -> UserDB:
        """Добавляет в бд пользователя, если такого нет. Если есть - обновляет юзернейм и имя"""
        async with self.session_factory() as session:
            user = await session.get(UserDB, user_id)
            if user:
                user.username = username
                user.first_name = first_name
            else:
                user = UserDB(id=user_id, username=username, first_name=first_name)
                session.add(user)
            await session.commit()
            await session.refresh(user)
            return user

    async def get_user(self, user_id: int) -> UserDB | None:
        """Возвращает объект UserDB по id"""
        async with self.session_factory() as session:
            user = await session.get(UserDB, user_id)
            return user

    async def get_job(self, job_id: int) -> JobDB | None:
        """Возвращает объект JobDB по id"""
        async with self.session_factory() as session:
            job = await session.get(JobDB, job_id)
            return job

    async def get_jobs_by_user(self, user_id: int, limit: int) -> list[JobDB]:
        """Возвращает N последних задача пользователя"""
        async with self.session_factory() as session:
            stmt = (
                select(JobDB)
                .where(JobDB.user_id == user_id)
                .order_by(JobDB.id.desc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def mark_running_jobs_failed(self, error_message: str = "Обработка прервана из-за остановки воркера") -> list[
        JobDB]:
        """Обновляет всем задачам со статусом RUNNING на FAILED и возвращает их"""
        async with self.session_factory() as session:
            stmt = (
                update(JobDB)
                .where(JobDB.status == JobDBStatus.RUNNING)
                .values(status=JobDBStatus.FAILED, done_at=datetime.now(timezone.utc), error_message=error_message)
                .returning(JobDB)
            )
            result = (await session.execute(stmt)).scalars().all()
            await session.commit()
            return list(result)

    async def add_job(self, user_id: int, photo_file_id: str, video_file_id: str, mode: str,
                      message_id: int | None = None, ) -> JobDB:
        """Добавляет задачу в бд"""
        async with self.session_factory() as session:
            job = JobDB(user_id=user_id, photo_file_id=photo_file_id, video_file_id=video_file_id, mode=mode,
                        message_id=message_id)
            session.add(job)
            await session.commit()
            await session.refresh(job)
            return job

    async def change_job_status(self, job_id: int, new_status: JobDBStatus, error_message: str | None = None) -> JobDB | None:
        """Меняет статус задачи"""
        async with self.session_factory() as session:
            job = await session.get(JobDB, job_id)
            if not job:
                return None
            job.status = new_status
            if new_status in (JobDBStatus.FAILED, JobDBStatus.DONE):
                job.done_at = datetime.now(timezone.utc)
                if new_status == JobDBStatus.FAILED:
                    job.error_message = error_message
            await session.commit()
            return job