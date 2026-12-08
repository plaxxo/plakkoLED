from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import event
from config import settings
import logging

logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {},
)

if "sqlite" in settings.database_url:
    @event.listens_for(engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
)

Base = declarative_base()


async def get_db():
    from fastapi import HTTPException

    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except HTTPException:
            await session.rollback()
            raise
        except Exception as e:
            await session.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            await session.close()

def _create_sync_engine():
    from sqlalchemy import create_engine
    db_path = settings.database_url.replace("sqlite+aiosqlite:///", "sqlite:///")
    return create_engine(db_path)

def _migrate_missing_columns(sync_engine) -> None:
    from sqlalchemy import inspect as sa_inspect, text

    inspector = sa_inspect(sync_engine)
    with sync_engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {
                row[1] for row in conn.execute(text(f"PRAGMA table_info({table.name})"))
            }
            for column in table.columns:
                if column.name in existing:
                    continue
                if not column.nullable:
                    logger.warning(
                        "Column %s.%s is NOT NULL and cannot be auto-added; "
                        "a manual migration is required",
                        table.name, column.name,
                    )
                    continue
                column_type = column.type.compile(sync_engine.dialect)
                conn.execute(
                    text(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {column_type}')
                )
                logger.info("Added missing column %s.%s", table.name, column.name)

async def init_db():
    import os

    db_path = settings.database_url.replace("sqlite+aiosqlite:///", "")

    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)

    sync_engine = _create_sync_engine()
    try:
        Base.metadata.create_all(sync_engine)
        logger.info("Database tables initialized")
        _migrate_missing_columns(sync_engine)
    finally:
        sync_engine.dispose()

async def close_db():
    await engine.dispose()
    logger.info("Database engine disposed")
