import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
import redis.asyncio as aioredis

from ...config import settings
from ...supabase_client import get_supabase_client

router = APIRouter(prefix="/portal", tags=["Portal & Billing"])
sepay_router = APIRouter(tags=["SePay Webhook"])

TIER_CONFIGS = {
    "free": {"name": "Free", "price": 0, "daily_quota": 200, "max_cameras": 1},
    "pro": {"name": "Pro", "price": 99000, "daily_quota": 2000, "max_cameras": 5},
    "enterprise": {"name": "Enterprise", "price": 499000, "daily_quota": 20000, "max_cameras": 999},
}

TOKEN_SECRET = (settings.SUPABASE_KEY or "smartcam_dev_secret_key").encode("utf-8")


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    if "$" not in stored:
        return False
    salt, expected_hex = stored.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def _create_session_token(user_id: str, email: str) -> str:
    payload = {
        "uid": user_id,
        "email": email,
        "exp": int(time.time()) + 86400 * 7,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    sig = hmac.new(TOKEN_SECRET, raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _decode_session_token(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if "." not in token:
        raise HTTPException(status_code=401, detail="Invalid token format")
    raw, sig = token.split(".", 1)
    expected = hmac.new(TOKEN_SECRET, raw.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=401, detail="Invalid token signature")
    payload = json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))
    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(status_code=401, detail="Token expired")
    return payload["uid"]


def _generate_api_key() -> tuple[str, str, str]:
    raw_key = "sc_live_" + secrets.token_urlsafe(24)
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    prefix = raw_key[:12] + "..."
    return raw_key, key_hash, prefix


class AuthRequest(BaseModel):
    email: str
    password: str


class GoogleLoginRequest(BaseModel):
    supabase_access_token: str


class DepositRequest(BaseModel):
    amount: int


class SubscribeRequest(BaseModel):
    tier: str


class SePayWebhookPayload(BaseModel):
    id: int | str
    gateway: Optional[str] = None
    transactionDate: Optional[str] = None
    accountNumber: Optional[str] = None
    code: Optional[str] = None
    content: Optional[str] = ""
    transferType: str
    transferAmount: int
    accumulated: Optional[int] = None
    subAccount: Optional[str] = None
    referenceCode: Optional[str] = None
    description: Optional[str] = None


@router.get("/config")
async def get_portal_public_config():
    return {
        "supabase_url": settings.SUPABASE_URL.rstrip("/"),
        "sepay_configured": bool(settings.SEPAY_ACCOUNT_NUMBER),
        "sepay_bank_code": settings.SEPAY_BANK_CODE,
        "sepay_account_name": settings.SEPAY_ACCOUNT_NAME,
    }


@router.post("/register")
async def register_user(data: AuthRequest):
    email = data.email.strip().lower()
    if not email or len(data.password) < 6:
        raise HTTPException(status_code=400, detail="Email hợp lệ và mật khẩu tối thiểu 6 ký tự")

    client = get_supabase_client()
    existing = client.table("users").select("id").eq("email", email).execute()
    if existing.data:
        raise HTTPException(status_code=409, detail="Email đã được đăng ký")

    user_id = str(uuid.uuid4())
    client.table("users").insert({
        "id": user_id,
        "email": email,
        "hashed_password": _hash_password(data.password),
        "tier": "free",
        "auth_provider": "email",
    }).execute()
    client.table("wallets").insert({"user_id": user_id, "balance": 0}).execute()

    raw_key, key_hash, prefix = _generate_api_key()
    client.table("api_keys").insert({
        "user_id": user_id,
        "key_hash": key_hash,
        "prefix": prefix,
        "is_active": True,
        "daily_quota": TIER_CONFIGS["free"]["daily_quota"],
    }).execute()

    token = _create_session_token(user_id, email)
    return {
        "access_token": token,
        "user": {"id": user_id, "email": email, "tier": "free"},
        "initial_api_key": raw_key,
    }


@router.post("/login")
async def login_user(data: AuthRequest):
    email = data.email.strip().lower()
    client = get_supabase_client()
    res = client.table("users").select("*").eq("email", email).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=401, detail="Sai email hoặc mật khẩu")

    user = res.data[0]
    if not _verify_password(data.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Sai email hoặc mật khẩu")

    w_res = client.table("wallets").select("user_id").eq("user_id", user["id"]).execute()
    if not w_res.data:
        client.table("wallets").insert({"user_id": user["id"], "balance": 0}).execute()

    token = _create_session_token(user["id"], user["email"])
    return {
        "access_token": token,
        "user": {"id": user["id"], "email": user["email"], "tier": user["tier"]},
    }


@router.post("/google-login")
async def google_oauth_login(data: GoogleLoginRequest):
    """Xác thực Supabase Google OAuth access_token, tự động tạo user/wallet/API key nếu chưa có."""
    client = get_supabase_client()
    try:
        auth_res = client.auth.get_user(data.supabase_access_token)
        g_user = getattr(auth_res, "user", None)
        if not g_user or not getattr(g_user, "email", None):
            raise HTTPException(status_code=401, detail="Google token không hợp lệ")
        email = g_user.email.strip().lower()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Xác thực Google thất bại: {str(e)}")

    u_res = client.table("users").select("*").eq("email", email).limit(1).execute()
    initial_api_key = None

    if not u_res.data:
        user_id = str(uuid.uuid4())
        client.table("users").insert({
            "id": user_id,
            "email": email,
            "hashed_password": "GOOGLE_OAUTH_ONLY",
            "tier": "free",
            "auth_provider": "google",
        }).execute()
        client.table("wallets").insert({"user_id": user_id, "balance": 0}).execute()
        raw_key, key_hash, prefix = _generate_api_key()
        client.table("api_keys").insert({
            "user_id": user_id,
            "key_hash": key_hash,
            "prefix": prefix,
            "is_active": True,
            "daily_quota": TIER_CONFIGS["free"]["daily_quota"],
        }).execute()
        initial_api_key = raw_key
        tier = "free"
    else:
        user_row = u_res.data[0]
        user_id = user_row["id"]
        tier = user_row["tier"]
        w_res = client.table("wallets").select("user_id").eq("user_id", user_id).execute()
        if not w_res.data:
            client.table("wallets").insert({"user_id": user_id, "balance": 0}).execute()

    token = _create_session_token(user_id, email)
    return {
        "access_token": token,
        "user": {"id": user_id, "email": email, "tier": tier},
        "initial_api_key": initial_api_key,
    }


@router.get("/me")
async def get_portal_profile(authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    client = get_supabase_client()

    u_res = client.table("users").select("id, email, tier, created_at").eq("id", user_id).limit(1).execute()
    if not u_res.data:
        raise HTTPException(status_code=404, detail="User not found")
    user = u_res.data[0]

    w_res = client.table("wallets").select("balance").eq("user_id", user_id).limit(1).execute()
    balance = w_res.data[0]["balance"] if w_res.data else 0

    keys_res = client.table("api_keys").select("id, prefix, is_active, daily_quota, created_at").eq("user_id", user_id).order("created_at", desc=True).execute()
    keys = keys_res.data or []

    today = datetime.now().strftime("%Y-%m-%d")
    try:
        r_conn = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        for k in keys:
            used = await r_conn.get(f"quota:{k['id']}:{today}")
            k["used_today"] = int(used) if used else 0
        await r_conn.aclose()
    except Exception:
        for k in keys:
            k["used_today"] = 0

    tx_res = client.table("transactions").select("*").eq("user_id", user_id).order("created_at", desc=True).limit(20).execute()

    return {
        "user": user,
        "balance": balance,
        "tier_configs": TIER_CONFIGS,
        "api_keys": keys,
        "transactions": tx_res.data or [],
    }


@router.post("/deposit")
async def create_deposit(data: DepositRequest, authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    if data.amount < 10000:
        raise HTTPException(status_code=400, detail="Số tiền nạp tối thiểu 10.000đ")

    client = get_supabase_client()
    payment_ref = f"SC{secrets.token_hex(4).upper()}"
    tx = {
        "user_id": user_id,
        "type": "deposit",
        "amount": data.amount,
        "status": "pending",
        "payment_ref": payment_ref,
        "description": f"Nạp tiền SePay ({payment_ref})",
    }
    res = client.table("transactions").insert(tx).execute()
    created = res.data[0]

    if settings.SEPAY_ACCOUNT_NUMBER:
        qr_url = (
            f"https://qr.sepay.vn/img?acc={quote(settings.SEPAY_ACCOUNT_NUMBER)}"
            f"&bank={quote(settings.SEPAY_BANK_CODE)}&amount={data.amount}&des={quote(payment_ref)}"
        )
    else:
        qr_url = (
            f"https://img.vietqr.io/image/{quote(settings.SEPAY_BANK_CODE)}-0000000000-compact2.png"
            f"?amount={data.amount}&addInfo={quote(payment_ref)}"
        )

    return {
        "transaction": created,
        "vietqr_url": qr_url,
        "sepay_configured": bool(settings.SEPAY_ACCOUNT_NUMBER),
    }


@router.get("/deposit/{tx_id}/status")
async def get_deposit_status(tx_id: str, authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    client = get_supabase_client()
    res = client.table("transactions").select("id, status, amount, payment_ref").eq("id", tx_id).eq("user_id", user_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    return res.data[0]


def _process_sepay_credit(payment_ref: str, transfer_amount: int, external_tx_id: str) -> dict:
    client = get_supabase_client()

    # Chống cộng trùng bằng external_tx_id
    dup = client.table("transactions").select("id").eq("external_tx_id", external_tx_id).limit(1).execute()
    if dup.data:
        return {"success": True, "message": "Already processed"}

    tx_res = client.table("transactions").select("*").eq("payment_ref", payment_ref).limit(1).execute()
    if not tx_res.data:
        return {"success": False, "message": f"Transaction ref {payment_ref} not found"}

    tx = tx_res.data[0]
    if tx["status"] == "completed":
        return {"success": True, "message": "Already completed"}

    user_id = tx["user_id"]
    w_res = client.table("wallets").select("balance").eq("user_id", user_id).limit(1).execute()
    curr_balance = w_res.data[0]["balance"] if w_res.data else 0
    new_balance = curr_balance + transfer_amount

    client.table("wallets").upsert({"user_id": user_id, "balance": new_balance}).execute()
    client.table("transactions").update({
        "status": "completed",
        "external_tx_id": external_tx_id,
    }).eq("id", tx["id"]).execute()

    return {"success": True, "balance": new_balance, "payment_ref": payment_ref}


@sepay_router.post("/webhooks/sepay")
async def sepay_webhook(
    payload: SePayWebhookPayload,
    authorization: Optional[str] = Header(None),
):
    """Nhận webhook biến động số dư từ SePay (Authorization: Apikey <SEPAY_API_KEY>)."""
    if settings.SEPAY_API_KEY:
        expected = f"Apikey {settings.SEPAY_API_KEY}"
        if not authorization or not hmac.compare_digest(authorization.strip(), expected):
            raise HTTPException(status_code=401, detail="Invalid SePay Apikey")

    if payload.transferType != "in" or payload.transferAmount <= 0:
        return {"success": True, "ignored": True}

    search_text = f"{payload.code or ''} {payload.content or ''} {payload.description or ''}".upper()
    match = re.search(r"\bSC[A-F0-9]{8}\b", search_text)
    if not match:
        return {"success": True, "ignored": True, "reason": "No SmartCam payment_ref found"}

    payment_ref = match.group(0)
    return _process_sepay_credit(payment_ref, payload.transferAmount, str(payload.id))


@router.post("/deposit/{tx_id}/simulate-sepay")
async def simulate_sepay_deposit(tx_id: str, authorization: Optional[str] = Header(None)):
    """Giả lập webhook SePay cho môi trường dev/localhost."""
    if settings.ENVIRONMENT == "production":
        raise HTTPException(status_code=403, detail="Simulation disabled in production")

    user_id = _decode_session_token(authorization)
    client = get_supabase_client()
    tx_res = client.table("transactions").select("*").eq("id", tx_id).eq("user_id", user_id).limit(1).execute()
    if not tx_res.data:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    tx = tx_res.data[0]
    return _process_sepay_credit(tx["payment_ref"], tx["amount"], f"SIM-{secrets.token_hex(4).upper()}")


@router.post("/subscribe")
async def subscribe_tier(data: SubscribeRequest, authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    tier_key = data.tier.lower()
    if tier_key not in TIER_CONFIGS:
        raise HTTPException(status_code=400, detail="Gói tier không hợp lệ")

    cfg = TIER_CONFIGS[tier_key]
    client = get_supabase_client()

    w_res = client.table("wallets").select("balance").eq("user_id", user_id).limit(1).execute()
    curr_balance = w_res.data[0]["balance"] if w_res.data else 0
    if curr_balance < cfg["price"]:
        raise HTTPException(status_code=400, detail="Số dư ví không đủ. Vui lòng nạp thêm tiền!")

    new_balance = curr_balance - cfg["price"]
    client.table("wallets").upsert({"user_id": user_id, "balance": new_balance}).execute()
    client.table("users").update({"tier": tier_key}).eq("id", user_id).execute()
    client.table("api_keys").update({"daily_quota": cfg["daily_quota"]}).eq("user_id", user_id).execute()

    if cfg["price"] > 0:
        client.table("transactions").insert({
            "user_id": user_id,
            "type": "subscription",
            "amount": -cfg["price"],
            "status": "completed",
            "payment_ref": f"SUB-{secrets.token_hex(4).upper()}",
            "description": f"Đăng ký gói {cfg['name']} (30 ngày)",
        }).execute()

    expires_at = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    client.table("subscriptions").insert({
        "user_id": user_id,
        "tier": tier_key,
        "price_paid": cfg["price"],
        "expires_at": expires_at,
        "is_active": True,
    }).execute()

    return {"tier": tier_key, "daily_quota": cfg["daily_quota"], "balance": new_balance, "expires_at": expires_at}


@router.post("/keys")
async def create_new_api_key(authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    client = get_supabase_client()

    u_res = client.table("users").select("tier").eq("id", user_id).limit(1).execute()
    tier = u_res.data[0]["tier"] if u_res.data else "free"
    quota = TIER_CONFIGS.get(tier, TIER_CONFIGS["free"])["daily_quota"]

    raw_key, key_hash, prefix = _generate_api_key()
    res = client.table("api_keys").insert({
        "user_id": user_id,
        "key_hash": key_hash,
        "prefix": prefix,
        "is_active": True,
        "daily_quota": quota,
    }).execute()
    return {"api_key": raw_key, "record": res.data[0]}


@router.delete("/keys/{key_id}")
async def revoke_api_key(key_id: str, authorization: Optional[str] = Header(None)):
    user_id = _decode_session_token(authorization)
    client = get_supabase_client()
    res = client.table("api_keys").delete().eq("id", key_id).eq("user_id", user_id).execute()
    return {"deleted": len(res.data or []) > 0}
