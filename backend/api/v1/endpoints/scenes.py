from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from sqlalchemy.ext.asyncio import AsyncSession

from models.schemas import (
    SceneCreate,
    SceneUpdate,
    SceneInDB,
    MessageResponse,
)
from services.scene_service import SceneService
from database import get_db

router = APIRouter(prefix="/scenes", tags=["scenes"])


def get_scene_service(db: AsyncSession = Depends(get_db)) -> SceneService:
    return SceneService(db)

@router.get(
    "/default",
    response_model=SceneInDB,
    summary="Get default scene",
    description="Returns the default scene, creating it on first access.",
)
async def get_default_scene(
    service: SceneService = Depends(get_scene_service),
):
    return await service.get_default()

@router.put(
    "/default",
    response_model=SceneInDB,
    summary="Update default scene",
    description="Updates the default scene document (auto-created on first access).",
)
async def update_default_scene(
    scene: SceneUpdate,
    service: SceneService = Depends(get_scene_service),
):
    return await service.update_default(scene)

@router.get(
    "/",
    response_model=List[SceneInDB],
    summary="List scenes",
    description="Returns all scenes.",
)
async def list_scenes(service: SceneService = Depends(get_scene_service)):
    return await service.get_all()

@router.post(
    "/",
    response_model=SceneInDB,
    status_code=status.HTTP_201_CREATED,
    summary="Create scene",
    description="Creates a new scene.",
)
async def create_scene(
    scene: SceneCreate,
    service: SceneService = Depends(get_scene_service),
):
    try:
        return await service.create(scene)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

@router.get(
    "/{scene_id}",
    response_model=SceneInDB,
    summary="Get scene",
    description="Returns a scene by its ID.",
)
async def get_scene(
    scene_id: UUID,
    service: SceneService = Depends(get_scene_service),
):
    scene = await service.get_by_id(scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    return scene

@router.put(
    "/{scene_id}",
    response_model=SceneInDB,
    summary="Update scene",
    description="Updates a scene by its ID.",
)
async def update_scene(
    scene_id: UUID,
    scene: SceneUpdate,
    service: SceneService = Depends(get_scene_service),
):
    updated = await service.update(scene_id, scene)
    if updated is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    return updated

@router.delete(
    "/{scene_id}",
    response_model=MessageResponse,
    summary="Delete scene",
    description="Deletes a scene by its ID.",
)
async def delete_scene(
    scene_id: UUID,
    service: SceneService = Depends(get_scene_service),
):
    deleted = await service.delete(scene_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Scene not found")
    return MessageResponse(status="ok", message="Szene gelöscht")
