from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker


class Database:
    def __init__(self, db_url: str):
        self.engine = create_async_engine(db_url)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def close(self) -> None:
        """Закрытие двигателя SQLAlchemy"""
        await self.engine.dispose()