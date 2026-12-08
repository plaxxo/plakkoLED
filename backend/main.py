import asyncio
import inspect
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings, cors_origins_list
from database import (
    engine, Base, init_db, close_db, AsyncSessionLocal, get_db,
)
from api.v1.router import router as v1_router
from adapters.discovery_adapter import get_discovery_adapter
from adapters.wled_adapter import WLEDAdapter, close_all_registered_adapters
from services.device_service import DeviceService
from services.group_service import GroupService
from services.discovery_service import DiscoveryService
from services.log_service import (
    LogCaptureHandler, LogService, BackgroundLogService, LogFlushLoop,
)
from models.schemas import DeviceCreate, DeviceUpdate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


_discovery_service: Optional[DiscoveryService] = None
_wled_adapter: Optional[WLEDAdapter] = None
_discovery_task: Optional[asyncio.Task] = None
_log_capture_handler: Optional[LogCaptureHandler] = None
_log_flush_loop: Optional[LogFlushLoop] = None


def get_discovery_service() -> Optional[DiscoveryService]:
    return _discovery_service

def _get_web_wled_adapter() -> WLEDAdapter:
    global _wled_adapter
    if _wled_adapter is None:
        _wled_adapter = WLEDAdapter(
            timeout=settings.wled_timeout,
            max_retries=settings.wled_max_retries,
        )
    return _wled_adapter

class BackgroundDeviceService:
    """DeviceService wrapper that opens a fresh DB session per operation.

    Used by the background discovery loop, which outlives any single
    request-scoped session.
    """

    def __init__(self, wled_adapter: WLEDAdapter):
        self.wled_adapter = wled_adapter

    async def _execute(self, func, *args, **kwargs):
        async with AsyncSessionLocal() as session:
            try:
                service = DeviceService(session, self.wled_adapter)
                result = await func(service, *args, **kwargs)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise

    async def get_by_ip(self, ip_address):
        return await self._execute(lambda s, ip: s.get_by_ip(ip), ip_address)

    async def get_by_id(self, device_id):
        return await self._execute(lambda s, did: s.get_by_id(did), device_id)

    async def get_all(self):
        return await self._execute(lambda s: s.get_all())

    async def get_online_devices(self):
        return await self._execute(lambda s: s.get_online_devices())

    async def create(self, device_data):
        return await self._execute(lambda s, data: s.create(data), device_data)

    async def update(self, device_id, device_data):
        return await self._execute(
            lambda s, did, data: s.update(did, data), device_id, device_data
        )

    async def update_online_status(self, device_id, is_online):
        return await self._execute(
            lambda s, did, status: s.update_online_status(did, status),
            device_id, is_online,
        )

    async def refresh_device_info(self, device_id):
        return await self._execute(
            lambda s, did: s.refresh_device_info(did), device_id
        )

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _discovery_service, _wled_adapter, _discovery_task
    global _log_capture_handler, _log_flush_loop

    logger.info("Starting plakkoLEDx Backend...")

    await init_db()
    logger.info("Database initialized")

    _log_capture_handler = LogCaptureHandler(level=logging.INFO)
    logging.getLogger().addHandler(_log_capture_handler)
    _log_flush_loop = LogFlushLoop(_log_capture_handler, BackgroundLogService())
    try:
        flushed = await BackgroundLogService().prune()
        if flushed:
            logger.info(f"Pruned {flushed} old log entries")
    except Exception as e:
        logger.error(f"Log prune on startup failed: {e}")
    _log_flush_loop.start()

    _wled_adapter = WLEDAdapter(
        timeout=settings.wled_timeout,
        max_retries=settings.wled_max_retries,
    )

    _discovery_service = DiscoveryService(
        discovery_adapter=get_discovery_adapter(),
        device_service=BackgroundDeviceService(_wled_adapter),
        wled_adapter=_wled_adapter,
        scan_interval=settings.discovery_scan_interval,
    )

    if settings.debug:
        logger.info("Discovery service not started automatically in debug mode")
    else:
        _discovery_task = asyncio.create_task(_start_discovery_background())

    yield

    logger.info("Shutting down plakkoLEDx Backend...")

    if _discovery_task and not _discovery_task.done():
        _discovery_task.cancel()
        try:
            await _discovery_task
        except asyncio.CancelledError:
            pass
        _discovery_task = None

    if _discovery_service:
        try:
            await _discovery_service.stop()
        except Exception as e:
            logger.error(f"Error stopping discovery service: {e}")

    if _wled_adapter:
        try:
            await _wled_adapter.disconnect_all()
        except Exception as e:
            logger.error(f"Error disconnecting WLED adapter: {e}")

    try:
        await close_all_registered_adapters()
    except Exception as e:
        logger.error(f"Error closing registered WLED adapters: {e}")

    if _log_flush_loop:
        try:
            await _log_flush_loop.stop()
        except Exception as e:
            logger.error(f"Error stopping log flush loop: {e}")
        _log_flush_loop = None
    if _log_capture_handler:
        logging.getLogger().removeHandler(_log_capture_handler)
        _log_capture_handler = None

    try:
        await close_db()
    except Exception as e:
        logger.error(f"Error closing database: {e}")

    logger.info("plakkoLEDx Backend stopped")

