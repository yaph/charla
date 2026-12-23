"""Model client errors."""

from http import HTTPStatus


class ClientError(Exception):
    pass


def provider_error(error: Exception) -> ClientError:
    """Classify provider failures without printing response bodies, headers or URLs."""
    import httpx  # noqa: PLC0415 - error handling only
    from pydantic_ai.exceptions import UsageLimitExceeded  # noqa: PLC0415 - only provider errors need the SDK

    status = getattr(error, 'status_code', None)
    detail = str(getattr(error, 'body', None) or error).casefold()
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        detail = error.response.text.casefold()
    if isinstance(error, UsageLimitExceeded):
        return ClientError('Session request or tool limit reached. Try a smaller task.')
    if (
        isinstance(error, httpx.TimeoutException)
        or 'timeout' in type(error).__name__.lower()
        or status in (HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.GATEWAY_TIMEOUT)
    ):
        return ClientError('Model request timed out. Try again.')
    if isinstance(error, httpx.RequestError) or 'connection' in type(error).__name__.lower():
        return ClientError('Model connection failed. Check the endpoint and network.')
    if status == HTTPStatus.PAYMENT_REQUIRED or any(
        term in detail
        for term in (
            'credit balance',
            'insufficient credit',
            'billing_hard_limit',
            'out of credits',
            'insufficient_quota',
        )
    ):
        return ClientError('Credit or billing limit reached. Check the provider account.')
    if status == HTTPStatus.UNAUTHORIZED or any(
        term in detail for term in ('api_key', 'api key', 'missing credentials')
    ):
        return ClientError('Authentication failed. Check the provider API key.')
    if status == HTTPStatus.NOT_FOUND or 'model_not_found' in detail:
        return ClientError('Model or endpoint not found. Check the model name and base URL.')
    if 'rate_limit' in detail or 'rate limit' in detail or 'per minute' in detail:
        return ClientError('Rate limit reached. Wait before retrying.')
    if any(term in detail for term in ('quota', 'usage limit', 'usage_limit', 'spending limit')):
        return ClientError('Usage limit reached. Check provider quota and reset time.')
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        return ClientError('Rate or usage limit reached. Check quota before retrying.')
    if status == HTTPStatus.FORBIDDEN:
        return ClientError('Access denied. Check account and model permissions.')
    if isinstance(status, int) and status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return ClientError('Provider unavailable. Try again later.')
    return ClientError('Model request failed. Check provider, model and settings.')
