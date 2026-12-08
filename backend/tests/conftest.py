import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: F401

import pytest
from datetime import datetime
from typing import AsyncGenerator
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.db_models import DBDevice, DBGroup, Base
from config import Settings
from database import get_db, Base as AsyncBase


TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture
def test_settings():
    return Settings(
        database_url=TEST_DATABASE_URL,
        host="0.0.0.0",
        port=8000,
        debug=True,
        discovery_scan_interval=10,
        discovery_timeout=5,
        wled_timeout=10,
        wled_max_retries=3,
    )

engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
)


@pytest.fixture(autouse=True)
async def setup_database():
    async with engine.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)

    yield

    async with engine.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.drop_all)

@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    async with TestingSessionLocal() as session:
        yield session
        await session.commit()
        await session.close()

@pytest.fixture(autouse=True)
async def override_get_db(db_session, mock_wled_adapter):
    from main import app
    from database import get_db
    from api.v1.endpoints.devices import get_device_service as devices_get_device_service
    from api.v1.endpoints.groups import (
        get_device_service as groups_get_device_service,
        get_group_service as groups_get_group_service,
    )
    from services.device_service import DeviceService
    from services.group_service import GroupService

    async def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override

    async def _device_service():
        return DeviceService(db_session, mock_wled_adapter)

    async def _group_service():
        return GroupService(db_session, DeviceService(db_session, mock_wled_adapter))

    app.dependency_overrides[devices_get_device_service] = _device_service
    app.dependency_overrides[groups_get_device_service] = _device_service
    app.dependency_overrides[groups_get_group_service] = _group_service

    yield
    app.dependency_overrides.clear()

@pytest.fixture
def sync_db_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    sync_engine = create_engine(
        TEST_DATABASE_URL.replace("sqlite+aiosqlite", "sqlite"),
        connect_args={"check_same_thread": False},
    )

    SessionLocal = sessionmaker(bind=sync_engine, autocommit=False, autoflush=False)

    Base.metadata.create_all(bind=sync_engine)

    session = SessionLocal()

    yield session

    session.close()
    Base.metadata.drop_all(bind=sync_engine)
    sync_engine.dispose()

@pytest.fixture
def mock_wled_adapter():
    from unittest.mock import AsyncMock, MagicMock

    adapter = MagicMock()

    adapter.connect = AsyncMock(return_value=MagicMock())
    adapter.disconnect = AsyncMock(return_value=True)
    adapter.disconnect_all = AsyncMock()
    adapter.get_state = AsyncMock(return_value={
        "on": True,
        "brightness": 128,
        "transition": 0,
        "effect": None,
        "speed": None,
        "intensity": None,
        "palette": None,
        "color": [255, 0, 0],
    })
    adapter.set_state = AsyncMock(return_value=True)
    adapter.toggle = AsyncMock(return_value=True)
    adapter.get_info = AsyncMock(return_value={
        "version": "0.14.0",
        "led_count": 60,
        "max_power": 5000,
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "hostname": "WLED-123456",
        "build": "2201010",
        "core_version": "0.14.0",
    })
    adapter.get_effects = AsyncMock(return_value=[
        {"id": 0, "name": "Solid"},
        {"id": 1, "name": "Blink"},
        {"id": 2, "name": "Breath"},
    ])
    adapter.get_palettes = AsyncMock(return_value=[
        {"id": 0, "name": "Default"},
        {"id": 1, "name": "Random"},
    ])
    adapter.get_segment_info = AsyncMock(return_value={
        "segments": [],
        "main_segment": 0,
    })
    adapter.set_segment = AsyncMock(return_value=True)
    adapter.reset = AsyncMock(return_value=True)
    adapter.set_preset = AsyncMock(return_value=True)
    adapter.save_preset = AsyncMock(return_value=True)

    return adapter

@pytest.fixture
def mock_discovery_adapter():
    from unittest.mock import AsyncMock, MagicMock
    from adapters.discovery_adapter import DiscoveredWLEDDevice

    adapter = MagicMock()

    adapter.start = AsyncMock(return_value=True)
    adapter.stop = AsyncMock()
    adapter.restart = AsyncMock(return_value=True)
    adapter.scan = AsyncMock(return_value=[
        DiscoveredWLEDDevice(
            name="WLED-123456",
            service_name="WLED-123456._wled._tcp.local.",
            addresses=["192.168.1.100"],
            port=80,
            hostname="WLED-123456.local",
        ),
    ])
    adapter.scan_async = AsyncMock()
    adapter.get_discovered_devices = AsyncMock(return_value=[])
    adapter.get_device_by_address = AsyncMock(return_value=None)
    adapter.wait_for_device = AsyncMock(return_value=None)
    adapter.add_listener = MagicMock()
    adapter.remove_listener = MagicMock()
    adapter.manual_scan = AsyncMock(return_value=[])
    adapter.is_running = MagicMock(return_value=True)
    adapter.get_device_count = MagicMock(return_value=0)
    adapter.devices = {}

    return adapter

@pytest.fixture
def sample_device_data():
    return {
        "name": "Test Device",
        "ip_address": "192.168.1.100",
        "port": 80,
        "hostname": "WLED-123456.local",
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "description": "Test device for unit tests",
    }

@pytest.fixture
def sample_group_data():
    return {
        "name": "Test Group",
        "description": "Test group for unit tests",
    }

@pytest.fixture
def create_test_device(db_session):
    from models.db_models import DBDevice
    from models.schemas import DeviceInDB

    async def _create_test_device(**overrides):
        _uid = uuid4()
        device_data = {
            "id": str(_uid),
            "name": "Test Device",
            "ip_address": "10.{}.{}.{}".format(
                _uid.bytes[3] % 256, _uid.bytes[4] % 256, _uid.bytes[5] % 256
            ),
            "port": 80,
            "hostname": "WLED-123456.local",
            "mac_address": "AA:BB:CC:{:02X}:{:02X}:{:02X}".format(
                _uid.bytes[0], _uid.bytes[1], _uid.bytes[2]
            ),
            "description": "Test device",
            "wled_version": "0.14.0",
            "led_count": 60,
            "max_power": 5000,
            "is_online": True,
            "last_seen": datetime.utcnow(),
            "last_error": None,
            "group_id": None,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        device_data.update(overrides)

        if device_data.get("group_id") is not None:
            device_data["group_id"] = str(device_data["group_id"])

        db_device = DBDevice(**device_data)
        db_session.add(db_device)
        await db_session.commit()
        await db_session.refresh(db_device)

        return DeviceInDB.model_validate(db_device, from_attributes=True)

    return _create_test_device

@pytest.fixture
def create_test_group(db_session):
    from models.db_models import DBGroup
    from models.schemas import GroupInDB

    async def _create_test_group(**overrides):
        group_data = {
            "id": str(uuid4()),
            "name": "Test Group",
            "description": "Test group",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        group_data.update(overrides)

        db_group = DBGroup(**group_data)
        db_session.add(db_group)
        await db_session.commit()
        await db_session.refresh(db_group)

        return GroupInDB.model_validate(db_group, from_attributes=True)

    return _create_test_group

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from main import app

    return TestClient(app)

@pytest.fixture
async def async_client():
    from httpx import AsyncClient, ASGITransport
    from main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client
