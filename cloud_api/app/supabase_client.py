from supabase import create_client, Client
from .config import settings
import logging

logger = logging.getLogger(__name__)

# Supabase client using REST API (Project URL + Service Role Key or Anon Key)
# We need to get the service role key from environment or use anon key
# For now, we'll construct the client with project URL and API key

# The SUPABASE_URL format: https://krjyyrxmbhmpmmgtgfhz.supabase.co
# We'll need a SUPABASE_SERVICE_KEY or SUPABASE_ANON_KEY
# For now, using the GOOGLE_API_KEY env var name to store the Supabase key
# (will be updated in .env)

_supabase_client: Client | None = None


def get_supabase_client() -> Client:
    """Get or create Supabase client."""
    global _supabase_client
    if _supabase_client is None:
        # Load trực tiếp từ settings để chắc chắn
        supabase_url = settings.SUPABASE_URL
        supabase_key = settings.SUPABASE_KEY

        logger.info(f"DEBUG: Supabase URL: {supabase_url}")
        logger.info(f"DEBUG: Supabase Key len: {len(supabase_key)}")

        _supabase_client = create_client(supabase_url, supabase_key)
    return _supabase_client


async def verify_api_key_supabase(api_key: str) -> bool:
    """Verify API key using Supabase REST API."""
    import hashlib
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    client = get_supabase_client()
    try:
        result = client.table("api_keys").select("id").eq("key_hash", key_hash).eq("is_active", True).execute()
        return len(result.data) > 0
    except Exception as e:
        logger.error(f"Supabase verify_api_key error: {e}")
        return False


async def get_user_by_api_key_supabase(api_key: str):
    """Get user info by API key."""
    import hashlib
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    client = get_supabase_client()
    try:
        result = client.table("api_keys").select("user_id, id, daily_quota").eq("key_hash", key_hash).eq("is_active", True).execute()
        if result.data:
            return result.data[0]
        return None
    except Exception as e:
        logger.error(f"Supabase get_user_by_api_key error: {e}")
        return None