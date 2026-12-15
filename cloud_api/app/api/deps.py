import hashlib
import secrets
from datetime import datetime
from ..supabase_client import verify_api_key_supabase, get_user_by_api_key_supabase

def generate_api_key():
    prefix = "sc_live_"
    key = prefix + secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    return key, key_hash

async def verify_api_key(api_key: str) -> bool:
    """Verify API key using Supabase REST API."""
    return await verify_api_key_supabase(api_key)

async def get_user_by_api_key(api_key: str):
    """Get user info by API key using Supabase REST API."""
    if not api_key:
        return None
    return await get_user_by_api_key_supabase(api_key)
