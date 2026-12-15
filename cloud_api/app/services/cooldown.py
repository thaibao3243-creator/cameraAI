import redis.asyncio as aioredis
from ..config import settings

class CooldownManager:
    def __init__(self):
        self.redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

    async def check_and_set_cooldown(self, camera_id: str, threat_level: str, cooldown_seconds: int = 15) -> bool:
        """
        Kiểm tra xem camera và mức độ đe dọa này có đang trong thời gian cooldown hay không.
        Nếu có -> Trả về True (nghĩa là đang bị cooldown, không bắn webhook).
        Nếu không -> Set key cooldown mới và trả về False (được phép bắn webhook).
        """
        key = f"cooldown:{camera_id}:{threat_level}"
        exists = await self.redis.get(key)
        if exists:
            return True # Đang trong thời gian cooldown

        # Set cooldown với thời gian hết hạn (EX)
        await self.redis.set(key, "1", ex=cooldown_seconds)
        return False # Không bị cooldown, cho phép gửi webhook
