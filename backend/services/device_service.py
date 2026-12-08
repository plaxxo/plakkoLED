import asyncio
import logging
from typing import Optional, List, Tuple, Dict, Any
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, or_, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.schemas import (
    DeviceCreate,
    DeviceUpdate,
    DeviceInDB,
    DeviceState,
    DeviceSearchParams,
    DeviceSearchResult,
)
from models.db_models import DBDevice, DBGroup
from adapters.wled_adapter import WLEDAdapter

logger = logging.getLogger(__name__)


class DeviceService:
    """
    Service for managing WLED devices.

    Provides:
    - CRUD operations for devices
    - State management
    - Device discovery and caching
    - Search and filtering

    Attributes:
        db: Async database session
        wled_adapter: WLED adapter for device communication
    """

    def __init__(
        self,
        db_session: AsyncSession,
        wled_adapter: WLEDAdapter,
    ):
        self.db = db_session
        self.wled_adapter = wled_adapter

    async def create(self, device_data: DeviceCreate) -> DeviceInDB:
        existing = await self.get_by_ip(device_data.ip_address)
        if existing:
            raise ValueError(
                f"Gerät mit der IP-Adresse {device_data.ip_address} existiert bereits"
            )

        db_device = DBDevice(
            name=device_data.name,
            ip_address=device_data.ip_address,
            port=device_data.port,
            hostname=device_data.hostname,
            mac_address=device_data.mac_address,
            description=device_data.description,
            group_id=str(device_data.group_id) if device_data.group_id else None,
        )

        self.db.add(db_device)
        await self.db.commit()
        await self.db.refresh(db_device)

        await self._update_device_info(db_device)
        await self.db.refresh(db_device)

        logger.info(f"Created device: {db_device.name} ({db_device.ip_address})")
        return DeviceInDB.model_validate(db_device, from_attributes=True)

    async def get_by_id(self, device_id: UUID | str) -> Optional[DeviceInDB]:
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if db_device:
            return DeviceInDB.model_validate(db_device, from_attributes=True)
        return None

    async def get_by_ip(self, ip_address: str) -> Optional[DeviceInDB]:
        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.ip_address == ip_address)
        )
        db_device = result.scalar_one_or_none()

        if db_device:
            return DeviceInDB.model_validate(db_device, from_attributes=True)
        return None

    async def get_by_mac(self, mac_address: str) -> Optional[DeviceInDB]:
        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.mac_address == mac_address)
        )
        db_device = result.scalar_one_or_none()

        if db_device:
            return DeviceInDB.model_validate(db_device, from_attributes=True)
        return None

    async def get_all(self) -> List[DeviceInDB]:
        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .order_by(DBDevice.name)
        )
        db_devices = result.scalars().all()
        return [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]

    async def get_recent(self, limit: int = 5) -> List[DeviceInDB]:
        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .order_by(DBDevice.updated_at.desc())
            .limit(limit)
        )
        db_devices = result.scalars().all()
        return [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]

    async def get_online_devices(self) -> List[DeviceInDB]:
        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.is_online == True)
            .order_by(DBDevice.name)
        )
        db_devices = result.scalars().all()
        return [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]

    async def get_by_group(self, group_id: UUID | str) -> List[DeviceInDB]:
        if isinstance(group_id, UUID):
            group_id = str(group_id)

        result = await self.db.execute(
            select(DBDevice)
            .options(joinedload(DBDevice.group))
            .where(DBDevice.group_id == group_id)
            .order_by(DBDevice.name)
        )
        db_devices = result.scalars().all()
        return [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]

    async def update(self, device_id: UUID | str, device_data: DeviceUpdate) -> Optional[DeviceInDB]:
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return None

        for key, value in device_data.model_dump(exclude_unset=True).items():
            if key == "group_id" and value is not None:
                setattr(db_device, key, str(value))
            else:
                setattr(db_device, key, value)

        db_device.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(db_device)

        logger.info(f"Updated device: {db_device.name} ({db_device.ip_address})")
        return DeviceInDB.model_validate(db_device, from_attributes=True)

    async def delete(self, device_id: UUID | str) -> bool:
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return False

        await self.wled_adapter.disconnect(db_device.ip_address, db_device.port)

        await self.db.delete(db_device)
        await self.db.commit()

        logger.info(f"Deleted device: {db_device.name} ({db_device.ip_address})")
        return True

    async def search(
        self,
        query: str = "",
        group_id: Optional[UUID | str] = None,
        is_online: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[DeviceInDB], int]:
        from sqlalchemy import or_, and_

        stmt = select(DBDevice).options(joinedload(DBDevice.group))
        conditions = []

        if query:
            conditions.append(
                or_(
                    DBDevice.name.ilike(f"%{query}%"),
                    DBDevice.ip_address.ilike(f"%{query}%"),
                    DBDevice.hostname.ilike(f"%{query}%"),
                    DBDevice.description.ilike(f"%{query}%"),
                )
            )

        if group_id is not None:
            if isinstance(group_id, UUID):
                group_id = str(group_id)
            conditions.append(DBDevice.group_id == group_id)

        if is_online is not None:
            conditions.append(DBDevice.is_online == is_online)

        if conditions:
            stmt = stmt.where(and_(*conditions))

        count_result = await self.db.execute(
            select(func.count()).select_from(stmt.subquery())
        )
        total = count_result.scalar()

        stmt = stmt.order_by(DBDevice.name).limit(limit).offset(offset)

        result = await self.db.execute(stmt)
        db_devices = result.scalars().all()

        devices = [DeviceInDB.model_validate(d, from_attributes=True) for d in db_devices]
        return devices, total

    async def get_state(self, device_id: UUID | str) -> Optional[DeviceState]:
        device = await self.get_by_id(device_id)
        if not device:
            return None

        state = await self.wled_adapter.get_state(device.ip_address, device.port)
        if state is None:
            return None
        if isinstance(state, dict):
            return DeviceState(**state)
        return state

    async def set_state(
        self,
        device_id: UUID | str,
        on: Optional[bool] = None,
        brightness: Optional[int] = None,
        effect: Optional[str] = None,
        speed: Optional[int] = None,
        intensity: Optional[int] = None,
        palette: Optional[str] = None,
        color: Optional[List[int]] = None,
        transition: Optional[int] = None,
        **kwargs
    ) -> bool:
        device = await self.get_by_id(device_id)
        if not device:
            return False

        return await self.wled_adapter.set_state(
            device.ip_address,
            device.port,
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

    async def toggle(self, device_id: UUID | str) -> Optional[bool]:
        device = await self.get_by_id(device_id)
        if not device:
            return None

        return await self.wled_adapter.toggle(device.ip_address, device.port)

    async def _resolve_wifi_network(
        self,
        ip_address: str,
        port: int,
        info: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        try:
            networks = await self.wled_adapter.get_wifi_networks(ip_address, port)
        except Exception as e:
            logger.debug(f"WiFi scan failed for {ip_address}:{port}: {e}")
            return None
        if not networks:
            return None

        connected_bssid = ((info or {}).get("wifi_bssid") or "").lower()
        chosen = None
        if connected_bssid:
            for network in networks:
                if (network.get("bssid") or "").lower() == connected_bssid:
                    chosen = network
                    break
        if chosen is None:
            chosen = max(networks, key=lambda n: n.get("rssi") or -999)
        return chosen

    def _apply_wifi_fields(self, db_device: DBDevice, wifi: Optional[Dict[str, Any]]) -> None:
        if not wifi:
            return
        db_device.wifi_ssid = wifi.get("ssid")
        db_device.wifi_bssid = wifi.get("bssid")
        db_device.wifi_channel = wifi.get("channel")
        db_device.wifi_rssi = wifi.get("rssi")

    async def refresh_device_info(self, device_id: UUID | str) -> bool:
        device = await self.get_by_id(device_id)
        if not device:
            return False

        info = await self.wled_adapter.get_info(device.ip_address, device.port)
        if not info:
            return False

        device_db = await self.db.get(DBDevice, str(device_id))
        if not device_db:
            return False

        device_db.wled_version = info.get("version")
        device_db.led_count = info.get("led_count")
        device_db.max_power = info.get("max_power")

        if info.get("mac_address"):
            device_db.mac_address = info["mac_address"]
        if info.get("hostname"):
            device_db.hostname = info["hostname"]

        wifi = await self._resolve_wifi_network(device.ip_address, device.port, info)
        self._apply_wifi_fields(device_db, wifi)

        device_db.is_online = True
        device_db.last_seen = datetime.utcnow()
        device_db.last_error = None
        device_db.updated_at = datetime.utcnow()

        await self.db.commit()
        await self.db.refresh(device_db)

        logger.info(f"Refreshed info for device: {device_db.name} ({device_db.ip_address})")
        return True

    async def update_online_status(self, device_id: UUID | str, is_online: bool) -> bool:
        if isinstance(device_id, UUID):
            device_id = str(device_id)

        result = await self.db.execute(
            select(DBDevice).where(DBDevice.id == device_id)
        )
        db_device = result.scalar_one_or_none()

        if not db_device:
            return False

        db_device.is_online = is_online
        db_device.last_seen = datetime.utcnow() if is_online else None
        db_device.last_error = None if is_online else "Disconnected"
        db_device.updated_at = datetime.utcnow()

        await self.db.commit()

        logger.debug(
            f"Updated online status for {db_device.name}: {'online' if is_online else 'offline'}"
        )
        return True

    async def _update_device_info(self, db_device: DBDevice) -> bool:
        info = await self.wled_adapter.get_info(db_device.ip_address, db_device.port)
        if not info:
            return False

        db_device.wled_version = info.get("version")
        db_device.led_count = info.get("led_count")
        db_device.max_power = info.get("max_power")

        if info.get("mac_address"):
            db_device.mac_address = info["mac_address"]
        if info.get("hostname"):
            db_device.hostname = info["hostname"]

        wifi = await self._resolve_wifi_network(db_device.ip_address, db_device.port, info)
        self._apply_wifi_fields(db_device, wifi)

        db_device.is_online = True
        db_device.last_seen = datetime.utcnow()
        db_device.last_error = None

        await self.db.commit()
        return True

    async def get_effects(self, device_id: UUID | str) -> Optional[List[Dict[str, Any]]]:
        device = await self.get_by_id(device_id)
        if not device:
            return None

        return await self.wled_adapter.get_effects(device.ip_address, device.port)

    async def get_palettes(self, device_id: UUID | str) -> Optional[List[Dict[str, Any]]]:
        device = await self.get_by_id(device_id)
        if not device:
            return None

        return await self.wled_adapter.get_palettes(device.ip_address, device.port)

    async def set_preset(self, device_id: UUID | str, preset_id: int) -> bool:
        device = await self.get_by_id(device_id)
        if not device:
            return False

        return await self.wled_adapter.set_preset(
            device.ip_address, device.port, preset_id
        )

    async def save_preset(self, device_id: UUID | str, preset_id: int) -> bool:
        device = await self.get_by_id(device_id)
        if not device:
            return False

        return await self.wled_adapter.save_preset(
            device.ip_address, device.port, preset_id
        )
