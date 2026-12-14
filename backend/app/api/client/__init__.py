from fastapi import APIRouter
from .routes import router as routes

router = APIRouter(prefix="/v1", tags=["客户端"])
router.include_router(routes)

from .workspace import router as workspace_router
router.include_router(workspace_router)

from .services import router as services_router
router.include_router(services_router)
