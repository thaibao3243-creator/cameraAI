import os
import sys
import traceback

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from cloud_api.app.main import app  # noqa: E402, F401
except Exception:
    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse

    _err = traceback.format_exc()
    app = FastAPI()

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
    def _startup_error(path: str = ""):
        return PlainTextResponse(_err, status_code=500)
