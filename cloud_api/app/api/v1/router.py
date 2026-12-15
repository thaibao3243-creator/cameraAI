from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from typing import Optional

from ...services.webhook_sender import WebhookSender
from ...supabase_client import get_supabase_client
from ..deps import get_user_by_api_key

router = APIRouter()


class CameraCreate(BaseModel):
    name: str
    roi_polygon: list
    sensitivity: float = 0.7
    cooldown_seconds: int = 15
    active_hours: Optional[dict] = None


class CameraUpdate(BaseModel):
    name: Optional[str] = None
    roi_polygon: Optional[list] = None
    sensitivity: Optional[float] = None
    cooldown_seconds: Optional[int] = None
    active_hours: Optional[dict] = None


class WebhookCreate(BaseModel):
    target_url: str
    secret_token: str
    min_threat_level: str = "MEDIUM"


AVAILABLE_FEATURES = [
    {"id": "cameras", "name": "Quản lý Camera & ROI", "description": "Tạo, chỉnh sửa vùng cấm ROI và xuất config.yaml", "enabled": True},
    {"id": "live_scan", "name": "Hiển thị & Quét Camera trực tiếp", "description": "Xem Webcam/Video trực tiếp kèm khung ROI và quét tự động", "enabled": True},
    {"id": "analyze_grid", "name": "Phân tích AI Lưới 3x2", "description": "Chụp 6 khung hình và phân tích hành vi qua Multi-VLM", "enabled": True},
    {"id": "events", "name": "Nhật ký Cảnh báo", "description": "Xem lịch sử sự kiện, mức độ đe dọa và ảnh bằng chứng", "enabled": True},
    {"id": "webhooks", "name": "Cấu hình & Test Webhook", "description": "Nhận cảnh báo real-time kèm chữ ký HMAC-SHA256", "enabled": True},
    {"id": "edge_config", "name": "Tải cấu hình Edge Client", "description": "Xuất nhanh config.yaml để chạy Edge Agent trên máy", "enabled": True},
]


@router.get("/auth/verify")
async def verify_api_key_features(x_api_key: str = Header(..., alias="X-API-Key")):
    user_data = await get_user_by_api_key(x_api_key)
    if not user_data:
        raise HTTPException(status_code=401, detail="Invalid API Key")

    user_id = user_data["user_id"]
    tier = "free"
    try:
        client = get_supabase_client()
        user_res = client.table("users").select("tier").eq("id", user_id).limit(1).execute()
        if user_res.data:
            tier = user_res.data[0].get("tier", "free")
    except Exception:
        pass

    return {
        "valid": True,
        "user_id": user_id,
        "tier": tier,
        "daily_quota": user_data.get("daily_quota", 200),
        "access_mode": "full_access",
        "available_features": AVAILABLE_FEATURES,
    }


async def _require_user_id(x_api_key: str) -> str:
    user_data = await get_user_by_api_key(x_api_key)
    if not user_data:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return user_data["user_id"]


@router.get("/cameras")
async def list_cameras(x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    try:
        result = client.table("cameras").select("*").eq("user_id", user_id).execute()
        return result.data or []
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.post("/cameras")
async def create_camera(data: CameraCreate, x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    camera_data = {
        "user_id": user_id,
        "name": data.name,
        "roi_polygon": data.roi_polygon,
        "sensitivity": data.sensitivity,
        "cooldown_seconds": data.cooldown_seconds,
        "active_hours": data.active_hours,
    }
    try:
        result = client.table("cameras").insert(camera_data).execute()
        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create camera")
        camera = result.data[0]
        return {"camera_id": camera["id"], "name": camera["name"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.put("/cameras/{camera_id}")
async def update_camera(camera_id: str, data: CameraUpdate, x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    client = get_supabase_client()
    try:
        result = (
            client.table("cameras")
            .update(updates)
            .eq("id", camera_id)
            .eq("user_id", user_id)
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="Camera not found")
        return result.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.delete("/cameras/{camera_id}")
async def delete_camera(camera_id: str, x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    try:
        result = (
            client.table("cameras")
            .delete()
            .eq("id", camera_id)
            .eq("user_id", user_id)
            .execute()
        )
        return {"deleted": len(result.data or []) > 0}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/webhooks")
async def list_webhooks(x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    try:
        result = client.table("webhooks").select("*").eq("user_id", user_id).execute()
        return result.data or []
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.post("/webhooks")
async def create_webhook(data: WebhookCreate, x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    webhook_data = {
        "user_id": user_id,
        "target_url": data.target_url,
        "secret_token": data.secret_token,
        "min_threat_level": data.min_threat_level,
        "is_active": True,
    }
    try:
        result = client.table("webhooks").insert(webhook_data).execute()
        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create webhook")
        webhook = result.data[0]
        return {"webhook_id": webhook["id"], "target_url": webhook["target_url"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str, x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    try:
        result = (
            client.table("webhooks")
            .delete()
            .eq("id", webhook_id)
            .eq("user_id", user_id)
            .execute()
        )
        return {"deleted": len(result.data or []) > 0}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.post("/webhooks/test")
async def test_webhook(data: WebhookCreate, x_api_key: str = Header(..., alias="X-API-Key")):
    await _require_user_id(x_api_key)
    sample_payload = {
        "event_id": "00000000-0000-0000-0000-000000000000",
        "camera_id": "test-camera",
        "timestamp": "2026-12-14T00:00:00+07:00",
        "alert": {
            "threat_level": data.min_threat_level,
            "has_human": True,
            "summary": "Test webhook từ Smart-Cam AI Platform.",
            "confidence": 0.99,
        },
        "evidence_image_url": "",
    }
    ok = await WebhookSender.send_webhook(
        data.target_url, data.secret_token, sample_payload, sample_payload["event_id"]
    )
    return {"delivered": ok}


@router.get("/events")
async def get_events(x_api_key: str = Header(..., alias="X-API-Key")):
    user_id = await _require_user_id(x_api_key)
    client = get_supabase_client()
    try:
        cameras_result = client.table("cameras").select("id").eq("user_id", user_id).execute()
        camera_ids = [cam["id"] for cam in (cameras_result.data or [])]
        if not camera_ids:
            return []

        events_result = (
            client.table("events")
            .select("*")
            .in_("camera_id", camera_ids)
            .order("created_at", desc=True)
            .limit(50)
            .execute()
        )
        return events_result.data or []
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
