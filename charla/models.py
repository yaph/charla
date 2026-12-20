"""Model discovery for OpenAI-compatible endpoints."""

import os

import httpx


async def discover_models(provider: str) -> list[str]:
    headers: dict[str, str] = {}
    if provider == 'ollama':
        base = os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1')
    elif provider == 'openai':
        base = os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1')
        headers = {'Authorization': f'Bearer {os.getenv("OPENAI_API_KEY", "")}'}
    else:
        message = f'Model discovery is not supported for {provider}; specify a model manually.'
        raise ValueError(message)
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(f'{base.rstrip("/")}/models', headers=headers)
        response.raise_for_status()
        return sorted({item['id'] for item in response.json()['data']})
