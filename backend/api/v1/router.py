from fastapi import APIRouter

from .endpoints import devices, groups, discovery, scenes

router = APIRouter(prefix="/api/v1")

router.include_router(devices.router)
router.include_router(groups.router)
router.include_router(discovery.router)
router.include_router(scenes.router)
