import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import aiohttp

from models.schemas import DeviceState

logger = logging.getLogger(__name__)

_registered_adapters: List["WLEDAdapter"] = []


async def close_all_registered_adapters() -> None:
    for adapter in _registered_adapters:
        try:
            await adapter.disconnect_all()
        except Exception as e:  # pragma: no cover - shutdown robustness
            logger.error(f"Error closing WLED adapter: {e}")

def _to_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

class WLEDAdapter:
    """
    Adapter for communicating with WLED devices.

    Manages a shared aiohttp session and provides a synchronous-looking
    interface for device state, info, effects, palettes and presets.

    Attributes:
        timeout: Request timeout in seconds
        max_retries: Maximum number of retry attempts for failed operations
    """

    def __init__(
        self,
        timeout: int = 10,
        max_retries: int = 3,
        connection_timeout: Optional[float] = None,
    ):
        self.timeout = timeout
        self.max_retries = max_retries
        self.connection_timeout = connection_timeout or timeout
        self._session: Optional[aiohttp.ClientSession] = None
        self._lock = asyncio.Lock()
        _registered_adapters.append(self)

    async def _ensure_session(self) -> aiohttp.ClientSession:
        async with self._lock:
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=self.timeout)
                )
            return self._session

    def _base_url(self, ip_address: str, port: int = 80) -> str:
        return f"http://{ip_address}:{port}"

    async def _request(
        self,
        ip_address: str,
        port: int = 80,
        method: str = "GET",
        path: str = "/json",
        json_body: Optional[Dict[str, Any]] = None,
        log_http_errors: bool = True,
    ) -> Optional[Any]:
        session = await self._ensure_session()
        url = f"{self._base_url(ip_address, port)}{path}"

        for attempt in range(1, self.max_retries + 1):
            try:
                async with session.request(method, url, json=json_body) as response:
                    if response.status >= 400:
                        if log_http_errors:
                            logger.error(
                                "WLED at %s:%s returned HTTP %d for %s %s",
                                ip_address, port, response.status, method, path,
                            )
                        return None
                    if response.status == 204 or response.content_length == 0:
                        return {}
                    return await response.json()
            except aiohttp.ClientConnectorError as e:
                logger.warning(
                    "Request to %s:%s%s failed: device unreachable (%s)",
                    ip_address, port, path, str(e) or type(e).__name__,
                )
                return None
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                logger.warning(
                    "Request to %s:%s%s failed (attempt %d/%d): %s",
                    ip_address, port, path, attempt, self.max_retries,
                    str(e) or type(e).__name__,
                )
                if isinstance(e, asyncio.TimeoutError) and attempt >= 2:
                    return None
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * attempt)
        return None

    async def connect(self, ip_address: str, port: int = 80) -> bool:
        info = await self._request(ip_address, port, path="/json/info")
        return info is not None

    async def disconnect(self, ip_address: str, port: int = 80) -> bool:
        return True

    async def disconnect_all(self) -> None:
        async with self._lock:
            if self._session is not None and not self._session.closed:
                await self._session.close()
            self._session = None
        logger.info("WLED adapter session closed")

    async def get_state(self, ip_address: str, port: int = 80) -> Optional[DeviceState]:
        data = await self._request(ip_address, port, path="/json/si")
        if not data or "state" not in data:
            return None

        state = data["state"]
        segment = {}
        segments = state.get("seg") or []
        if segments:
            mainseg = state.get("mainseg", 0)
            segment = next(
                (s for s in segments if s.get("id") == mainseg), segments[0]
            )

        try:
            return DeviceState(
                on=state.get("on", False),
                brightness=state.get("bri", 0),
                transition=state.get("transition", 0),
                effect=(
                    str(segment.get("fx"))
                    if segment.get("fx") is not None else None
                ),
                speed=segment.get("sx"),
                intensity=segment.get("ix"),
                palette=(
                    str(segment.get("pal"))
                    if segment.get("pal") is not None else None
                ),
                color=list(segment["col"][0]) if segment.get("col") else None,
            )
        except Exception as e:
            logger.error(f"Failed to parse state from {ip_address}:{port}: {e}")
            return None

    async def get_info(self, ip_address: str, port: int = 80) -> Optional[Dict[str, Any]]:
        info = await self._request(ip_address, port, path="/json/info")
        if not info:
            return None

        leds = info.get("leds") or {}
        wifi = info.get("wifi") or {}
        return {
            "version": info.get("ver"),
            "led_count": leds.get("count"),
            "max_power": leds.get("maxpwr"),
            "mac_address": info.get("mac"),
            "hostname": info.get("name"),
            "build": info.get("vid"),
            "core_version": info.get("core"),
            "wifi_bssid": wifi.get("bssid"),
            "wifi_channel": wifi.get("channel"),
            "wifi_rssi": wifi.get("rssi"),
        }

    async def get_wifi_networks(self, ip_address: str, port: int = 80) -> Optional[List[Dict[str, Any]]]:
        data = await self._request(
            ip_address, port, path="/json/net", log_http_errors=False
        )
        if not data:
            return None
        networks = data.get("networks")
        if not isinstance(networks, list):
            return None
        return networks

    async def set_state(
        self,
        ip_address: str,
        port: int = 80,
        on: Optional[bool] = None,
        brightness: Optional[int] = None,
        effect: Optional[str] = None,
        speed: Optional[int] = None,
        intensity: Optional[int] = None,
        palette: Optional[str] = None,
        color: Optional[List[int]] = None,
        transition: Optional[int] = None,
        **kwargs,
    ) -> bool:
        body: Dict[str, Any] = {"v": True}
        segment: Dict[str, Any] = {}

        if on is not None:
            body["on"] = on
        if brightness is not None:
            body["bri"] = brightness
        if transition is not None:
            body["tt"] = transition

        effect_id = _to_int(effect)
        if effect_id is not None:
            segment["fx"] = effect_id
        if speed is not None:
            segment["sx"] = speed
        if intensity is not None:
            segment["ix"] = intensity
        palette_id = _to_int(palette)
        if palette_id is not None:
            segment["pal"] = palette_id
        if color is not None:
            segment["col"] = [list(color)]

        if kwargs:
            body.update(kwargs)
        if segment:
            body["seg"] = [segment]

        result = await self._request(
            ip_address, port, method="POST", path="/json/state", json_body=body
        )
        if result is None:
            return False
        logger.debug(f"State updated for {ip_address}:{port}")
        return True

    async def toggle(self, ip_address: str, port: int = 80) -> Optional[bool]:
        data = await self._request(ip_address, port, path="/json/state")
        if not data or "on" not in data:
            return None

        new_on = not data.get("on", False)
        result = await self._request(
            ip_address, port, method="POST", path="/json/state",
            json_body={"on": new_on, "v": True},
        )
        if result is None:
            return None
        logger.debug(f"Toggled {ip_address}:{port} to {'on' if new_on else 'off'}")
        return new_on

    async def get_effects(self, ip_address: str, port: int = 80) -> Optional[List[Dict[str, Any]]]:
        effects = await self._request(ip_address, port, path="/json/effects")
        if effects is None:
            return None
        return [
            {"id": idx, "name": name}
            for idx, name in enumerate(effects)
        ]

    async def get_palettes(self, ip_address: str, port: int = 80) -> Optional[List[Dict[str, Any]]]:
        palettes = await self._request(ip_address, port, path="/json/palettes")
        if palettes is None:
            return None
        return [
            {"id": idx, "name": name}
            for idx, name in enumerate(palettes)
        ]

    async def get_segment_info(self, ip_address: str, port: int = 80) -> Optional[Dict[str, Any]]:
        data = await self._request(ip_address, port, path="/json/state")
        if not data:
            return None

        segments = data.get("seg") or []
        return {
            "segments": [
                {
                    "id": seg.get("id", idx),
                    "start": seg.get("start"),
                    "stop": seg.get("stop"),
                    "color": list(seg["col"][0]) if seg.get("col") else None,
                }
                for idx, seg in enumerate(segments)
            ],
            "main_segment": data.get("mainseg", 0),
        }

    async def set_segment(
        self,
        ip_address: str,
        port: int = 80,
        segment_id: int = 0,
        **kwargs,
    ) -> bool:
        segment = {"id": segment_id}
        segment.update(kwargs)
        result = await self._request(
            ip_address, port, method="POST", path="/json/state",
            json_body={"seg": [segment], "v": True},
        )
        return result is not None

    async def reset(self, ip_address: str, port: int = 80) -> bool:
        result = await self._request(
            ip_address, port, method="POST", path="/json/state",
            json_body={
                "on": False,
                "bri": 128,
                "seg": [{
                    "fx": 0, "sx": 128, "ix": 128, "pal": 0,
                    "col": [[255, 160, 0]],
                }],
                "v": True,
            },
        )
        if result is None:
            return False
        logger.debug(f"Reset device at {ip_address}:{port}")
        return True

    async def set_preset(self, ip_address: str, port: int = 80, preset_id: int = 0) -> bool:
        result = await self._request(
            ip_address, port, method="POST", path="/json/state",
            json_body={"ps": preset_id, "v": True},
        )
        if result is None:
            return False
        logger.debug(f"Applied preset {preset_id} to {ip_address}:{port}")
        return True

    async def save_preset(self, ip_address: str, port: int = 80, preset_id: int = 0) -> bool:
        data = await self._request(ip_address, port, path="/json/state")
        if not data:
            return False

        preset: Dict[str, Any] = {"n": f"Preset {preset_id}"}
        for key in ("on", "bri", "seg"):
            if key in data:
                preset[key] = data[key]

        result = await self._request(
            ip_address, port, method="PUT", path="/presets.json",
            json_body={str(preset_id): preset},
        )
        if result is None:
            return False
        logger.debug(f"Saved preset {preset_id} on {ip_address}:{port}")
        return True
