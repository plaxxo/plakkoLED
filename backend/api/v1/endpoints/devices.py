from fastapi import APIRouter, Depends, HTTPException, Query
from typing import List, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.schemas import (
    DeviceCreate,
    DeviceUpdate,
    DeviceInDB,
    DeviceState,
    DeviceSearchParams,
    DeviceSearchResult,
    MessageResponse,
)
from services.device_service import DeviceService
from services.group_service import GroupService
from database import get_db
from adapters.wled_adapter import WLEDAdapter

router = APIRouter(prefix="/devices", tags=["devices"])

_wled_adapter = WLEDAdapter()


def get_device_service(
    db: AsyncSession = Depends(get_db),
) -> DeviceService:
    return DeviceService(db, _wled_adapter)

def get_group_service(
    db: AsyncSession = Depends(get_db),
    device_service: DeviceService = Depends(get_device_service),
) -> GroupService:
    return GroupService(db, device_service)

@router.get(
    "/",
    response_model=DeviceSearchResult,
    summary="List all devices with optional filtering",
    description="Returns a paginated list of devices. Supports filtering by query, group, and online status."
)
async def list_devices(
    params: DeviceSearchParams = Depends(),
    device_service: DeviceService = Depends(get_device_service),
):
    devices, total = await device_service.search(
        query=params.q,
        group_id=params.group_id,
        is_online=params.is_online,
        limit=params.limit,
        offset=params.offset,
    )
    return DeviceSearchResult(
        items=devices,
        total=total,
        limit=params.limit,
        offset=params.offset,
    )

@router.get(
    "/all",
    response_model=List[DeviceInDB],
    summary="Get all devices without pagination",
)
async def get_all_devices(
    device_service: DeviceService = Depends(get_device_service),
):
    return await device_service.get_all()

@router.get(
    "/online",
    response_model=List[DeviceInDB],
    summary="Get all online devices",
)
async def get_online_devices(
    device_service: DeviceService = Depends(get_device_service),
):
    return await device_service.get_online_devices()

@router.post(
    "/",
    response_model=DeviceInDB,
    status_code=201,
    summary="Create a new device",
    description="Creates a new WLED device entry in the database."
)
async def create_device(
    device: DeviceCreate,
    device_service: DeviceService = Depends(get_device_service),
):
    existing = await device_service.get_by_ip(device.ip_address)
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Gerät mit der IP-Adresse {device.ip_address} existiert bereits",
        )

    try:
        new_device = await device_service.create(device)
        return new_device
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gerät konnte nicht erstellt werden: {e}")

