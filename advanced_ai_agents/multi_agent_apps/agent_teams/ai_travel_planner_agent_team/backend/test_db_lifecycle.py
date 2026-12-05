import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from services import db_service


class DatabaseLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        db_service._engine = None
        db_service._session_factory = None

    async def asyncTearDown(self):
        db_service._engine = None
        db_service._session_factory = None

    async def test_failed_health_check_can_be_retried(self):
        failed_engine, healthy_engine = MagicMock(), MagicMock()
        failed_engine.dispose = AsyncMock()
        healthy_engine.dispose = AsyncMock()
        failed_session, healthy_session = AsyncMock(), AsyncMock()
        failed_session.execute.side_effect = ConnectionError("database restarting")
        factories = [MagicMock(), MagicMock()]
        factories[0].return_value.__aenter__.return_value = failed_session
        factories[1].return_value.__aenter__.return_value = healthy_session
        with patch.object(db_service, "create_async_engine", side_effect=[failed_engine, healthy_engine]), patch.object(db_service, "async_sessionmaker", side_effect=factories):
            with self.assertRaises(ConnectionError):
                await db_service.initialize_db_pool()
            self.assertIsNone(db_service._engine)
            self.assertIsNone(db_service._session_factory)
            failed_engine.dispose.assert_awaited_once()
            await db_service.initialize_db_pool()
        self.assertIs(db_service._engine, healthy_engine)
        healthy_session.execute.assert_awaited_once()

    async def test_cancellation_disposes_the_unpublished_engine(self):
        engine, session, factory = MagicMock(), AsyncMock(), MagicMock()
        engine.dispose = AsyncMock()
        session.execute.side_effect = asyncio.CancelledError
        factory.return_value.__aenter__.return_value = session
        with patch.object(db_service, "create_async_engine", return_value=engine), patch.object(db_service, "async_sessionmaker", return_value=factory):
            with self.assertRaises(asyncio.CancelledError):
                await db_service.initialize_db_pool()
        engine.dispose.assert_awaited_once()
        self.assertIsNone(db_service._engine)
        self.assertIsNone(db_service._session_factory)

    async def test_close_invalidates_the_session_factory(self):
        engine = MagicMock()
        engine.dispose = AsyncMock()
        db_service._engine, db_service._session_factory = engine, MagicMock()
        await db_service.close_db_pool()
        self.assertIsNone(db_service._engine)
        self.assertIsNone(db_service._session_factory)
        await db_service.close_db_pool()
        engine.dispose.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
