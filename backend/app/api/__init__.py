"""HTTP entry points; business logic lives outside the API packages."""
from .client import router
from .admin import admin_router
# Compatibility exports for existing integrations and tests.
from .serializers import task_dict, task_config_data
from app.database import get_db

__all__ = ["router", "admin_router", "task_dict", "task_config_data", "get_db"]