@router.get(
    "/{device_id}",
    response_model=DeviceInDB,
    summary="Get a specific device",
    description="Returns detailed information about a specific device."
)
async def get_device(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    device = await device_service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return device

@router.get(
    "/by-ip/{ip_address}",
    response_model=DeviceInDB,
    summary="Get device by IP address",
)
async def get_device_by_ip(
    ip_address: str,
    device_service: DeviceService = Depends(get_device_service),
):
    device = await device_service.get_by_ip(ip_address)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return device

@router.put(
    "/{device_id}",
    response_model=DeviceInDB,
    summary="Update a device",
)
async def update_device(
    device_id: str,
    device: DeviceUpdate,
    device_service: DeviceService = Depends(get_device_service),
):
    updated = await device_service.update(device_id, device)
    if not updated:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return updated

@router.delete(
    "/{device_id}",
    status_code=204,
    response_model=None,
    summary="Delete a device",
)
async def delete_device(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    success = await device_service.delete(device_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return None

@router.get(
    "/{device_id}/state",
    response_model=DeviceState,
    summary="Get device state",
    description="Returns the current state (on/off, brightness, effect, etc.) of a device."
)
async def get_device_state(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    state = await device_service.get_state(device_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder offline")
    return state

@router.post(
    "/{device_id}/state",
    response_model=MessageResponse,
    summary="Set device state",
    description="Set the state of a device (on/off, brightness, effect, color, etc.)."
)
async def set_device_state(
    device_id: str,
    on: Optional[bool] = Query(default=None, description="Turn device on/off"),
    brightness: Optional[int] = Query(default=None, ge=0, le=255, description="Brightness (0-255)"),
    effect: Optional[str] = Query(default=None, description="Effect ID"),
    speed: Optional[int] = Query(default=None, ge=0, le=255, description="Effect speed"),
    intensity: Optional[int] = Query(default=None, ge=0, le=255, description="Effect intensity"),
    palette: Optional[str] = Query(default=None, description="Palette ID"),
    color: Optional[List[int]] = Query(default=None, description="RGB color [R, G, B]"),
    transition: Optional[int] = Query(default=None, ge=0, description="Transition time"),
    device_service: DeviceService = Depends(get_device_service),
):
    device = await device_service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    success = await device_service.set_state(
        device_id,
        on=on,
        brightness=brightness,
        effect=effect,
        speed=speed,
        intensity=intensity,
        palette=palette,
        color=color,
        transition=transition,
    )

    if not success:
        raise HTTPException(
            status_code=500,
            detail="Gerätestatus konnte nicht gesetzt werden (Gerät offline?)",
        )

    return MessageResponse(status="ok", message="Gerätestatus aktualisiert")

@router.post(
    "/{device_id}/toggle",
    response_model=MessageResponse,
    summary="Toggle device on/off",
)
async def toggle_device(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    device = await device_service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")

    new_on = await device_service.toggle(device_id)
    if new_on is None:
        raise HTTPException(
            status_code=500,
            detail="Gerät konnte nicht umgeschaltet werden (Gerät offline?)",
        )

    return MessageResponse(
        status="ok",
        message=f"Gerät {'eingeschaltet' if new_on else 'ausgeschaltet'}"
    )

@router.post(
    "/{device_id}/refresh",
    response_model=DeviceInDB,
    summary="Refresh device information",
    description="Fetches the latest information from the WLED device and updates the database."
)
async def refresh_device(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    success = await device_service.refresh_device_info(device_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder offline")

    device = await device_service.get_by_id(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return device

@router.get(
    "/{device_id}/effects",
    summary="Get available effects",
    description="Returns a list of available effects on the device."
)
async def get_device_effects(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    effects = await device_service.get_effects(device_id)
    if effects is None:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder offline")
    return {"effects": effects}

@router.get(
    "/{device_id}/palettes",
    summary="Get available palettes",
)
async def get_device_palettes(
    device_id: str,
    device_service: DeviceService = Depends(get_device_service),
):
    palettes = await device_service.get_palettes(device_id)
    if palettes is None:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder offline")
    return {"palettes": palettes}

@router.post(
    "/{device_id}/preset/{preset_id}",
    response_model=MessageResponse,
    summary="Apply preset",
)
async def set_device_preset(
    device_id: str,
    preset_id: int,
    device_service: DeviceService = Depends(get_device_service),
):
    success = await device_service.set_preset(device_id, preset_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder Preset fehlgeschlagen")
    return MessageResponse(status="ok", message=f"Preset {preset_id} angewendet")

@router.post(
    "/{device_id}/save-preset/{preset_id}",
    response_model=MessageResponse,
    summary="Save current state as preset",
)
async def save_device_preset(
    device_id: str,
    preset_id: int,
    device_service: DeviceService = Depends(get_device_service),
):
    success = await device_service.save_preset(device_id, preset_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden oder Speichern fehlgeschlagen")
    return MessageResponse(status="ok", message=f"Aktueller Status als Preset {preset_id} gespeichert")

@router.get(
    "/by-group/{group_id}",
    response_model=List[DeviceInDB],
    summary="Get devices by group",
)
async def get_devices_by_group(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    devices = await group_service.get_devices_in_group(group_id)
    return devices
