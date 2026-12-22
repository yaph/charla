"""Load local multimodal attachments for Pydantic AI."""

from pathlib import Path

from pydantic_ai import BinaryContent

MEDIA_TYPES = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
    '.pdf': 'application/pdf',
}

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
    return BinaryContent(data=data, media_type=media_type)
