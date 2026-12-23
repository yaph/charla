"""Load local multimodal attachments for Pydantic AI."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic_ai import BinaryContent

MEDIA_TYPES = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
    '.pdf': 'application/pdf',
}

MAX_TEXT_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024


def load_attachment(location: str) -> BinaryContent | None:
    """Return a binary attachment, or None for URLs and ordinary text files."""
    if location.startswith(('http://', 'https://')):
        return None
    path = Path(location).expanduser()
    media_type = MEDIA_TYPES.get(path.suffix.lower())
    if media_type is None:
        return None
    with path.open('rb') as file:
        data = file.read(MAX_ATTACHMENT_BYTES + 1)
    if not data:
        message = 'Attachment is empty.'
        raise ValueError(message)
    if len(data) > MAX_ATTACHMENT_BYTES:
        message = f'Attachment exceeds the {MAX_ATTACHMENT_BYTES / 1024**2:g} MiB size limit.'
        raise ValueError(message)
    from pydantic_ai import BinaryContent  # noqa: PLC0415 - only binary attachments need the SDK

    return BinaryContent(data=data, media_type=media_type)


def check_size(size: int) -> None:
    if size > MAX_TEXT_BYTES:
        message = f'Text attachment exceeds the {MAX_TEXT_BYTES / 1024**2:g} MiB limit.'
        raise ValueError(message)


def download_text(url: str) -> tuple[bytearray, str, str]:
    import httpx  # noqa: PLC0415 - only URL attachments need HTTP

    data = bytearray()
    try:
        with httpx.stream('GET', url, follow_redirects=True) as response:
            response.raise_for_status()
            media = response.headers.get('content-type', '').partition(';')[0].strip().lower()
            if media and not (
                media.startswith('text/')
                or media.endswith(('+json', '+xml'))
                or media in ('application/json', 'application/xml', 'application/javascript', 'application/yaml')
            ):
                message = 'Remote binary attachments are unsupported. Choose a text URL.'
                raise ValueError(message)
            for block in response.iter_bytes():
                check_size(len(data) + len(block))
                data.extend(block)
            return data, response.encoding or 'utf-8', media
    except httpx.HTTPStatusError as err:
        message = f'Attachment download failed (HTTP {err.response.status_code}).'
        raise ValueError(message) from err
    except (httpx.HTTPError, httpx.InvalidURL) as err:
        message = 'Cannot download attachment. Check the URL and network connection.'
        raise ValueError(message) from err


def get_content(location: str) -> str:
    """Load bounded text, keeping attachment URLs out of error messages."""
    encoding, media = 'utf-8', ''
    data: bytes | bytearray
    if location.startswith(('http://', 'https://')):
        data, encoding, media = download_text(location)
    else:
        with Path(location).expanduser().open('rb') as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
        check_size(len(data))
    try:
        text = data.decode(encoding)
    except (UnicodeError, LookupError) as err:
        message = 'Cannot decode text attachment. Check the file encoding.'
        raise ValueError(message) from err
    if '\x00' in text:
        message = 'Binary data cannot be attached as text.'
        raise ValueError(message)
    if media in ('text/html', 'application/xhtml+xml'):
        from html2text import html2text  # noqa: PLC0415 - HTML attachments only

        text = html2text(text, baseurl=location)
        check_size(len(text.encode('utf-8')))
    if not text.strip():
        message = 'Text attachment is empty.'
        raise ValueError(message)
    return text
