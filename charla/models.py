"""Model discovery for OpenAI-compatible endpoints."""

import os

import httpx

from charla import config

MODEL_DISCOVERY_TIMEOUT = 15


async def discover_models(provider: str) -> list[str]:
    base = config.provider_base_url(provider)
    headers: dict[str, str] = {}
    if provider == config.OPENAI:
        headers = {'Authorization': f'Bearer {os.getenv("OPENAI_API_KEY", "")}'}
    async with httpx.AsyncClient(timeout=MODEL_DISCOVERY_TIMEOUT) as client:
        response = await client.get(f'{base}/models', headers=headers)
        response.raise_for_status()
        return sorted({item['id'] for item in response.json()['data']})
