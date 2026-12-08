from fastapi import APIRouter, Depends, HTTPException
from typing import List, Dict, Any

from services.discovery_service import DiscoveryService
from services.device_service import DeviceService
from adapters.discovery_adapter import get_discovery_adapter
from adapters.wled_adapter import WLEDAdapter
from database import get_db
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/discovery", tags=["discovery"])

_wled_adapter = WLEDAdapter()


def get_discovery_service(
    db: AsyncSession = Depends(get_db),
) -> DiscoveryService:
    import main as main_module

    global_service = main_module.get_discovery_service()
    if global_service is not None:
        return global_service

    discovery_adapter = get_discovery_adapter()
    device_service = DeviceService(db, _wled_adapter)
    return DiscoveryService(discovery_adapter, device_service, _wled_adapter)

@router.post(
    "/scan",
    summary="Trigger device discovery scan",
    description="Performs a manual scan for WLED devices on the local network using mDNS."
)
async def scan_devices(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        results = await discovery_service.manual_scan()
        return {
            "status": "ok",
            "found_devices": results,
            "count": len(results),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Discovery-Scan fehlgeschlagen: {e}",
        )

@router.post(
    "/rescan",
    summary="Force full device rescan",
    description="Performs a full rescan, marking all known devices as offline first."
)
async def rescan_devices(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        results = await discovery_service.force_rescan()
        return {
            "status": "ok",
            "found_devices": results,
            "count": len(results),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Vollständiger Rescan fehlgeschlagen: {e}",
        )

@router.get(
    "/devices",
    summary="Get discovered devices",
    description="Returns the list of currently discovered devices (not persisted in database)."
)
async def get_discovered_devices(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        devices = await discovery_service.discovery_adapter.get_discovered_devices()
        return {
            "devices": [d.to_dict() for d in devices],
            "count": len(devices),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Gefundene Geräte konnten nicht geladen werden: {e}",
        )

@router.get(
    "/stats",
    summary="Get discovery statistics",
    description="Returns statistics about the discovery service and current state."
)
async def get_discovery_stats(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        stats = await discovery_service.get_discovery_stats()
        return {
            "status": "ok",
            "statistics": stats,
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Discovery-Statistiken konnten nicht geladen werden: {e}",
        )

@router.get(
    "/status",
    summary="Get discovery service status",
    description="Returns whether the discovery service is currently running."
)
async def get_discovery_status(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    return {
        "running": discovery_service.is_running(),
        "scan_interval": discovery_service._scan_interval,
    }

@router.post(
    "/start",
    summary="Start discovery service",
    description="Starts the background discovery service if not already running."
)
async def start_discovery(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        success = await discovery_service.start()
        if success:
            return {"status": "ok", "message": "Discovery service started"}
        else:
            raise HTTPException(
                status_code=500,
                detail="Discovery-Dienst konnte nicht gestartet werden",
            )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Discovery konnte nicht gestartet werden: {e}",
        )

@router.post(
    "/stop",
    summary="Stop discovery service",
    description="Stops the background discovery service."
)
async def stop_discovery(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        await discovery_service.stop()
        return {"status": "ok", "message": "Discovery service stopped"}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Discovery konnte nicht gestoppt werden: {e}",
        )

@router.post(
    "/restart",
    summary="Restart discovery service",
    description="Restarts the discovery service (stop then start)."
)
async def restart_discovery(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        success = await discovery_service.restart()
        if success:
            return {"status": "ok", "message": "Discovery service restarted"}
        else:
            raise HTTPException(
                status_code=500,
                detail="Discovery-Dienst konnte nicht neu gestartet werden",
            )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Discovery konnte nicht neu gestartet werden: {e}",
        )

@router.post(
    "/refresh/{device_id}",
    summary="Refresh device information",
    description="Refreshes the information for a specific device from the WLED device."
)
async def refresh_device_info(
    device_id: str,
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        success = await discovery_service.refresh_device(device_id)
        if success:
            return {"status": "ok", "message": f"Device {device_id} refreshed"}
        else:
            raise HTTPException(
                status_code=404,
                detail=f"Gerät {device_id} nicht gefunden oder Aktualisierung fehlgeschlagen",
            )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Gerät konnte nicht aktualisiert werden: {e}",
        )

@router.post(
    "/refresh-all",
    summary="Refresh all device information",
    description="Refreshes information for all known devices."
)
async def refresh_all_devices(
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        results = await discovery_service.refresh_all_devices()
        success_count = sum(1 for v in results.values() if v)
        return {
            "status": "ok",
            "results": results,
            "success_count": success_count,
            "total_count": len(results),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Geräte konnten nicht aktualisiert werden: {e}",
        )

@router.get(
    "/check/{device_id}",
    summary="Check device connection",
    description="Checks if a device is currently connected and reachable."
)
async def check_device_connection(
    device_id: str,
    discovery_service: DiscoveryService = Depends(get_discovery_service),
):
    try:
        reachable = await discovery_service.check_device_connection(device_id)
        return {
            "device_id": device_id,
            "reachable": reachable,
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Geräteverbindung konnte nicht geprüft werden: {e}",
        )
