"""Production entry point: API routes first, admin SPA at the root."""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from app.main import app


class AdminSPA(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            # Missing API/assets must stay 404, never masquerade as HTML.
            if (exc.status_code != 404 or scope['method'] not in {'GET', 'HEAD'}
                    or path.split('/')[0] in {'admin', 'v1', 'health', 'assets'}
                    or '.' in Path(path).name):
                raise
            return FileResponse(Path(self.directory) / 'index.html')


app.mount('/', AdminSPA(directory=os.environ['ADMIN_DIST'], html=True), name='admin-ui')
