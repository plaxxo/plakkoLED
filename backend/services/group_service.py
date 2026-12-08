import logging
from typing import Optional, List, Dict, Any
from typing import Optional, List, Tuple
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.schemas import (
    GroupCreate,
    GroupUpdate,
    GroupInDB,
    GroupWithDevices,
    DeviceInDB,
)
from models.db_models import DBGroup, DBDevice
from services.device_service import DeviceService

logger = logging.getLogger(__name__)


class GroupService:
    """
    Service for managing device groups.

    Provides:
    - CRUD operations for groups
    - Device-group association management
    - Group state management (apply to all devices)

    Attributes:
        db: Async database session
        device_service: Device service for device operations
    """

    def __init__(
        self,
        db_session: AsyncSession,
        device_service: Optional[DeviceService] = None,
    ):
        self.db = db_session
        self.device_service = device_service

    async def create(self, group_data: GroupCreate) -> GroupInDB:
        existing = await self.get_by_name(group_data.name)
        if existing:
            raise ValueError(f"Gruppe mit dem Namen '{group_data.name}' existiert bereits")

        db_group = DBGroup(
            name=group_data.name,
            description=group_data.description,
        )

        self.db.add(db_group)
        await self.db.commit()
        await self.db.refresh(db_group)

        logger.info(f"Created group: {db_group.name}")
        return GroupInDB.model_validate(db_group, from_attributes=True)

    async def get_by_id(self, group_id: UUID | str) -> Optional[GroupInDB]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        result = await self.db.execute(
            select(DBGroup).where(DBGroup.id == group_id)
        )
        db_group = result.scalar_one_or_none()

        if db_group:
            return GroupInDB.model_validate(db_group, from_attributes=True)
        return None

    async def get_by_name(self, name: str) -> Optional[GroupInDB]:
        result = await self.db.execute(
            select(DBGroup).where(DBGroup.name == name)
        )
        db_group = result.scalar_one_or_none()

        if db_group:
            return GroupInDB.model_validate(db_group, from_attributes=True)
        return None

    async def get_all(self) -> List[GroupInDB]:
        result = await self.db.execute(
            select(DBGroup).order_by(DBGroup.name)
        )
        db_groups = result.scalars().all()
        return [GroupInDB.model_validate(g, from_attributes=True) for g in db_groups]

    async def get_with_devices(self, group_id: UUID | str) -> Optional[GroupWithDevices]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        result = await self.db.execute(
            select(DBGroup)
            .options(joinedload(DBGroup.devices))
            .where(DBGroup.id == group_id)
        )
        db_group = result.unique().scalar_one_or_none()

        if not db_group:
            return None

        devices = [
            DeviceInDB.model_validate(d, from_attributes=True) 
            for d in db_group.devices
        ]

        return GroupWithDevices(
            id=db_group.id,
            name=db_group.name,
            description=db_group.description,
            created_at=db_group.created_at,
            updated_at=db_group.updated_at,
            devices=devices,
        )

    async def update(self, group_id: UUID | str, group_data: GroupUpdate) -> Optional[GroupInDB]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        result = await self.db.execute(
            select(DBGroup).where(DBGroup.id == group_id)
        )
        db_group = result.scalar_one_or_none()

        if not db_group:
            return None

        for key, value in group_data.model_dump(exclude_unset=True).items():
            setattr(db_group, key, value)

        db_group.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(db_group)

        logger.info(f"Updated group: {db_group.name}")
        return GroupInDB.model_validate(db_group, from_attributes=True)

    async def delete(self, group_id: UUID | str) -> bool:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        result = await self.db.execute(
            select(DBGroup).where(DBGroup.id == group_id)
        )
        db_group = result.scalar_one_or_none()

        if not db_group:
            return False

        await self.db.execute(
            update(DBDevice)
            .where(DBDevice.group_id == group_id)
            .values(group_id=None)
        )

        await self.db.delete(db_group)
        await self.db.commit()

        logger.info(f"Deleted group: {db_group.name}")
        return True

    async def add_device_to_group(self, group_id: UUID | str, device_id: UUID | str) -> bool:
        if isinstance(group_id, UUID):
            group_id = str(group_id)
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        group = await self.get_by_id(group_id)
        if not group:
            logger.warning(f"Group not found: {group_id}")
            return False

        if self.device_service:
            device = await self.device_service.get_by_id(device_id)
            if not device:
                logger.warning(f"Device not found: {device_id}")
                return False

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return False

        db_device.group_id = group_id
        db_device.updated_at = datetime.utcnow()
        await self.db.commit()

        logger.info(f"Added device {device_id} to group {group_id}")
        return True

    async def remove_device_from_group(self, group_id: UUID | str, device_id: UUID | str) -> bool:
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return False

        db_device.group_id = None
        db_device.updated_at = datetime.utcnow()
        await self.db.commit()

        logger.info(f"Removed device {device_id} from group {db_device.group_id}")
        return True

    async def move_device_to_group(
        self,
        device_id: UUID | str,
        from_group_id: Optional[UUID | str] = None,
        to_group_id: Optional[UUID | str] = None,
    ) -> bool:
        if isinstance(device_id, UUID):
            device_id = str(device_id)
        if isinstance(to_group_id, UUID):
            to_group_id = str(to_group_id)

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return False

        db_device.group_id = to_group_id
        db_device.updated_at = datetime.utcnow()
        await self.db.commit()

        logger.info(
            f"Moved device {device_id} to group {to_group_id}"
        )
        return True

    async def get_devices_in_group(self, group_id: UUID | str) -> List[DeviceInDB]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        if self.device_service:
            return await self.device_service.get_by_group(group_id)

        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.group_id == group_id)
            .order_by(DBDevice.name)
        )
        db_devices = result.scalars().all()
        return [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]

    async def set_group_state(
        self,
        group_id: UUID | str,
        on: Optional[bool] = None,
        brightness: Optional[int] = None,
        effect: Optional[str] = None,
        speed: Optional[int] = None,
        intensity: Optional[int] = None,
        palette: Optional[str] = None,
        color: Optional[List[int]] = None,
        transition: Optional[int] = None,
        **kwargs
    ) -> Dict[str, bool]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        group = await self.get_by_id(group_id)
        if not group:
            return {}

        devices = await self.get_devices_in_group(group_id)

        results = {}
        for device in devices:
            success = False
            if self.device_service:
                success = await self.device_service.set_state(
                    device.id,
                    on=on,
                    brightness=brightness,
                    effect=effect,
                    speed=speed,
                    intensity=intensity,
                    palette=palette,
                    color=color,
                    transition=transition,
                    **kwargs
                )
            results[str(device.id)] = success

        logger.info(
            f"Applied state to {len(devices)} devices in group {group_id}"
        )
        return results

    async def toggle_group(self, group_id: UUID | str) -> Dict[str, Optional[bool]]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        group = await self.get_by_id(group_id)
        if not group:
            return {}

        devices = await self.get_devices_in_group(group_id)

        results = {}
        for device in devices:
            new_state = None
            if self.device_service:
                new_state = await self.device_service.toggle(device.id)
            results[str(device.id)] = new_state

        logger.info(f"Toggled {len(devices)} devices in group {group_id}")
        return results

    async def search_groups(
        self,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[GroupInDB], int]:
        from sqlalchemy import or_

        stmt = select(DBGroup)
        conditions = []

        if query:
            conditions.append(
                or_(
                    DBGroup.name.ilike(f"%{query}%"),
                    DBGroup.description.ilike(f"%{query}%"),
                )
            )

        if conditions:
            stmt = stmt.where(and_(*conditions))

        count_result = await self.db.execute(
            select(func.count()).select_from(stmt.subquery())
        )
        total = count_result.scalar()

        stmt = stmt.order_by(DBGroup.name).limit(limit).offset(offset)

        result = await self.db.execute(stmt)
        db_groups = result.scalars().all()

        groups = [GroupInDB.model_validate(g, from_attributes=True) for g in db_groups]
        return groups, total

from sqlalchemy import update, func
