"""Model discovery for OpenAI-compatible endpoints."""

import os

from charla import config
from charla.client import ClientError, provider_error

MODEL_DISCOVERY_TIMEOUT = 15


async def discover_models(provider: str) -> list[str]:
    import httpx  # noqa: PLC0415 - only used for discovery

    base = config.provider_base_url(provider)
    headers: dict[str, str] = {}
    if provider == config.OPENAI:
        key = os.getenv('OPENAI_API_KEY')
        if not key:
            message = 'Set OPENAI_API_KEY to discover OpenAI models.'
            raise ClientError(message)
        headers = {'Authorization': f'Bearer {key}'}
    try:
        async with httpx.AsyncClient(timeout=MODEL_DISCOVERY_TIMEOUT) as client:
            response = await client.get(f'{base}/models', headers=headers)
            response.raise_for_status()
            return sorted({item['id'] for item in response.json()['data']})
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError) as err:
        raise provider_error(err) from err
