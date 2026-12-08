import pytest
from datetime import datetime
from uuid import uuid4

from models.schemas import (
    DeviceCreate,
    DeviceUpdate,
    DeviceInDB,
    DeviceState,
)
from services.device_service import DeviceService
from models.db_models import DBDevice, DBGroup


@pytest.mark.asyncio
class TestDeviceService:
    """Test cases for DeviceService."""

    async def test_create_device(self, db_session, mock_wled_adapter, sample_device_data):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await service.create(DeviceCreate(**sample_device_data))

        assert device is not None
        assert device.id is not None
        assert device.name == sample_device_data["name"]
        assert device.ip_address == sample_device_data["ip_address"]
        assert device.port == sample_device_data["port"]
        assert device.is_online == True

        db_device = await service.get_by_id(device.id)
        assert db_device is not None
        assert db_device.id == device.id

    async def test_create_device_duplicate_ip(self, db_session, mock_wled_adapter, sample_device_data):
        service = DeviceService(db_session, mock_wled_adapter)

        await service.create(DeviceCreate(**sample_device_data))

        with pytest.raises(ValueError) as exc_info:
            await service.create(DeviceCreate(**sample_device_data))

        assert "existiert bereits" in str(exc_info.value)

    async def test_get_by_id(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        result = await service.get_by_id(device.id)

        assert result is not None
        assert result.id == device.id
        assert result.name == device.name

    async def test_get_by_id_not_found(self, db_session, mock_wled_adapter):
        service = DeviceService(db_session, mock_wled_adapter)

        result = await service.get_by_id(str(uuid4()))
        assert result is None

    async def test_get_by_ip(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        result = await service.get_by_ip(device.ip_address)

        assert result is not None
        assert result.id == device.id

    async def test_get_all(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        await create_test_device(name="Device 1", ip_address="192.168.1.1")
        await create_test_device(name="Device 2", ip_address="192.168.1.2")
        await create_test_device(name="Device 3", ip_address="192.168.1.3")

        devices = await service.get_all()

        assert len(devices) == 3

    async def test_update_device(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        update_data = DeviceUpdate(
            name="Updated Device",
            description="Updated description",
        )
        updated = await service.update(device.id, update_data)

        assert updated is not None
        assert updated.id == device.id
        assert updated.name == "Updated Device"
        assert updated.description == "Updated description"

    async def test_delete_device(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        result = await service.delete(device.id)

        assert result is True

        deleted = await service.get_by_id(device.id)
        assert deleted is None

    async def test_search_devices(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        await create_test_device(name="Wohnzimmer Licht", ip_address="192.168.1.1")
        await create_test_device(name="Küche LED", ip_address="192.168.1.2")
        await create_test_device(name="Badezimmer", ip_address="192.168.1.3")

        devices, total = await service.search(query="Licht")
        assert total == 1
        assert devices[0].name == "Wohnzimmer Licht"

        devices, total = await service.search(query="192.168.1.1")
        assert total == 1
        assert devices[0].ip_address == "192.168.1.1"

    async def test_get_online_devices(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        await create_test_device(name="Online Device", ip_address="192.168.1.1", is_online=True)
        await create_test_device(name="Offline Device", ip_address="192.168.1.2", is_online=False)

        devices = await service.get_online_devices()

        assert len(devices) == 1
        assert devices[0].name == "Online Device"

    async def test_get_state(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        state = await service.get_state(device.id)

        assert state is not None
        assert isinstance(state, DeviceState)

    async def test_set_state(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        result = await service.set_state(device.id, on=True, brightness=255)

        assert result is True

    async def test_toggle_device(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        result = await service.toggle(device.id)

        assert result is not None
        assert isinstance(result, bool)

    async def test_update_online_status(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device(is_online=False)

        result = await service.update_online_status(device.id, is_online=True)

        assert result is True

        updated = await service.get_by_id(device.id)
        assert updated.is_online is True

    async def test_get_effects(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        effects = await service.get_effects(device.id)

        assert effects is not None
        assert isinstance(effects, list)

    async def test_get_palettes(self, db_session, mock_wled_adapter, create_test_device):
        service = DeviceService(db_session, mock_wled_adapter)

        device = await create_test_device()

        palettes = await service.get_palettes(device.id)

        assert palettes is not None
        assert isinstance(palettes, list)

    async def test_device_with_group(self, db_session, mock_wled_adapter, create_test_device, create_test_group):
        service = DeviceService(db_session, mock_wled_adapter)

        group = await create_test_group()

        device = await create_test_device(group_id=group.id)

        result = await service.get_by_id(device.id)

        assert result is not None
        assert result.group_id == group.id
        assert result.group is not None
        assert result.group.id == group.id

    async def test_get_by_group(self, db_session, mock_wled_adapter, create_test_device, create_test_group):
        service = DeviceService(db_session, mock_wled_adapter)

        group = await create_test_group()

        await create_test_device(group_id=group.id, name="Device 1")
        await create_test_device(group_id=group.id, name="Device 2")
        await create_test_device(name="Device 3")

        devices = await service.get_by_group(group.id)

        assert len(devices) == 2
        assert all(d.group_id == group.id for d in devices)