async def _start_discovery_background():
    if not _discovery_service:
        logger.error("Cannot start discovery service: service not initialized")
        return

    while True:
        try:
            if await _discovery_service.start():
                logger.info("Discovery service started successfully")
                return
            logger.error("Failed to start discovery service, retrying in 5s")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Error starting discovery service: {e}, retrying in 5s")
        await asyncio.sleep(5)

app = FastAPI(
    title="plakkoLEDx API",
    version="0.1.0",
    description="""
    WLED Server Backend API

    Manage WLED devices, groups, and control lighting effects.

    ## Features

    * **Devices**: CRUD operations for WLED devices
    * **Groups**: Manage device groups for simultaneous control
    * **Discovery**: Automatic and manual device discovery via mDNS
    * **State Control**: Control device on/off, brightness, effects, colors
    * **Web UI**: Simple web interface for device management

    ## Authentication

    Currently, no authentication is required. For production use, consider:
    - Adding API key authentication
    - Using a reverse proxy with authentication
    - Restricting network access
    """,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins_list if settings.debug else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
else:
    logger.warning(f"Static directory not found: {static_dir}")

template_dir = os.path.join(os.path.dirname(__file__), "templates")
if os.path.exists(template_dir):
    templates = Jinja2Templates(directory=template_dir)
else:
    logger.warning(f"Template directory not found: {template_dir}")
    templates = Jinja2Templates(directory=".")

_TEMPLATE_REQUEST_FIRST = (
    "request" in inspect.signature(templates.TemplateResponse).parameters
)


def _jinja_date_filter(value, fmt="%Y-%m-%d %H:%M"):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    py_fmt = (
        fmt.replace("Y", "%Y")
        .replace("m", "%m")
        .replace("d", "%d")
        .replace("H", "%H")
        .replace("i", "%M")
        .replace("s", "%S")
    )
    return value.strftime(py_fmt)

templates.env.filters["date"] = _jinja_date_filter


def _jinja_rel_time_filter(value, fmt="Y-m-d H:i"):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    seconds = (datetime.now(timezone.utc) - dt).total_seconds()
    if seconds < 0:
        seconds = 0
    if seconds < 60:
        return "gerade eben"
    if seconds < 3600:
        return f"vor {int(seconds // 60)} Min."
    if seconds < 86400:
        return f"vor {int(seconds // 3600)} Std."
    days = int(seconds // 86400)
    if days < 7:
        return f"vor {days} Tag" if days == 1 else f"vor {days} Tagen"
    return _jinja_date_filter(value, fmt)

templates.env.filters["rel_time"] = _jinja_rel_time_filter


def render_template(request: Request, name: str, context: Optional[dict] = None):
    if _TEMPLATE_REQUEST_FIRST:
        return templates.TemplateResponse(request, name, context or {})
    ctx = dict(context or {})
    ctx["request"] = request
    return templates.TemplateResponse(name, ctx)

app.include_router(v1_router)


_dashboard_adapter: Optional[WLEDAdapter] = None


def _get_dashboard_wled_adapter() -> WLEDAdapter:
    global _dashboard_adapter
    if _dashboard_adapter is None:
        _dashboard_adapter = WLEDAdapter(timeout=3, max_retries=0)
    return _dashboard_adapter

async def _load_dashboard_context(request: Request, db: AsyncSession) -> dict:
    devices = await DeviceService(db, _get_web_wled_adapter()).get_all()
    groups = await GroupService(db).get_all()

    online_devices = [d for d in devices if d.is_online]
    states = {}
    if online_devices:
        adapter = _get_dashboard_wled_adapter()

        async def _fetch_state(device):
            try:
                return await adapter.get_state(device.ip_address, device.port)
            except Exception as e:
                logger.warning(
                    f"Dashboard state fetch failed for "
                    f"{device.ip_address}:{device.port}: {e}"
                )
                return None

        fetched = await asyncio.gather(
            *[_fetch_state(d) for d in online_devices]
        )
        states = {
            device.id: state
            for device, state in zip(online_devices, fetched)
        }

    group_devices = {}
    for device in devices:
        group_id = device.group_id or (device.group.id if device.group else None)
        if group_id:
            group_devices[group_id] = group_devices.get(group_id, 0) + 1

    devices = sorted(
        devices, key=lambda d: (not d.is_online, d.name.lower())
    )

    return {
        "devices": devices,
        "groups": groups,
        "states": states,
        "group_devices": group_devices,
        "total_devices": len(devices),
        "online_count": len(online_devices),
        "lights_on": sum(1 for s in states.values() if s and s.on),
    }

@app.get("/", summary="Dashboard")
async def root(request: Request, db: AsyncSession = Depends(get_db)):
    ctx = await _load_dashboard_context(request, db)
    return render_template(request, "index.html", ctx)

@app.get("/scene", summary="3D Room View")
async def scene_page(request: Request):
    return render_template(request, "scene.html")

@app.get("/devices", summary="Device List")
async def devices_page(
    request: Request,
    q: str = "",
    group_id: Optional[str] = None,
    is_online: Optional[bool] = None,
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    service = DeviceService(db, _get_web_wled_adapter())
    devices, total = await service.search(
        query=q,
        group_id=group_id or None,
        is_online=is_online,
        limit=limit,
        offset=offset,
    )
    return render_template(
        request, "devices/list.html", {"items": devices, "total": total}
    )

def _form_value(form, key: str) -> Optional[str]:
    value = str(form.get(key) or "").strip()
    return value or None

async def _get_groups(db: AsyncSession):
    return await GroupService(db).get_all()

@app.get("/devices/new", summary="New Device")
async def new_device_page(request: Request, db: AsyncSession = Depends(get_db)):
    groups = await _get_groups(db)
    return render_template(request, "devices/new.html", {"groups": groups})

@app.post("/devices/new", summary="Create Device (Web UI)")
async def create_device_page(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    name = _form_value(form, "name")
    ip_address = _form_value(form, "ip_address")
    if not name or not ip_address:
        response = render_template(
            request,
            "devices/new.html",
            {"groups": await _get_groups(db), "error": "Name und IP-Adresse sind erforderlich."},
        )
        response.status_code = 400
        return response

    service = DeviceService(db, _get_web_wled_adapter())
    try:
        device = await service.create(
            DeviceCreate(
                name=name,
                ip_address=ip_address,
                port=int(_form_value(form, "port") or 80),
                hostname=_form_value(form, "hostname"),
                mac_address=_form_value(form, "mac_address"),
                description=_form_value(form, "description"),
                group_id=_form_value(form, "group_id"),
            )
        )
    except (ValueError, ValidationError) as e:
        response = render_template(
            request,
            "devices/new.html",
            {"groups": await _get_groups(db), "error": str(e)},
        )
        response.status_code = 400
        return response
    return RedirectResponse(f"/devices/{device.id}", status_code=303)

@app.get("/devices/table", summary="Device Table Partial (HTML)")
async def devices_table_partial(
    request: Request,
    q: str = "",
    group_id: Optional[str] = None,
    is_online: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    service = DeviceService(db, _get_web_wled_adapter())
    devices, total = await service.search(
        query=q,
        group_id=group_id or None,
        is_online=is_online,
        limit=limit,
        offset=offset,
    )
    return render_template(
        request,
        "devices/_table.html",
        {"items": devices, "total": total, "limit": limit, "offset": offset},
    )

@app.get("/devices/recent", summary="Recent Devices Partial (HTML)")
async def devices_recent_partial(
    request: Request,
    limit: int = 5,
    db: AsyncSession = Depends(get_db),
):
    service = DeviceService(db, _get_web_wled_adapter())
    devices = await service.get_recent(limit=limit)
    return render_template(request, "devices/_recent.html", {"items": devices})

async def _run_manual_scan() -> int:
    if _discovery_service:
        try:
            results = await _discovery_service.manual_scan()
            return len(results) if isinstance(results, list) else 0
        except Exception as e:
            logger.error(f"Discovery scan failed: {e}")
            return -1
    return -1

def _scan_notification(count: int) -> dict:
    if count < 0:
        return {"type": "error", "message": "Scan fehlgeschlagen (siehe Server-Log)"}
    if count == 0:
        return {
            "type": "info",
            "message": "Scan abgeschlossen: keine Geräte gefunden "
                       "(Gerät und Server müssen im selben Netz sein)",
        }
    plural = "e" if count != 1 else ""
    return {"type": "success", "message": f"Scan abgeschlossen: {count} Gerät{plural} gefunden"}

@app.post("/devices/scan", summary="Scan Devices (Web UI)")
async def devices_scan_partial(request: Request, db: AsyncSession = Depends(get_db)):
    count = await _run_manual_scan()
    service = DeviceService(db, _get_web_wled_adapter())
    devices, total = await service.search(limit=100)
    response = render_template(
        request,
        "devices/_table.html",
        {"items": devices, "total": total, "limit": 100, "offset": 0},
    )
    response.headers["HX-Trigger"] = json.dumps(
        {"showNotification": _scan_notification(count)}
    )
    return response

@app.get("/dashboard/content", summary="Dashboard Content Partial (HTML)")
async def dashboard_content_partial(
    request: Request, db: AsyncSession = Depends(get_db)
):
    ctx = await _load_dashboard_context(request, db)
    return render_template(request, "_content.html", ctx)

@app.post("/dashboard/scan", summary="Scan Devices (Dashboard)")
async def dashboard_scan_partial(
    request: Request, db: AsyncSession = Depends(get_db)
):
    count = await _run_manual_scan()
    ctx = await _load_dashboard_context(request, db)
    response = render_template(request, "_content.html", ctx)
    response.headers["HX-Trigger"] = json.dumps(
        {"showNotification": _scan_notification(count)}
    )
    return response

@app.post("/dashboard/all/{power}", summary="Switch All Devices (Dashboard)")
async def dashboard_all_partial(
    request: Request, power: str, db: AsyncSession = Depends(get_db)
):
    if power not in ("on", "off"):
        raise HTTPException(status_code=404, detail="Unbekannte Aktion")
    target = power == "on"
    service = DeviceService(db, _get_web_wled_adapter())
    online = [d for d in await service.get_all() if d.is_online]

    notification = None
    if not online:
        notification = {
            "type": "info",
            "message": "Keine erreichbaren Geräte zum Schalten",
        }
    else:
        results = await asyncio.gather(
            *(service.set_state(d.id, on=target) for d in online),
            return_exceptions=True,
        )
        ok = sum(1 for r in results if r is True)
        if ok == len(online):
            notification = {
                "type": "success",
                "message": f"{ok} Licht{'' if ok == 1 else 'er'} "
                           f"{'eingeschaltet' if target else 'ausgeschaltet'}",
            }
        elif ok == 0:
            notification = {
                "type": "error",
                "message": "Es konnten keine Geräte geschaltet werden (siehe Logs)",
            }
        else:
            notification = {
                "type": "warning",
                "message": f"{ok} von {len(online)} Geräten geschaltet",
            }

    ctx = await _load_dashboard_context(request, db)
    response = render_template(request, "_content.html", ctx)
    response.headers["HX-Trigger"] = json.dumps(
        {"showNotification": notification}
    )
    return response

@app.post("/groups/{group_id}/{power}", summary="Switch Group (Web UI)")
async def group_power_partial(
    request: Request, group_id: str, power: str, db: AsyncSession = Depends(get_db)
):
    if power not in ("on", "off"):
        raise HTTPException(status_code=404, detail="Unbekannte Aktion")
    on = power == "on"
    service = DeviceService(db, _get_web_wled_adapter())
    groups = GroupService(db, service)
    group = await groups.get_by_id(group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Gruppe nicht gefunden")

    results = await groups.set_group_state(group_id, on=on)
    ok = sum(1 for r in results.values() if r)
    total = len(results)
    if total and ok == total:
        notification = {
            "type": "success",
            "message": f"Gruppe '{group.name}': {total} Licht{'' if total == 1 else 'er'} "
                       f"{'eingeschaltet' if on else 'ausgeschaltet'}",
        }
    else:
        notification = {
            "type": "warning",
            "message": f"Gruppe '{group.name}': {ok} von {total} Geräten geschaltet",
        }

    ctx = await _load_dashboard_context(request, db)
    response = render_template(request, "_content.html", ctx)
    response.headers["HX-Trigger"] = json.dumps(
        {"showNotification": notification}
    )
    return response

@app.get("/logs", summary="Log Page")
async def logs_page(
    request: Request,
    level: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 200,
    db: AsyncSession = Depends(get_db),
):
    service = LogService(db)
    items, total = await service.search(level=level, q=q, limit=limit)
    return render_template(
        request,
        "logs/list.html",
        {
            "items": items,
            "total": total,
            "level": level or "",
            "q": q or "",
            "limit": limit,
            "has_more": total > len(items),
        },
    )

@app.get("/logs/table", summary="Log Table Partial (HTML)")
async def logs_table_partial(
    request: Request,
    level: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 200,
    db: AsyncSession = Depends(get_db),
):
    service = LogService(db)
    items, total = await service.search(level=level, q=q, limit=limit)
    return render_template(
        request,
        "logs/_table.html",
        {
            "items": items,
            "total": total,
            "level": level or "",
            "q": q or "",
            "limit": limit,
            "has_more": total > len(items),
        },
    )

@app.post("/logs/clear", summary="Clear Logs (Web UI)")
async def logs_clear_partial(
    request: Request, db: AsyncSession = Depends(get_db)
):
    service = LogService(db)
    deleted = await service.clear()
    await db.commit()
    items, total = await service.search(limit=200)
    response = render_template(
        request,
        "logs/_table.html",
        {"items": items, "total": total, "level": "", "q": "", "limit": 200, "has_more": False},
    )
    response.headers["HX-Trigger"] = json.dumps(
        {
            "showNotification": {
                "type": "success",
                "message": f"{deleted} Log-Einträge gelöscht",
            }
        }
    )
    return response

@app.post("/devices/{device_id}/refresh", summary="Refresh Device (Web UI)")
async def devices_refresh_partial(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    success = await service.refresh_device_info(device_id)
    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"Gerät '{device.name}' ({device.ip_address}:{device.port}) ist nicht erreichbar",
        )

    device = await service.get_by_id(device_id)
    notification = {
        "type": "success",
        "message": f"Gerät '{device.name}' aktualisiert",
    }
    if _wants_dashboard_partial(request):
        ctx = await _load_dashboard_context(request, db)
        response = render_template(request, "_content.html", ctx)
    elif _wants_state_partial(request):
        state = await service.get_state(device_id)
        response = render_template(
            request, "devices/_state.html", {"device": device, "state": state}
        )
    else:
        response = render_template(request, "devices/_row.html", {"device": device})
    response.headers["HX-Trigger"] = json.dumps({"showNotification": notification})
    return response

@app.post("/devices/{device_id}/toggle", summary="Toggle Device (Web UI)")
async def devices_toggle_partial(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    new_on = await service.toggle(device_id)
    if new_on is None:
        raise HTTPException(
            status_code=503,
            detail=f"Gerät '{device.name}' ({device.ip_address}:{device.port}) konnte nicht geschaltet werden (offline?)",
        )

    notification = {
        "type": "success",
        "message": f"Gerät '{device.name}' "
                   f"{'eingeschaltet' if new_on else 'ausgeschaltet'}",
    }
    if _wants_dashboard_partial(request):
        ctx = await _load_dashboard_context(request, db)
        response = render_template(request, "_content.html", ctx)
    elif _wants_state_partial(request):
        state = await service.get_state(device_id)
        response = render_template(
            request, "devices/_state.html", {"device": device, "state": state}
        )
    else:
        device = await service.get_by_id(device_id)
        response = render_template(request, "devices/_row.html", {"device": device})
    response.headers["HX-Trigger"] = json.dumps({"showNotification": notification})
    return response

def _wants_state_partial(request: Request) -> bool:
    return request.headers.get("HX-Target") == "device-state"

def _wants_dashboard_partial(request: Request) -> bool:
    return request.headers.get("HX-Target") == "dashboard-content"

@app.get("/devices/{device_id}/state", summary="Device State Partial (Web UI)")
async def devices_state_partial(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    state = await service.get_state(device_id)
    return render_template(
        request, "devices/_state.html", {"device": device, "state": state}
    )

@app.post("/devices/{device_id}/state", summary="Set Device State (Web UI)")
async def devices_set_state_partial(
    request: Request,
    device_id: str,
    on: Optional[bool] = None,
    brightness: Optional[int] = None,
    effect: Optional[str] = None,
    speed: Optional[int] = None,
    intensity: Optional[int] = None,
    palette: Optional[str] = None,
    transition: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    success = await service.set_state(
        device_id,
        on=on,
        brightness=brightness,
        effect=effect,
        speed=speed,
        intensity=intensity,
        palette=palette,
        transition=transition,
    )
    if not success:
        raise HTTPException(
            status_code=503,
            detail=f"Gerät '{device.name}' ({device.ip_address}:{device.port}) "
                   f"konnte nicht geschaltet werden (offline?)",
        )

    state = await service.get_state(device_id)
    response = render_template(
        request, "devices/_state.html", {"device": device, "state": state}
    )
    if on is not None:
        response.headers["HX-Trigger"] = json.dumps(
            {"showNotification": {
                "type": "success",
                "message": f"Gerät '{device.name}' "
                           f"{'eingeschaltet' if on else 'ausgeschaltet'}",
            }}
        )
    return response

@app.get("/devices/{device_id}", summary="Device Detail")
async def device_detail_page(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return render_template(request, "devices/detail.html", {"device": device})

@app.get("/devices/{device_id}/edit", summary="Edit Device")
async def device_edit_page(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    groups = await _get_groups(db)
    return render_template(
        request, "devices/edit.html", {"device": device, "groups": groups}
    )

@app.post("/devices/{device_id}/edit", summary="Update Device (Web UI)")
async def device_edit_submit(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    device = await service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    form = await request.form()
    name = _form_value(form, "name")
    ip_address = _form_value(form, "ip_address")
    if not name or not ip_address:
        response = render_template(
            request,
            "devices/edit.html",
            {
                "device": device,
                "groups": await _get_groups(db),
                "error": "Name und IP-Adresse sind erforderlich.",
            },
        )
        response.status_code = 400
        return response

    try:
        await service.update(
            device_id,
            DeviceUpdate(
                name=name,
                ip_address=ip_address,
                port=int(_form_value(form, "port") or 80),
                hostname=_form_value(form, "hostname"),
                mac_address=_form_value(form, "mac_address"),
                description=_form_value(form, "description"),
                group_id=_form_value(form, "group_id"),
            ),
        )
    except (ValueError, ValidationError) as e:
        response = render_template(
            request,
            "devices/edit.html",
            {"device": device, "groups": await _get_groups(db), "error": str(e)},
        )
        response.status_code = 400
        return response
    return RedirectResponse(f"/devices/{device_id}", status_code=303)

@app.post("/devices/{device_id}/delete", summary="Delete Device (Web UI)")
async def device_delete_submit(
    request: Request, device_id: str, db: AsyncSession = Depends(get_db)
):
    service = DeviceService(db, _get_web_wled_adapter())
    await service.delete(device_id)
    return RedirectResponse("/devices", status_code=303)

@app.get("/groups", summary="Group List")
async def groups_page(request: Request, db: AsyncSession = Depends(get_db)):
    groups = await GroupService(db).get_all()
    return render_template(request, "groups/list.html", {"groups": groups})

@app.get("/groups/partials/cards", summary="Group Cards Partial")
async def group_cards_partial(
    request: Request,
    q: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    if q:
        groups, _ = await GroupService(db).search_groups(query=q)
    else:
        groups = await GroupService(db).get_all()
    return render_template(request, "groups/_cards.html", {"groups": groups, "q": q or ""})

@app.get("/groups/new", summary="New Group")
async def new_group_page(request: Request):
    return render_template(request, "groups/new.html")

@app.get("/groups/{group_id}", summary="Group Detail")
async def group_detail_page(request: Request, group_id: str):
    return render_template(request, "groups/detail.html", {"group_id": group_id})

@app.get("/health", summary="Health Check")
async def health_check():
    return {
        "status": "ok",
        "version": "0.1.0",
        "timestamp": asyncio.get_event_loop().time(),
    }

@app.get("/api/health", summary="API Health Check")
async def api_health_check():
    return {
        "status": "ok",
        "api_version": "v1",
        "timestamp": asyncio.get_event_loop().time(),
    }

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level="debug" if settings.debug else "info",
    )
