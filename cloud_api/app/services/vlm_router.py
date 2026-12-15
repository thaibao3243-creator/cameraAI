import base64
import logging
import re
import time
from typing import Optional, Tuple

import httpx
from openai import AsyncOpenAI

from ..config import settings
from ..schemas import ThreatLevel, VLMAnalysisOutput

logger = logging.getLogger(__name__)

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemma-4-31b-it",
]

OPENROUTER_MODELS = [
    "nvidia/nemotron-3.5-super-vl:free",
    "google/gemma-4-31b-it:free",
    "meta-llama/llama-4-scout:free",
]

GROQ_MODELS = [
    "meta-llama/llama-4-scout-17b-16e-instruct",
]

JSON_SCHEMA_HINT = (
    '\nTrả về duy nhất 1 JSON object hợp lệ với các khóa: '
    '{"has_human": bool, "object_types": [str], "trajectory": str, '
    '"action_description": str, "threat_level": "NONE"|"LOW"|"MEDIUM"|"HIGH", '
    '"is_false_alarm": bool, "false_alarm_reason": str|null, "confidence": float (0..1)}.'
)


class VLMRouter:
    def __init__(self):
        self.openrouter_client = AsyncOpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )
        self.groq_client = AsyncOpenAI(
            api_key=settings.GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1",
        )

    async def _analyze_gemini_rest(
        self, model_name: str, image_data: bytes, prompt: str
    ) -> VLMAnalysisOutput:
        if not settings.GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY is not configured")
        b64_img = base64.b64encode(image_data).decode("utf-8")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent?key={settings.GOOGLE_API_KEY}"
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                        {"text": prompt},
                    ]
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
            },
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        return self._parse_json(text)

    async def analyze(
        self, image_data: bytes, prompt: str, api_key: str = None
    ) -> Tuple[Optional[VLMAnalysisOutput], Optional[str], int]:
        """Chạy chuỗi fallback Gemini -> OpenRouter -> Groq và trả về (output, provider_used, latency_ms)."""
        start_time = time.time()
        full_prompt = prompt + JSON_SCHEMA_HINT

        # Tầng 1: Google Gemini API (REST)
        for model_name in GEMINI_MODELS:
            try:
                parsed = await self._analyze_gemini_rest(model_name, image_data, full_prompt)
                latency_ms = int((time.time() - start_time) * 1000)
                return parsed, model_name, latency_ms
            except Exception as e:
                logger.warning(f"Gemini ({model_name}) failed: {e}")

        # Tầng 2: OpenRouter Free Router
        for model_name in OPENROUTER_MODELS:
            try:
                parsed = await self._analyze_openai_vision(
                    self.openrouter_client, model_name, image_data, full_prompt
                )
                latency_ms = int((time.time() - start_time) * 1000)
                return parsed, f"openrouter/{model_name}", latency_ms
            except Exception as e:
                logger.warning(f"OpenRouter ({model_name}) failed: {e}")

        # Tầng 3: Groq Cloud
        for model_name in GROQ_MODELS:
            try:
                parsed = await self._analyze_openai_vision(
                    self.groq_client, model_name, image_data, full_prompt
                )
                latency_ms = int((time.time() - start_time) * 1000)
                return parsed, f"groq/{model_name}", latency_ms
            except Exception as e:
                logger.warning(f"Groq ({model_name}) failed: {e}")

        # Test mode fallback
        if settings.ENVIRONMENT == "test" or api_key == "test_key_debug":
            logger.warning("All VLM providers failed, returning mock analysis for test mode")
            latency_ms = int((time.time() - start_time) * 1000)
            mock_output = VLMAnalysisOutput(
                has_human=True,
                object_types=["person"],
                trajectory="mock_movement",
                action_description="Mock analysis: detected movement in test mode.",
                threat_level=ThreatLevel.LOW,
                is_false_alarm=False,
                false_alarm_reason=None,
                confidence=0.5,
            )
            return mock_output, "mock", latency_ms

        return None, None, int((time.time() - start_time) * 1000)

    async def _analyze_openai_vision(
        self,
        client: AsyncOpenAI,
        model_name: str,
        image_data: bytes,
        prompt: str,
    ) -> VLMAnalysisOutput:
        base64_image = base64.b64encode(image_data).decode("utf-8")
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"},
                    },
                ],
            }
        ]
        response = await client.chat.completions.create(
            model=model_name,
            messages=messages,
            temperature=0.1,
        )
        content = response.choices[0].message.content or ""
        return self._parse_json(content)

    def _parse_json(self, text: str) -> VLMAnalysisOutput:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError(f"No JSON object found in VLM response: {text[:200]}")
        return VLMAnalysisOutput.model_validate_json(match.group(0))
