import hmac
import hashlib
import httpx
import json
import logging

class WebhookSender:
    @staticmethod
    async def send_webhook(target_url: str, secret_token: str, event_payload: dict, event_id: str):
        """
        Gửi HTTP POST bất đồng bộ kèm chữ ký HMAC-SHA256, có cơ chế retry 3 lần nếu lỗi 5xx.
        """
        body_json = json.dumps(event_payload)

        # Tính chữ ký HMAC-SHA256
        signature = hmac.new(
            secret_token.encode('utf-8'),
            body_json.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-SmartCam-Event-ID": event_id,
            "X-SmartCam-Signature": f"sha256={signature}"
        }

        retries = 3
        async with httpx.AsyncClient(timeout=10.0) as client:
            for attempt in range(retries):
                try:
                    response = await client.post(target_url, content=body_json, headers=headers)
                    if response.status_code < 500:
                        # Thành công hoặc lỗi client (4xx) không cần retry
                        return True
                except Exception as e:
                    logging.error(f"Webhook attempt {attempt + 1} failed: {e}")

                # Chờ trước khi retry
                import asyncio
                await asyncio.sleep(2 * (attempt + 1))

        return False
