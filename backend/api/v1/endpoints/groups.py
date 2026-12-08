from fastapi import APIRouter, Depends, HTTPException, Query
from typing import List, Optional, Dict
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.schemas import (
    GroupCreate,
    GroupUpdate,
    GroupInDB,
    GroupWithDevices,
    DeviceInDB,
    MessageResponse,
)
from services.group_service import GroupService
from services.device_service import DeviceService
from database import get_db
from adapters.wled_adapter import WLEDAdapter

router = APIRouter(prefix="/groups", tags=["groups"])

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
    response_model=List[GroupInDB],
    summary="List all groups",
    description="Returns a list of all device groups."
)
async def list_groups(
    group_service: GroupService = Depends(get_group_service),
):
    return await group_service.get_all()

@router.post(
    "/",
    response_model=GroupInDB,
    status_code=201,
    summary="Create a new group",
    description="Creates a new device group in the database."
)
async def create_group(
    group: GroupCreate,
    group_service: GroupService = Depends(get_group_service),
):
    existing = await group_service.get_by_name(group.name)
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Gruppe mit dem Namen '{group.name}' existiert bereits",
        )

    try:
        new_group = await group_service.create(group)
        return new_group
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gruppe konnte nicht erstellt werden: {e}")

@router.get(
    "/{group_id}",
    response_model=GroupWithDevices,
    summary="Get a specific group",
    description="Returns detailed information about a group including its devices."
)
async def get_group(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    group = await group_service.get_with_devices(group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Gruppe nicht gefunden")
    return group

@router.put(
    "/{group_id}",
    response_model=GroupInDB,
    summary="Update a group",
)
async def update_group(
    group_id: str,
    group: GroupUpdate,
    group_service: GroupService = Depends(get_group_service),
):
    updated = await group_service.update(group_id, group)
    if not updated:
        raise HTTPException(status_code=404, detail="Gruppe nicht gefunden")
    return updated

@router.delete(
    "/{group_id}",
    status_code=204,
    response_model=None,
    summary="Delete a group",
    description="Deletes a group. Devices in the group are NOT deleted, only ungrouped."
)
async def delete_group(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    success = await group_service.delete(group_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gruppe nicht gefunden")
    return None

@router.post(
    "/{group_id}/devices/{device_id}",
    response_model=MessageResponse,
    status_code=201,
    summary="Add device to group",
    description="Adds a device to a group."
)
async def add_device_to_group(
    group_id: str,
    device_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    success = await group_service.add_device_to_group(group_id, device_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gruppe oder Gerät nicht gefunden")
    return MessageResponse(status="ok", message=f"Gerät {device_id} zur Gruppe {group_id} hinzugefügt")

@router.delete(
    "/{group_id}/devices/{device_id}",
    status_code=204,
    response_model=None,
    summary="Remove device from group",
)
async def remove_device_from_group(
    group_id: str,
    device_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    success = await group_service.remove_device_from_group(group_id, device_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return None

@router.post(
    "/{group_id}/move-device/{device_id}",
    response_model=MessageResponse,
    summary="Move device to group",
    description="Moves a device from its current group to a new group."
)
async def move_device_to_group(
    group_id: str,
    device_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    success = await group_service.move_device_to_group(device_id, to_group_id=group_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gerät nicht gefunden")
    return MessageResponse(status="ok", message=f"Gerät {device_id} in Gruppe {group_id} verschoben")

@router.post(
    "/{group_id}/on",
    response_model=Dict[str, bool],
    summary="Turn all devices in group on",
    description="Turns all devices in the group on."
)
async def turn_group_on(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    results = await group_service.set_group_state(group_id, on=True)
    return results

@router.post(
    "/{group_id}/off",
    response_model=Dict[str, bool],
    summary="Turn all devices in group off",
)
async def turn_group_off(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    results = await group_service.set_group_state(group_id, on=False)
    return results

@router.post(
    "/{group_id}/toggle",
    response_model=Dict[str, Optional[bool]],
    summary="Toggle all devices in group",
    description="Toggles all devices in the group on/off."
)
async def toggle_group(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    results = await group_service.toggle_group(group_id)
    return results

@router.post(
    "/{group_id}/state",
    response_model=Dict[str, bool],
    summary="Set state for all devices in group",
    description="Set the state (brightness, effect, color, etc.) for all devices in the group."
)
async def set_group_state(
    group_id: str,
    brightness: Optional[int] = Query(default=None, ge=0, le=255),
    effect: Optional[str] = Query(default=None),
    speed: Optional[int] = Query(default=None, ge=0, le=255),
    intensity: Optional[int] = Query(default=None, ge=0, le=255),
    palette: Optional[str] = Query(default=None),
    color: Optional[List[int]] = Query(default=None),
    transition: Optional[int] = Query(default=None, ge=0),
    group_service: GroupService = Depends(get_group_service),
):
    results = await group_service.set_group_state(
        group_id,
        brightness=brightness,
        effect=effect,
        speed=speed,
        intensity=intensity,
        palette=palette,
        color=color,
        transition=transition,
    )
    return results

@router.get(
    "/{group_id}/devices",
    response_model=List[DeviceInDB],
    summary="Get devices in group",
)
async def get_group_devices(
    group_id: str,
    group_service: GroupService = Depends(get_group_service),
):
    devices = await group_service.get_devices_in_group(group_id)
    return devices
