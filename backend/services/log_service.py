import asyncio
import logging
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Deque, List, Optional, Tuple

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from models.db_models import DBWledLog

logger = logging.getLogger(__name__)

_BUFFER_MAX = 5000
_MESSAGE_MAX = 2000
_TABLE_CAP = 2000


class LogCaptureHandler(logging.Handler):
    """Thread-safe logging handler that only buffers records in memory."""

    def __init__(self, level: int = logging.INFO):
        super().__init__(level=level)
        self._buffer: Deque[dict] = deque(maxlen=_BUFFER_MAX)
        self._lock = threading.Lock()
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("uvicorn.access"):
            return
        if record.name.startswith("sqlalchemy") and record.levelno < logging.WARNING:
            return

        message = record.getMessage() or ""
        if record.exc_info:
            import traceback
            tb = traceback.format_exception(*record.exc_info)
            message = f"{message} | {tb[-1].strip()}" if tb else message

        entry = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc),
            "level": record.levelname,
            "source": record.name[:100],
            "message": message[:_MESSAGE_MAX],
        }
        with self._lock:
            self._buffer.append(entry)
            self.count += 1

    def drain(self) -> List[dict]:
        with self._lock:
            taken = list(self._buffer)
            self._buffer.clear()
        return taken

class LogService:
    """CRUD access to the wled_logs table (request-scoped session)."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def add_many(self, entries: List[dict]) -> int:
        if not entries:
            return 0
        self.db.add_all([DBWledLog(**entry) for entry in entries])
        await self.db.flush()
        return len(entries)

    async def search(
        self,
        level: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Tuple[List[DBWledLog], int]:
        stmt = select(DBWledLog)
        count_stmt = select(func.count()).select_from(DBWledLog)
        if level:
            stmt = stmt.where(DBWledLog.level == level.upper())
            count_stmt = count_stmt.where(DBWledLog.level == level.upper())
        if q:
            like = f"%{q}%"
            cond = (DBWledLog.message.ilike(like)) | (DBWledLog.source.ilike(like))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        total = (await self.db.execute(count_stmt)).scalar() or 0
        result = await self.db.execute(
            stmt.order_by(DBWledLog.ts.desc(), DBWledLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all()), total

    async def clear(self) -> int:
        result = await self.db.execute(delete(DBWledLog))
        return result.rowcount or 0

    async def prune(self, keep: int = _TABLE_CAP) -> int:
        count_stmt = select(func.count()).select_from(DBWledLog)
        total = (await self.db.execute(count_stmt)).scalar() or 0
        if total <= keep:
            return 0

        cutoff_stmt = (
            select(DBWledLog.id)
            .order_by(DBWledLog.ts.desc(), DBWledLog.id.desc())
            .offset(keep)
            .limit(total - keep)
        )
        ids = list((await self.db.execute(cutoff_stmt)).scalars().all())
        if not ids:
            return 0
        result = await self.db.execute(
            delete(DBWledLog).where(DBWledLog.id.in_(ids))
        )
        return result.rowcount or 0

class BackgroundLogService:
    """LogService wrapper that opens a fresh DB session per operation.

    Used by the background flush loop (mirrors BackgroundDeviceService).
    """

    async def _execute(self, func, *args, **kwargs):
        async with AsyncSessionLocal() as session:
            try:
                service = LogService(session)
                result = await func(service, *args, **kwargs)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise

    async def add_many(self, entries: List[dict]) -> int:
        return await self._execute(lambda s, e: s.add_many(e), entries)

    async def prune(self, keep: int = _TABLE_CAP) -> int:
        return await self._execute(lambda s, k: s.prune(k), keep)

class LogFlushLoop:
    """Background task draining the capture buffer into the database."""

    def __init__(
        self,
        handler: LogCaptureHandler,
        service: BackgroundLogService,
        interval_seconds: float = 2.0,
        prune_seconds: float = 3600.0,
    ):
        self._handler = handler
        self._service = service
        self._interval = interval_seconds
        self._prune_interval = prune_seconds
        self._task: Optional[asyncio.Task] = None
        self._last_error_log = 0.0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        try:
            await self._flush_now()
        except Exception as e:  # pragma: no cover - shutdown robustness
            logger.error(f"Final log flush failed: {e}")

    async def _run(self) -> None:
        next_prune = 0.0
        while True:
            await asyncio.sleep(self._interval)
            try:
                await self._flush_now()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                now = asyncio.get_event_loop().time()
                if now - self._last_error_log > self._prune_interval:
                    self._last_error_log = now
                    logger.error(f"Log flush failed: {e}")
                continue
            if asyncio.get_event_loop().time() >= next_prune:
                next_prune = asyncio.get_event_loop().time() + self._prune_interval
                try:
                    await self._service.prune()
                except Exception as e:
                    logger.error(f"Log prune failed: {e}")

    async def _flush_now(self) -> None:
        entries = self._handler.drain()
        if entries:
            await self._service.add_many(entries)
