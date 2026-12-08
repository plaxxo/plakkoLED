from .devices import router as devices_router
from .groups import router as groups_router
from .discovery import router as discovery_router
from .scenes import router as scenes_router

__all__ = [
    "devices_router",
    "groups_router",
    "discovery_router",
    "scenes_router",
]
