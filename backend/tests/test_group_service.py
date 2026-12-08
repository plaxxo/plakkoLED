import pytest
from datetime import datetime
from uuid import uuid4

from models.schemas import (
    GroupCreate,
    GroupUpdate,
    GroupInDB,
)
from services.group_service import GroupService
from models.db_models import DBDevice, DBGroup


@pytest.mark.asyncio
class TestGroupService:
    """Test cases for GroupService."""

    async def test_create_group(self, db_session, sample_group_data):
        service = GroupService(db_session)

        group = await service.create(GroupCreate(**sample_group_data))

        assert group is not None
        assert group.id is not None
        assert group.name == sample_group_data["name"]
        assert group.description == sample_group_data["description"]

        db_group = await service.get_by_id(group.id)
        assert db_group is not None
        assert db_group.id == group.id

    async def test_create_group_duplicate_name(self, db_session, sample_group_data):
        service = GroupService(db_session)

        await service.create(GroupCreate(**sample_group_data))

        with pytest.raises(ValueError) as exc_info:
            await service.create(GroupCreate(**sample_group_data))

        assert "existiert bereits" in str(exc_info.value)

    async def test_get_by_id(self, db_session, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()

        result = await service.get_by_id(group.id)

        assert result is not None
        assert result.id == group.id
        assert result.name == group.name

    async def test_get_by_id_not_found(self, db_session):
        service = GroupService(db_session)

        result = await service.get_by_id(str(uuid4()))
        assert result is None

    async def test_get_by_name(self, db_session, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()

        result = await service.get_by_name(group.name)

        assert result is not None
        assert result.id == group.id

    async def test_get_all(self, db_session, create_test_group):
        service = GroupService(db_session)

        await create_test_group(name="Group 1")
        await create_test_group(name="Group 2")
        await create_test_group(name="Group 3")

        groups = await service.get_all()

        assert len(groups) == 3

    async def test_update_group(self, db_session, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()

        update_data = GroupUpdate(
            name="Updated Group",
            description="Updated description",
        )
        updated = await service.update(group.id, update_data)

        assert updated is not None
        assert updated.id == group.id
        assert updated.name == "Updated Group"
        assert updated.description == "Updated description"

    async def test_delete_group(self, db_session, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()

        result = await service.delete(group.id)

        assert result is True

        deleted = await service.get_by_id(group.id)
        assert deleted is None

    async def test_add_device_to_group(self, db_session, create_test_device, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()
        device = await create_test_device()

        result = await service.add_device_to_group(group.id, device.id)

        assert result is True

        group_with_devices = await service.get_with_devices(group.id)
        assert len(group_with_devices.devices) == 1
        assert group_with_devices.devices[0].id == device.id

    async def test_remove_device_from_group(self, db_session, create_test_device, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()
        device = await create_test_device(group_id=group.id)

        result = await service.remove_device_from_group(group.id, device.id)

        assert result is True

        group_with_devices = await service.get_with_devices(group.id)
        assert len(group_with_devices.devices) == 0

    async def test_move_device_to_group(self, db_session, create_test_device, create_test_group):
        service = GroupService(db_session)

        group1 = await create_test_group(name="Group 1")
        group2 = await create_test_group(name="Group 2")
        device = await create_test_device(group_id=group1.id)

        result = await service.move_device_to_group(device.id, to_group_id=group2.id)

        assert result is True

        devices = await service.get_devices_in_group(group2.id)
        assert len(devices) == 1
        assert devices[0].id == device.id

        devices = await service.get_devices_in_group(group1.id)
        assert len(devices) == 0

    async def test_get_devices_in_group(self, db_session, create_test_device, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()
        device1 = await create_test_device(group_id=group.id, name="Device 1")
        device2 = await create_test_device(group_id=group.id, name="Device 2")
        await create_test_device(name="Device 3")

        devices = await service.get_devices_in_group(group.id)

        assert len(devices) == 2
        assert all(d.group_id == group.id for d in devices)

    async def test_set_group_state(self, db_session, create_test_device, create_test_group, mock_wled_adapter):
        from services.device_service import DeviceService

        device_service = DeviceService(db_session, mock_wled_adapter)
        group_service = GroupService(db_session, device_service)

        group = await create_test_group()
        device1 = await create_test_device(group_id=group.id)
        device2 = await create_test_device(group_id=group.id)

        results = await group_service.set_group_state(group.id, on=True)

        assert len(results) == 2
        assert all(results.values())

    async def test_toggle_group(self, db_session, create_test_device, create_test_group, mock_wled_adapter):
        from services.device_service import DeviceService

        device_service = DeviceService(db_session, mock_wled_adapter)
        group_service = GroupService(db_session, device_service)

        group = await create_test_group()
        await create_test_device(group_id=group.id)
        await create_test_device(group_id=group.id)

        results = await group_service.toggle_group(group.id)

        assert len(results) == 2
        assert all(v is not None for v in results.values())

    async def test_get_with_devices(self, db_session, create_test_device, create_test_group):
        service = GroupService(db_session)

        group = await create_test_group()
        device1 = await create_test_device(group_id=group.id)
        device2 = await create_test_device(group_id=group.id)

        result = await service.get_with_devices(group.id)

        assert result is not None
        assert result.id == group.id
        assert len(result.devices) == 2

    async def test_search_groups(self, db_session, create_test_group):
        service = GroupService(db_session)

        await create_test_group(name="Wohnzimmer", description="Licht im Wohnzimmer")
        await create_test_group(name="Küche", description="Küchenbeleuchtung")
        await create_test_group(name="Badezimmer", description="Bad Beleuchtung")

        groups, total = await service.search_groups(query="Wohnzimmer")
        assert total == 1
        assert groups[0].name == "Wohnzimmer"

        groups, total = await service.search_groups(query="Beleuchtung")
        assert total == 2
