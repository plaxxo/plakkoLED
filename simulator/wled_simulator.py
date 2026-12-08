import argparse
import logging
import os
import socket
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("wled-simulator")

DEFAULT_EFFECTS = [
    "Solid", "Blink", "Breathe", "Wipe", "Wipe Random", "Random Colors",
    "Sweep", "Dynamic", "Colorloop", "Rainbow", "Scan", "Scanner",
    "Theater", "Fire Flicker", "Gradient", "Loading", "Dissolve",
]
DEFAULT_PALETTES = [
    "Default", "Random Cycle", "Primary Color", "Based on Primary",
    "Set Colors", "Based on Set", "Party", "Cloud", "Lava", "Ocean",
    "Rainbow", "Rainbow Bands", "Sunset", "Rivendell", "Icefire",
]


def _random_mac() -> str:
    mac = [0x8A, 0xD0, 0x3F]
    mac += [b for b in os.urandom(3)]
    return ":".join(f"{b:02x}" for b in mac)

class VirtualWLEDDevice:
    """Holds the simulated device state. All mutations go through apply_state."""

    def __init__(self, name: str = "WLED-VIRTUAL", led_count: int = 30,
                 mac_address: Optional[str] = None, version: str = "0.14.4",
                 wifi_ssid: Optional[str] = None) -> None:
        self.name = name
        self.led_count = led_count
        self.mac_address = mac_address or _random_mac()
        self.version = version
        self.wifi_ssid = wifi_ssid or "SimulatedWiFi"
        self.wifi_bssid = "8a:d0:3f:00:11:22"
        self.wifi_channel = 6
        self.wifi_rssi = -58
        self.wifi_networks = [
            {"ssid": self.wifi_ssid, "rssi": self.wifi_rssi,
             "bssid": self.wifi_bssid, "channel": self.wifi_channel,
             "enc": "WIFI_AUTH_WPA2_PSK"},
            {"ssid": "NeighborWiFi", "rssi": -72,
             "bssid": "8a:d0:3f:00:33:44", "channel": 11,
             "enc": "WIFI_AUTH_WPA2_PSK"},
        ]
        self.effects: List[str] = list(DEFAULT_EFFECTS)
        self.palettes: List[str] = list(DEFAULT_PALETTES)
        self.state: Dict[str, Any] = {
            "on": True,
            "bri": 128,
            "transition": 0,
            "mainseg": 0,
            "seg": [{
                "id": 0,
                "n": "Sim",
                "start": 0,
                "stop": led_count,
                "fx": 0,
                "sx": 128,
                "ix": 128,
                "pal": 0,
                "col": [[255, 160, 0]],
                "sel": True,
            }],
            "nl": {"on": False, "dur": 60, "fade": True, "tbri": 0, "mode": 1},
            "udpn": {"recv": ["rgbw", "dn"], "send": []},
            "lor": 0,
            "ps": -1,
            "pl": -1,
        }
        self.presets: Dict[str, Any] = {
            "1": {"n": "Warm White", "on": True, "bri": 200,
                  "seg": [{"id": 0, "fx": 0, "col": [[255, 180, 107]]}]},
            "2": {"n": "Rainbow", "on": True, "bri": 180,
                  "seg": [{"id": 0, "fx": 9, "sx": 128}]},
            "3": {"n": "Night", "on": True, "bri": 16,
                  "seg": [{"id": 0, "fx": 0, "col": [[16, 8, 0]]}]},
        }

    @property
    def info(self) -> Dict[str, Any]:
        return {
            "ver": self.version,
            "vid": "2410020",
            "cn": f"Simulated WLED device ({self.name})",
            "name": self.name,
            "udpport": 21324,
            "live": False,
            "lm": "-",
            "lip": "0.0.0.0",
            "ws": 0,
            "fxcount": len(self.effects),
            "palcount": len(self.palettes),
            "arch": "esp32",
            "core": "2.0.17",
            "bld": "wled",
            "brand": "WLED",
            "product": "DIY Light",
            "mac": self.mac_address,
            "ip": "127.0.0.1",
            "fs": {"pmt": 0, "t": 1.0, "u": 0.5, "c": 1, "p": 32},
            "leds": {
                "count": self.led_count,
                "rgbw": False,
                "wv": False,
                "cct": False,
                "pwr": 0,
                "maxpwr": 850,
                "bootstate": True,
            },
            "wifi": {
                "bssid": self.wifi_bssid,
                "channel": self.wifi_channel,
                "rssi": self.wifi_rssi,
            },
            "str": True,
            "ntp": "pool.ntp.org",
            "buffer": 0,
            "freeheap": 123456,
        }

    def main_segment(self) -> Dict[str, Any]:
        segments = self.state["seg"]
        mainseg = self.state["mainseg"]
        for seg in segments:
            if seg["id"] == mainseg:
                return seg
        return segments[0]

    def apply_state(self, update: Dict[str, Any]) -> None:
        for key in ("on", "bri", "transition", "mainseg", "lor", "pl"):
            if key in update and update[key] is not None:
                self.state[key] = update[key]
        if "tt" in update and update["tt"] is not None:
            self.state["transition"] = update["tt"]
        if "nl" in update and isinstance(update["nl"], dict):
            self.state["nl"].update(update["nl"])
        if "udpn" in update and isinstance(update["udpn"], dict):
            self.state["udpn"].update(update["udpn"])
        if "seg" in update and isinstance(update["seg"], list):
            for seg_update in update["seg"]:
                if not isinstance(seg_update, dict):
                    continue
                seg_id = seg_update.get("id", self.state["mainseg"])
                for seg in self.state["seg"]:
                    if seg["id"] == seg_id:
                        for key, value in seg_update.items():
                            if key == "col" and isinstance(value, list):
                                seg["col"] = [list(c) if isinstance(c, (list, tuple)) else c
                                              for c in value]
                            elif key not in ("id",):
                                seg[key] = value
                        break
        if "ps" in update and update["ps"] is not None and update["ps"] >= 0:
            self.apply_preset(update["ps"])

    def apply_preset(self, preset_id: int) -> None:
        preset = self.presets.get(str(preset_id))
        if preset is None:
            return
        self.apply_state({k: v for k, v in preset.items() if k != "n"})
        self.state["ps"] = preset_id

    def save_preset(self, preset_id: int) -> None:
        self.presets[str(preset_id)] = {
            "n": f"Preset {preset_id}",
            "on": self.state["on"],
            "bri": self.state["bri"],
            "seg": [dict(seg) for seg in self.state["seg"]],
        }

