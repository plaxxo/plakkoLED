import asyncio
import logging
import time
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from contextlib import asynccontextmanager

from zeroconf import (
    Zeroconf,
    ServiceBrowser,
    ServiceInfo,
    ServiceStateChange,
)

logger = logging.getLogger(__name__)


@dataclass
class DiscoveredWLEDDevice:
    """Represents a WLED device discovered via mDNS."""
    name: str
    service_name: str
    addresses: List[str]
    port: int
    hostname: Optional[str] = None
    server: Optional[str] = None
    service_type: str = "_wled._tcp.local."
    properties: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.monotonic)

    def __repr__(self):
        return f"<DiscoveredWLEDDevice(name={self.name}, addresses={self.addresses}, port={self.port})>"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "service_name": self.service_name,
            "addresses": self.addresses,
            "port": self.port,
            "hostname": self.hostname,
            "server": self.server,
            "service_type": self.service_type,
            "properties": self.properties,
        }

class DiscoveryAdapter:
    """
    Adapter for discovering WLED devices using mDNS/ZeroConf.

    Scans the local network for devices advertising the _wled._tcp.local. service.
    Provides both one-time scans and continuous discovery.

    Attributes:
        WLED_SERVICE_TYPE: The mDNS service type for WLED devices
        zeroconf: The Zeroconf instance
        devices: Cache of discovered devices
        _browser: The ServiceBrowser instance
        _running: Whether discovery is currently running
    """

    WLED_SERVICE_TYPE = "_wled._tcp.local."

    def __init__(self):
        self.zeroconf: Optional[Zeroconf] = None
        self.devices: Dict[str, DiscoveredWLEDDevice] = {}
        self._browser: Optional[ServiceBrowser] = None
        self._running = False
        self._lock = asyncio.Lock()
        self._scan_complete = asyncio.Event()
        self._listeners: List[Callable[[DiscoveredWLEDDevice], None]] = []

    async def start(self) -> bool:
        if self._running:
            logger.warning("Discovery service already running")
            return True

        try:
            self.zeroconf = Zeroconf()

            self._browser = ServiceBrowser(
                self.zeroconf,
                self.WLED_SERVICE_TYPE,
                handlers=[self._on_service_state_change],
            )

            self._running = True
            self._scan_complete.clear()
            logger.info(f"Started WLED discovery service for {self.WLED_SERVICE_TYPE}")
            return True

        except Exception as e:
            logger.error(f"Failed to start discovery service: {e}")
            await self.stop()
            return False

    async def stop(self) -> None:
        if not self._running:
            return

        self._running = False

        if self._browser:
            self._browser.cancel()
            self._browser = None

        if self.zeroconf:
            self.zeroconf.close()
            self.zeroconf = None

        logger.info("Stopped WLED discovery service")

    async def restart(self) -> bool:
        await self.stop()
        return await self.start()

    @asynccontextmanager
    async def running_context(self):
        await self.start()
        try:
            yield self
        finally:
            await self.stop()

    def _on_service_state_change(
        self,
        zeroconf: Zeroconf,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ) -> None:
        if service_type != self.WLED_SERVICE_TYPE:
            return

        try:
            if state_change == ServiceStateChange.Added:
                self._handle_service_added(zeroconf, name)
            elif state_change == ServiceStateChange.Removed:
                self._handle_service_removed(name)
        except Exception as e:
            logger.error(f"Error handling service {name}: {e}")

    def _handle_service_added(self, zeroconf: Zeroconf, name: str) -> None:
        logger.debug(f"Discovered WLED service: {name}")

        try:
            info = zeroconf.get_service_info(self.WLED_SERVICE_TYPE, name)
            if not info:
                logger.warning(f"Could not get service info for {name}")
                return

            device_name = name.replace(f".{self.WLED_SERVICE_TYPE}", "").replace(".local", "")

            addresses = []
            for addr in info.parsed_addresses():
                addresses.append(str(addr))

            server = info.server if info.server else None

            properties = {}
            for key, value in info.properties.items():
                properties[key.decode('utf-8')] = value.decode('utf-8')

            device = DiscoveredWLEDDevice(
                name=device_name,
                service_name=name,
                addresses=addresses,
                port=info.port,
                hostname=server,
                server=server,
                properties=properties,
            )

            self.devices[name] = device

            for listener in self._listeners:
                try:
                    listener(device)
                except Exception as e:
                    logger.error(f"Error in discovery listener: {e}")

            logger.info(f"Added WLED device: {device_name} at {addresses}")

        except Exception as e:
            logger.error(f"Error processing discovered service {name}: {e}")

    def _handle_service_removed(self, name: str) -> None:
        if name in self.devices:
            device = self.devices.pop(name)
            logger.info(f"Removed WLED device: {device.name}")

    async def scan(self, duration: float = 5.0) -> List[DiscoveredWLEDDevice]:
        if not self._running:
            await self.start()

        self._scan_complete.clear()

        await asyncio.sleep(duration)

        return list(self.devices.values())

    async def scan_async(
        self,
        duration: float = 5.0,
        callback: Optional[Callable[[List[DiscoveredWLEDDevice]], None]] = None,
    ) -> List[DiscoveredWLEDDevice]:
        if not self._running:
            await self.start()

        self._scan_complete.clear()

        await asyncio.sleep(duration)

        devices = list(self.devices.values())

        if callback:
            try:
                callback(devices)
            except Exception as e:
                logger.error(f"Error in scan callback: {e}")

        return devices

    async def get_discovered_devices(self) -> List[DiscoveredWLEDDevice]:
        return list(self.devices.values())

    async def get_device_by_address(self, ip_address: str) -> Optional[DiscoveredWLEDDevice]:
        for device in self.devices.values():
            if ip_address in device.addresses:
                return device
        return None

    async def wait_for_device(
        self,
        timeout: float = 30.0,
        ip_address: Optional[str] = None,
        name_pattern: Optional[str] = None,
    ) -> Optional[DiscoveredWLEDDevice]:
        if not self._running:
            await self.start()

        start_time = asyncio.get_event_loop().time()

        while True:
            for device in self.devices.values():
                if ip_address and ip_address in device.addresses:
                    return device
                if name_pattern and name_pattern in device.name:
                    return device
                if not ip_address and not name_pattern:
                    return device

            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= timeout:
                return None

            await asyncio.sleep(0.5)

    def add_listener(self, listener: Callable[[DiscoveredWLEDDevice], None]) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[DiscoveredWLEDDevice], None]) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    async def manual_scan(self, duration: float = 3.0) -> List[Dict[str, Any]]:
        devices = await self.scan(duration=duration)
        return [device.to_dict() for device in devices]

    def is_running(self) -> bool:
        return self._running

    def get_device_count(self) -> int:
        return len(self.devices)

_discovery_adapter: Optional[DiscoveryAdapter] = None


def get_discovery_adapter() -> DiscoveryAdapter:
    global _discovery_adapter
    if _discovery_adapter is None:
        _discovery_adapter = DiscoveryAdapter()
    return _discovery_adapter
