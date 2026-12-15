import asyncio
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, File, Form, Header, HTTPException, UploadFile

from ...config import settings
from ...schemas import AnalyzeGridResponse, ThreatLevel
from ...services.cooldown import CooldownManager
from ...services.grid_prefilter import GridPreFilter
from ...services.prompt_builder import get_system_prompt
from ...services.storage import StorageService
from ...services.vlm_router import VLMRouter
from ...services.webhook_sender import WebhookSender
from ...services.ws_manager import alert_ws_manager
from ...supabase_client import get_supabase_client
from ..deps import get_user_by_api_key

logger = logging.getLogger(__name__)
router = APIRouter()
vlm_router = VLMRouter()
cooldown_manager = CooldownManager()
grid_prefilter = GridPreFilter()

THREAT_RANK = {
    "NONE": 0,
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}


@router.post("/analyze/grid", response_model=AnalyzeGridResponse)
async def analyze_grid(
    background_tasks: BackgroundTasks,
    image: UploadFile = File(...),
    camera_id: str = Form(None),
    frame_interval_sec: float = Form(0.6),
    context_note: str = Form(None),
    force_ai: bool = Form(False),
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    user_data = await get_user_by_api_key(x_api_key)
    if not user_data:
        raise HTTPException(status_code=401, detail="Invalid API Key")

    user_id = user_data.get("user_id")
    key_id = user_data.get("id")
    daily_quota = user_data.get("daily_quota") or 200

    # Kiểm tra hạn mức daily_quota trên Redis
    try:
        today_str = datetime.now().strftime("%Y-%m-%d")
        quota_key = f"quota:{key_id}:{today_str}"
        current_count = await cooldown_manager.redis.incr(quota_key)
        if current_count == 1:
            await cooldown_manager.redis.expire(quota_key, 86400)
        if current_count > daily_quota:
            raise HTTPException(
                status_code=429,
                detail=f"Vượt giới hạn {daily_quota} lượt/ngày của gói hiện tại. Vui lòng nâng cấp Tier trên Web Portal.",
            )
    except HTTPException:
        raise
    except Exception as quota_err:
        logger.warning(f"Redis quota check skipped: {quota_err}")
    image_bytes = await image.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty image file")

    # Lấy thông tin camera (roi_polygon, cooldown_seconds) trước để chạy Server Pre-filter
    cam_info = None
    roi_polygon = None
    if camera_id:
        try:
            client = get_supabase_client()
            camera_check = (
                client.table("cameras")
                .select("id, user_id, cooldown_seconds, roi_polygon")
                .eq("id", camera_id)
                .eq("user_id", user_id)
                .execute()
            )
            if camera_check.data:
                cam_info = camera_check.data[0]
                roi_polygon = cam_info.get("roi_polygon")
        except Exception as cam_err:
            logger.warning(f"Failed to fetch camera {camera_id} before prefilter: {cam_err}")

    vlm_result = None
    provider_used = None
    latency_ms = 0

    if not force_ai:
        should_call_vlm, pre_result, pre_provider, pre_ms = await asyncio.to_thread(
            grid_prefilter.evaluate,
            image_bytes,
            roi_polygon=roi_polygon,
            context_note=context_note,
        )
        if not should_call_vlm and pre_result is not None:
            vlm_result = pre_result
            provider_used = pre_provider
            latency_ms = pre_ms

    if vlm_result is None:
        prompt = get_system_prompt(frame_interval_sec)
        if context_note:
            prompt += f" Ngữ cảnh bổ sung: {context_note}"

        vlm_result, provider_used, latency_ms = await vlm_router.analyze(
            image_bytes, prompt, x_api_key
        )
        if not vlm_result:
            raise HTTPException(status_code=500, detail="VLM analysis failed across all providers")

    event_id = str(uuid.uuid4())
    grid_image_path = await StorageService.save_grid_image(image_bytes, event_id)
    evidence_url = f"{settings.BASE_URL.rstrip('/')}{grid_image_path}"

    threat_str = vlm_result.threat_level.value
    is_intrusion = (
        vlm_result.threat_level in (ThreatLevel.MEDIUM, ThreatLevel.HIGH)
        and not vlm_result.is_false_alarm
    )

    cooldown_suppressed = False
    webhook_dispatched = False

    if camera_id and cam_info:
        try:
            client = get_supabase_client()
            cooldown_sec = cam_info.get("cooldown_seconds") or 15

            # Kiểm tra cooldown nếu có mức đe dọa > NONE
            if THREAT_RANK.get(threat_str, 0) > 0:
                try:
                    cooldown_suppressed = await cooldown_manager.check_and_set_cooldown(
                        camera_id, threat_str, cooldown_sec
                    )
                except Exception as redis_err:
                    logger.error(f"Redis cooldown error (continuing without cooldown): {redis_err}")

            event_data = {
                "id": event_id,
                "camera_id": camera_id,
                "threat_level": threat_str,
                "detected_objects": vlm_result.object_types,
                "action_summary": vlm_result.action_description,
                "is_intrusion": is_intrusion,
                "confidence": vlm_result.confidence,
                "provider_used": provider_used,
                "latency_ms": latency_ms,
                "grid_image_url": grid_image_path,
            }
            client.table("events").insert(event_data).execute()

            # Bắn webhook nếu không bị cooldown và đạt ngưỡng
            if not cooldown_suppressed and THREAT_RANK.get(threat_str, 0) > 0:
                webhooks_res = (
                    client.table("webhooks")
                    .select("target_url, secret_token, min_threat_level")
                    .eq("user_id", user_id)
                    .eq("is_active", True)
                    .execute()
                )
                payload = {
                    "event_id": event_id,
                    "camera_id": camera_id,
                    "timestamp": datetime.now(timezone.utc).astimezone().isoformat(),
                    "alert": {
                        "threat_level": threat_str,
                        "has_human": vlm_result.has_human,
                        "summary": vlm_result.action_description,
                        "confidence": vlm_result.confidence,
                    },
                    "evidence_image_url": evidence_url,
                }
                for wh in webhooks_res.data or []:
                    min_rank = THREAT_RANK.get(wh.get("min_threat_level", "MEDIUM"), 2)
                    if THREAT_RANK.get(threat_str, 0) >= min_rank:
                        background_tasks.add_task(
                            WebhookSender.send_webhook,
                            wh["target_url"],
                            wh["secret_token"],
                            payload,
                            event_id,
                        )
                        webhook_dispatched = True

                # Đẩy cảnh báo real-time qua WebSocket tới Desktop / Android App
                if THREAT_RANK.get(threat_str, 0) >= 2:
                    background_tasks.add_task(
                        alert_ws_manager.broadcast_to_user,
                        user_id,
                        payload,
                    )
        except Exception as e:
            logger.error(f"Failed to process camera/event/webhook for {camera_id}: {e}")

    return AnalyzeGridResponse(
        **vlm_result.model_dump(),
        event_id=event_id,
        provider_used=provider_used,
        latency_ms=latency_ms,
        grid_image_url=grid_image_path,
        webhook_dispatched=webhook_dispatched,
        cooldown_suppressed=cooldown_suppressed,
    )