def create_app(name: str = "WLED-VIRTUAL", led_count: int = 30,
               mac_address: Optional[str] = None, version: str = "0.14.4",
               wifi_ssid: Optional[str] = None) -> FastAPI:
    device = VirtualWLEDDevice(name=name, led_count=led_count,
                               mac_address=mac_address, version=version,
                               wifi_ssid=wifi_ssid)
    app = FastAPI(title=f"Virtual WLED ({name})", docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.device = device

    def _full_payload() -> Dict[str, Any]:
        return {
            "state": device.state,
            "info": device.info,
            "effects": device.effects,
            "palettes": device.palettes,
        }

    @app.get("/json")
    async def get_json() -> Dict[str, Any]:
        return _full_payload()

    @app.get("/json/si")
    async def get_json_si() -> Dict[str, Any]:
        return {"state": device.state, "info": device.info}

    @app.get("/json/state")
    async def get_json_state() -> Dict[str, Any]:
        return device.state

    @app.get("/json/info")
    async def get_json_info() -> Dict[str, Any]:
        return device.info

    @app.get("/json/net")
    async def get_json_net() -> Dict[str, Any]:
        return {"networks": device.wifi_networks}

    @app.get("/json/effects")
    async def get_json_effects() -> List[str]:
        return device.effects

    @app.get("/json/palettes")
    async def get_json_palettes() -> List[str]:
        return device.palettes

    @app.post("/json/state")
    async def post_json_state(request: Request) -> JSONResponse:
        update = await request.json()
        device.apply_state(update)
        logger.info("state update: %s", update)
        if update.get("v"):
            return JSONResponse(device.state)
        return JSONResponse({"success": True})

    @app.get("/presets.json")
    async def get_presets() -> Dict[str, Any]:
        return device.presets

    @app.put("/presets.json")
    async def put_presets(request: Request) -> Dict[str, Any]:
        body = await request.json()
        if isinstance(body, dict):
            device.presets.update(body)
        return {"success": True}

    @app.post("/json/cfg")
    async def post_json_cfg() -> Dict[str, Any]:
        return {"success": True}

    @app.get("/")
    async def root() -> Dict[str, Any]:
        return {"name": device.name, "simulator": True, "version": device.version,
                "endpoints": ["/json", "/json/si", "/json/state", "/json/info",
                              "/json/effects", "/json/palettes", "/presets.json"]}

    return app

def register_mdns(name: str, port: int) -> Any:
    from zeroconf import ServiceInfo, Zeroconf

    desc = {"path": "/"}
    hostname = name.lower().replace(" ", "-")
    info = ServiceInfo(
        "_wled._tcp.local.",
        f"{name}._wled._tcp.local.",
        addresses=[socket.inet_aton("127.0.0.1")],
        port=port,
        properties=desc,
        server=f"{hostname}.local.",
    )
    zc = Zeroconf()
    zc.register_service(info)
    logger.info("mDNS service registered: %s._wled._tcp.local. on port %d", name, port)
    return zc

def main() -> None:
    parser = argparse.ArgumentParser(description="Virtual WLED device simulator")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--name", default="WLED-VIRTUAL")
    parser.add_argument("--leds", type=int, default=30)
    parser.add_argument("--mac", default=None, help="Fixed MAC (aa:bb:cc:dd:ee:ff)")
    parser.add_argument("--version", default="0.14.4")
    parser.add_argument("--ssid", default=None,
                        help="WiFi SSID the simulated device is connected to")
    parser.add_argument("--mdns", action="store_true",
                        help="Advertise via mDNS as _wled._tcp.local.")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    logging.basicConfig(level=args.log_level.upper(),
                        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    app = create_app(name=args.name, led_count=args.leds,
                     mac_address=args.mac, version=args.version,
                     wifi_ssid=args.ssid)

    zc = None
    if args.mdns:
        zc = register_mdns(args.name, args.port)

    import uvicorn
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)
    finally:
        if zc is not None:
            zc.unregister_all_services()
            zc.close()

if __name__ == "__main__":
    main()
