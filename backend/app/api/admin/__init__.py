from fastapi import APIRouter
from .auth import admin_router as auth_router
from .dashboard import admin_router as dashboard_router
from .customers import admin_router as customers_router
from .accounts import admin_router as accounts_router
from .orders import admin_router as orders_router
from .points import admin_router as points_router
from .system import admin_router as system_router
from .pool import admin_router as pool_router

admin_router = APIRouter(prefix="/admin", tags=["管理后台"])
admin_router.include_router(auth_router)
admin_router.include_router(dashboard_router)
admin_router.include_router(customers_router)
admin_router.include_router(accounts_router)
admin_router.include_router(orders_router)
admin_router.include_router(points_router)
admin_router.include_router(system_router)
admin_router.include_router(pool_router)

from .operations import admin_router as operations_router
admin_router.include_router(operations_router)

from .services import admin_router as services_router
admin_router.include_router(services_router)

from .business import admin_router as business_router
admin_router.include_router(business_router)

from .membership import admin_router as membership_router
admin_router.include_router(membership_router)
