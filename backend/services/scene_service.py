import logging
from typing import List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.schemas import SceneCreate, SceneUpdate, SceneInDB
from models.db_models import DBScene

logger = logging.getLogger(__name__)

DEFAULT_SCENE_NAME = "default"


class SceneService:
    """
    Service for managing scenes.

    Provides:
    - CRUD operations for scenes
    - Default scene access (auto-created on first request)

    Attributes:
        db: Async database session
    """

    def __init__(self, db_session: AsyncSession):
        self.db = db_session

    async def get_all(self) -> List[SceneInDB]:
        result = await self.db.execute(select(DBScene).order_by(DBScene.name))
        scenes = result.scalars().all()
        return [SceneInDB.model_validate(s, from_attributes=True) for s in scenes]

    async def get_by_id(self, scene_id: UUID | str) -> Optional[SceneInDB]:
        result = await self.db.execute(
            select(DBScene).where(DBScene.id == str(scene_id))
        )
        scene = result.scalar_one_or_none()
        if scene is None:
            return None
        return SceneInDB.model_validate(scene, from_attributes=True)

    async def get_default(self) -> SceneInDB:
        result = await self.db.execute(
            select(DBScene).where(DBScene.name == DEFAULT_SCENE_NAME)
        )
        scene = result.scalar_one_or_none()
        if scene is None:
            scene = DBScene(name=DEFAULT_SCENE_NAME, data={})
            self.db.add(scene)
            await self.db.commit()
            await self.db.refresh(scene)
            logger.info("Created default scene")
        return SceneInDB.model_validate(scene, from_attributes=True)

    async def create(self, scene: SceneCreate) -> SceneInDB:
        existing = await self.db.execute(
            select(DBScene).where(DBScene.name == scene.name)
        )
        if existing.scalar_one_or_none() is not None:
            raise ValueError(f"Szene mit dem Namen '{scene.name}' existiert bereits")

        db_scene = DBScene(name=scene.name, data=scene.data)
        self.db.add(db_scene)
        await self.db.commit()
        await self.db.refresh(db_scene)
        logger.info(f"Created scene: {db_scene.name} ({db_scene.id})")
        return SceneInDB.model_validate(db_scene, from_attributes=True)

    async def update(
        self, scene_id: UUID | str, scene: SceneUpdate
    ) -> Optional[SceneInDB]:
        result = await self.db.execute(
            select(DBScene).where(DBScene.id == str(scene_id))
        )
        db_scene = result.scalar_one_or_none()
        if db_scene is None:
            return None

        if scene.name is not None:
            db_scene.name = scene.name
        if scene.data is not None:
            db_scene.data = scene.data
        await self.db.commit()
        await self.db.refresh(db_scene)
        return SceneInDB.model_validate(db_scene, from_attributes=True)

    async def update_default(self, scene: SceneUpdate) -> SceneInDB:
        default = await self.get_default()
        updated = await self.update(default.id, scene)
        assert updated is not None
        return updated

    async def delete(self, scene_id: UUID | str) -> bool:
        result = await self.db.execute(
            select(DBScene).where(DBScene.id == str(scene_id))
        )
        db_scene = result.scalar_one_or_none()
        if db_scene is None:
            return False
        await self.db.delete(db_scene)
        await self.db.commit()
        logger.info(f"Deleted scene: {db_scene.id}")
        return True
