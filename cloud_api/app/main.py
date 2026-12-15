from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Query
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from .api.v1.analyze import router as analyze_router
from .api.v1.router import router as management_router
from .api.v1.auth_billing import router as portal_router, sepay_router
from .api.deps import get_user_by_api_key
from .services.ws_manager import alert_ws_manager
import os

app = FastAPI(title="Smart-Cam AI Platform", version="1.0.0")

# Cấu hình CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount thư mục static để phục vụ giao diện Dashboard và ảnh bằng chứng
static_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../static"))
if not os.path.exists(static_dir):
    try:
        os.makedirs(static_dir, exist_ok=True)
    except OSError:
        pass


@app.get("/static/dashboard.html")
@app.get("/dashboard")
def serve_dashboard():
    return FileResponse(
        os.path.join(static_dir, "dashboard.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/portal")
@app.get("/static/portal.html")
def serve_portal():
    return FileResponse(
        os.path.join(static_dir, "portal.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/app")
@app.get("/static/app.html")
def serve_mobile_app():
    return FileResponse(
        os.path.join(static_dir, "app.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/static/events/{date_str}/{file_name}")
def serve_event_image(date_str: str, file_name: str):
    safe_date = os.path.basename(date_str)
    safe_file = os.path.basename(file_name)
    for base in (os.path.join(static_dir, "events"), "/tmp/events"):
        candidate = os.path.join(base, safe_date, safe_file)
        if os.path.isfile(candidate):
            return FileResponse(candidate)
    raise HTTPException(status_code=404, detail="Event image not found")


app.mount("/static", StaticFiles(directory=static_dir), name="static")

app.include_router(analyze_router, prefix="/api/v1")
app.include_router(management_router, prefix="/api/v1")
app.include_router(portal_router, prefix="/api/v1")
app.include_router(sepay_router, prefix="/api/v1")


@app.websocket("/api/v1/ws/alerts")
async def websocket_alerts(websocket: WebSocket, api_key: str = Query(...)):
    user_data = await get_user_by_api_key(api_key)
    if not user_data:
        await websocket.close(code=1008)
        return
    user_id = user_data["user_id"]
    await alert_ws_manager.connect(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        alert_ws_manager.disconnect(user_id, websocket)


@app.get("/")
def root():
    return {
        "message": "Smart-Cam AI Platform API is running.",
        "portal": "/portal",
        "dashboard": "/dashboard",
        "mobile_app": "/app",
    }
