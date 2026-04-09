import os
import re
from urllib.parse import quote


def sanitize_filename(filename: str) -> str:
    filename = os.path.basename(filename)
    filename = re.sub(r"[\x00-\x1f\x7f/\\]", "", filename)
    filename = filename.strip(". ")
    return filename[:255] if filename else "unnamed"


def content_disposition(filename: str) -> str:
    return f"inline; filename*=UTF-8''{quote(filename)}"
