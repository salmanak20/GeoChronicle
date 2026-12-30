from fastapi import APIRouter

from app.api.routes.ai import router as ai_router
from app.api.routes.content import router as content_router
from app.api.routes.generation import router as generation_router
from app.api.routes.geo import router as geo_router
from app.api.routes.health import router as health_router
from app.api.routes.production import router as production_router
from app.api.routes.projects import router as projects_router
from app.api.routes.system import router as system_router
from app.api.routes.templates import router as templates_router

router = APIRouter(prefix="/api/v1")
router.include_router(health_router, tags=["health"])
router.include_router(projects_router)
router.include_router(content_router, tags=["content intelligence"])
router.include_router(geo_router)
router.include_router(production_router)
router.include_router(generation_router)
router.include_router(ai_router)
router.include_router(system_router)
router.include_router(templates_router)
