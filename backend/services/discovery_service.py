import asyncio
import logging
from typing import Optional, List, Dict, Any, Callable
from datetime import datetime

from adapters.discovery_adapter import DiscoveryAdapter, DiscoveredWLEDDevice
from adapters.wled_adapter import WLEDAdapter
from services.device_service import DeviceService
from models.schemas import DeviceCreate, DeviceInDB

logger = logging.getLogger(__name__)


class DiscoveryService:
    """
    Service for discovering WLED devices on the local network.

    Provides:
    - Periodic discovery scans
    - Automatic device registration
    - Online/offline status updates
    - Manual scan trigger

    Attributes:
        discovery_adapter: Adapter for mDNS discovery
        device_service: Service for device management
        wled_adapter: Adapter for WLED communication
        _scan_interval: Interval between scans in seconds
        _running: Whether the service is currently running
        _scan_task: Background scan task
    """

    def __init__(
        self,
        discovery_adapter: DiscoveryAdapter,
        device_service: DeviceService,
        wled_adapter: Optional[WLEDAdapter] = None,
        scan_interval: float = 60.0,
    ):
        self.discovery_adapter = discovery_adapter
        self.device_service = device_service
        self.wled_adapter = wled_adapter
        self._scan_interval = scan_interval
        self._running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._listeners: List[Callable[[DiscoveredWLEDDevice], None]] = []

    async def start(self) -> bool:
        if self._running:
            logger.warning("Discovery service already running")
            return True

        if not await self.discovery_adapter.start():
            logger.error("Failed to start discovery adapter")
            return False

        self._scan_task = asyncio.create_task(self._scan_loop())
        self._running = True

        logger.info(f"Started discovery service (scan interval: {self._scan_interval}s)")
        return True

    async def stop(self) -> None:
        if not self._running:
            return

        self._running = False

        if self._scan_task and not self._scan_task.done():
            self._scan_task.cancel()
            try:
                await self._scan_task
            except asyncio.CancelledError:
                pass

        await self.discovery_adapter.stop()

        logger.info("Stopped discovery service")

    async def restart(self) -> bool:
        await self.stop()
        return await self.start()

    async def _scan_loop(self) -> None:
        while self._running:
            try:
                await self._perform_scan()
            except Exception as e:
                logger.error(f"Error during periodic scan: {e}")

            try:
                await asyncio.wait_for(
                    asyncio.sleep(self._scan_interval),
                    timeout=self._scan_interval + 1
                )
            except asyncio.TimeoutError:
                pass
            except asyncio.CancelledError:
                break

    async def _perform_scan(self) -> None:
        if self.device_service is None:
            logger.warning("Skipping discovery scan: no device service configured")
            return

        logger.info("Starting WLED device discovery scan...")

        devices = await self.discovery_adapter.scan(duration=3.0)

        logger.info(f"Discovered {len(devices)} WLED devices")

        for discovered_device in devices:
            await self._process_discovered_device(discovered_device)

        await self._mark_offline_devices(devices)

    async def _process_discovered_device(self, discovered_device: DiscoveredWLEDDevice) -> None:
        for address in discovered_device.addresses:
            existing = await self.device_service.get_by_ip(address)

            if existing:
                await self._update_existing_device(existing, discovered_device)
                continue

            moved = await self._find_moved_device(discovered_device)
            if moved:
                await self._update_existing_device(moved, discovered_device, new_ip=address)
            else:
                await self._create_new_device(discovered_device, address)

    async def _find_moved_device(
        self, discovered_device: DiscoveredWLEDDevice
    ) -> Optional[DeviceInDB]:
        target = (discovered_device.name or "").strip().lower()
        if not target:
            return None

        all_devices = await self.device_service.get_all()
        for device in all_devices:
            if not device.is_online and (device.name or "").strip().lower() == target:
                return device
        return None

    async def _update_existing_device(
        self,
        existing: DeviceInDB,
        discovered_device: DiscoveredWLEDDevice,
        new_ip: Optional[str] = None,
    ) -> None:
        await self.device_service.update_online_status(existing.id, is_online=True)

        update_fields = {}
        if new_ip and new_ip != existing.ip_address:
            update_fields["ip_address"] = new_ip
        if discovered_device.hostname and existing.hostname != discovered_device.hostname:
            update_fields["hostname"] = discovered_device.hostname
        if existing.port != discovered_device.port:
            update_fields["port"] = discovered_device.port

        if update_fields:
            from models.schemas import DeviceUpdate
            await self.device_service.update(
                existing.id,
                DeviceUpdate(**update_fields),
            )
            if "ip_address" in update_fields:
                logger.info(
                    f"Device '{existing.name}' moved from {existing.ip_address} "
                    f"to {update_fields['ip_address']} (updated instead of creating a duplicate)"
                )
                if self.wled_adapter:
                    try:
                        await self.device_service.refresh_device_info(existing.id)
                    except Exception as e:
                        logger.warning(f"Could not refresh info for moved device {existing.name}: {e}")

        logger.debug(f"Updated existing device: {existing.name} ({existing.ip_address})")

    async def _create_new_device(
        self,
        discovered_device: DiscoveredWLEDDevice,
        address: str,
    ) -> None:
        name = (
            discovered_device.name
            or (discovered_device.hostname or "").rstrip(".")
            or address
        )

        device_data = DeviceCreate(
            name=name,
            ip_address=address,
            port=discovered_device.port,
            hostname=discovered_device.hostname,
        )

        try:
            new_device = await self.device_service.create(device_data)
            logger.info(f"Created new device from discovery: {new_device.name} ({new_device.ip_address})")

            if self.wled_adapter:
                await self.device_service.refresh_device_info(new_device.id)

        except Exception as e:
            logger.error(f"Failed to create device from discovery: {e}")

    async def _mark_offline_devices(self, discovered_devices: List[DiscoveredWLEDDevice]) -> None:
        all_devices = await self.device_service.get_all()
        discovered_ips = set()

        for device in discovered_devices:
            discovered_ips.update(device.addresses)

        for device in all_devices:
            if device.ip_address not in discovered_ips:
                existing = await self.device_service.get_by_id(device.id)
                if existing and existing.is_online:
                    await self.device_service.update_online_status(device.id, is_online=False)
                    logger.debug(f"Marked device as offline: {device.name} ({device.ip_address})")

    async def manual_scan(self) -> List[Dict[str, Any]]:
        logger.info("Starting manual WLED discovery scan...")

        devices = await self.discovery_adapter.manual_scan(duration=3.0)

        for discovered_device_data in devices:
            discovered_device = DiscoveredWLEDDevice(
                name=discovered_device_data.get("name", ""),
                service_name=discovered_device_data.get("service_name", ""),
                addresses=discovered_device_data.get("addresses", []),
                port=discovered_device_data.get("port", 80),
                hostname=discovered_device_data.get("hostname"),
                server=discovered_device_data.get("server"),
                properties=discovered_device_data.get("properties", {}),
            )
            await self._process_discovered_device(discovered_device)

        logger.info(f"Manual scan found {len(devices)} devices")
        return devices

    async def force_rescan(self) -> List[Dict[str, Any]]:
        logger.info("Forcing full WLED device rescan...")

        all_devices = await self.device_service.get_all()
        for device in all_devices:
            await self.device_service.update_online_status(device.id, is_online=False)

        devices = await self.discovery_adapter.manual_scan(duration=5.0)

        for discovered_device_data in devices:
            discovered_device = DiscoveredWLEDDevice(
                name=discovered_device_data.get("name", ""),
                service_name=discovered_device_data.get("service_name", ""),
                addresses=discovered_device_data.get("addresses", []),
                port=discovered_device_data.get("port", 80),
                hostname=discovered_device_data.get("hostname"),
                server=discovered_device_data.get("server"),
                properties=discovered_device_data.get("properties", {}),
            )
            await self._process_discovered_device(discovered_device)

        logger.info(f"Full rescan completed: {len(devices)} devices found")
        return devices

    async def refresh_device(self, device_id: str) -> bool:
        if self.wled_adapter:
            return await self.device_service.refresh_device_info(device_id)
        return False

    async def refresh_all_devices(self) -> Dict[str, bool]:
        if not self.wled_adapter:
            return {}

        devices = await self.device_service.get_all()
        results = {}

        for device in devices:
            success = await self.device_service.refresh_device_info(device.id)
            results[str(device.id)] = success

        return results

    def add_listener(self, listener: Callable[[DiscoveredWLEDDevice], None]) -> None:
        self.discovery_adapter.add_listener(listener)

    def remove_listener(self, listener: Callable[[DiscoveredWLEDDevice], None]) -> None:
        self.discovery_adapter.remove_listener(listener)

    def is_running(self) -> bool:
        return self._running

    async def get_discovery_stats(self) -> Dict[str, Any]:
        total_devices = len(await self.device_service.get_all())
        online_devices = len(await self.device_service.get_online_devices())
        discovered_count = self.discovery_adapter.get_device_count()

        return {
            "total_devices": total_devices,
            "online_devices": online_devices,
            "discovered_devices": discovered_count,
            "is_running": self._running,
            "scan_interval": self._scan_interval,
        }

    def set_scan_interval(self, interval: float) -> None:
        self._scan_interval = interval
        logger.info(f"Updated scan interval to {interval}s")

    async def check_device_connection(self, device_id: str) -> bool:
        device = await self.device_service.get_by_id(device_id)
        if not device:
            return False

        if self.wled_adapter:
            state = await self.wled_adapter.get_state(device.ip_address, device.port)
            return state is not None

        return False
