import asyncio
import os
import sys
import threading

import pytest

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from simulator.wled_simulator import create_app
from adapters.wled_adapter import WLEDAdapter


@pytest.fixture
async def sim_port():
    import uvicorn

    app = create_app(name="WLED-TEST", led_count=30, mac_address="aa:bb:cc:dd:ee:01")
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.05)
    assert server.started, "simulator did not start"

    yield server.servers[0].sockets[0].getsockname()[1]

    server.should_exit = True
    thread.join(timeout=5)

@pytest.fixture
async def adapter():
    adapter = WLEDAdapter(timeout=5, max_retries=1)
    yield adapter
    await adapter.disconnect_all()

class TestWLEDAdapterAgainstSimulator:
    """Exercises the adapter's full contract over HTTP."""

    async def test_connect(self, adapter, sim_port):
        assert await adapter.connect("127.0.0.1", sim_port) is True

    async def test_connect_unreachable(self, adapter):
        assert await adapter.connect("127.0.0.1", 1) is False

    async def test_get_state(self, adapter, sim_port):
        state = await adapter.get_state("127.0.0.1", sim_port)

        assert state is not None
        assert state.on is True
        assert state.brightness == 128
        assert state.effect == "0"
        assert state.palette == "0"
        assert state.color == [255, 160, 0]

    async def test_get_info(self, adapter, sim_port):
        info = await adapter.get_info("127.0.0.1", sim_port)

        assert info is not None
        assert info["version"] == "0.14.4"
        assert info["led_count"] == 30
        assert info["mac_address"] == "aa:bb:cc:dd:ee:01"
        assert info["hostname"] == "WLED-TEST"

    async def test_set_state(self, adapter, sim_port):
        result = await adapter.set_state(
            "127.0.0.1", sim_port,
            on=False, brightness=42, effect=9, speed=200, intensity=100,
            palette=6, color=[10, 20, 30], transition=7,
        )
        assert result is True

        state = await adapter.get_state("127.0.0.1", sim_port)
        assert state.on is False
        assert state.brightness == 42
        assert state.effect == "9"
        assert state.speed == 200
        assert state.intensity == 100
        assert state.palette == "6"
        assert state.color == [10, 20, 30]
        assert state.transition == 7

    async def test_toggle(self, adapter, sim_port):
        initial = await adapter.get_state("127.0.0.1", sim_port)
        new_on = await adapter.toggle("127.0.0.1", sim_port)

        assert new_on is (not initial.on)
        state = await adapter.get_state("127.0.0.1", sim_port)
        assert state.on is new_on

    async def test_effects_and_palettes(self, adapter, sim_port):
        effects = await adapter.get_effects("127.0.0.1", sim_port)
        palettes = await adapter.get_palettes("127.0.0.1", sim_port)

        assert effects and effects[0] == {"id": 0, "name": "Solid"}
        assert palettes and palettes[6]["name"] == "Party"

    async def test_set_preset(self, adapter, sim_port):
        assert await adapter.set_preset("127.0.0.1", sim_port, preset_id=2) is True

        state = await adapter.get_state("127.0.0.1", sim_port)
        assert state.brightness == 180
        assert state.effect == "9"

    async def test_save_preset(self, adapter, sim_port):
        await adapter.set_state("127.0.0.1", sim_port, brightness=99)
        assert await adapter.save_preset("127.0.0.1", sim_port, preset_id=16) is True

        await adapter.set_state("127.0.0.1", sim_port, brightness=10)
        assert await adapter.set_preset("127.0.0.1", sim_port, preset_id=16) is True
        state = await adapter.get_state("127.0.0.1", sim_port)
        assert state.brightness == 99

    async def test_segment_info(self, adapter, sim_port):
        info = await adapter.get_segment_info("127.0.0.1", sim_port)

        assert info is not None
        assert info["main_segment"] == 0
        assert info["segments"][0]["stop"] == 30

    async def test_reset(self, adapter, sim_port):
        await adapter.set_state("127.0.0.1", sim_port, on=True, brightness=250)
        assert await adapter.reset("127.0.0.1", sim_port) is True

        state = await adapter.get_state("127.0.0.1", sim_port)
        assert state.on is False
        assert state.brightness == 128
