"""Card G2. Safe request-body parsing. Returns (payload, error) where error is (message, http_code)."""
import json

DEFAULT_MAX_BODY = 1 * 1024 * 1024


def read_json_body(headers, rfile, max_bytes=DEFAULT_MAX_BODY):
    try:
        length = int(headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        return None, ("Invalid Content-Length.", 400)
    if length < 0:
        return None, ("Invalid Content-Length.", 400)
    if length > max_bytes:
        return None, (f"Request body is larger than {max_bytes // (1024 * 1024)} MB.", 413)
    if length == 0:
        return {}, None
    raw = rfile.read(length)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, ("Request body is not valid JSON.", 400)
    if not isinstance(payload, dict):
        return None, ("Request body must be a JSON object.", 400)
    return payload, None


def text_field(payload, key, max_len=500, required=True):
    """Return (value, error). Strips whitespace; rejects non-strings."""
    value = payload.get(key)
    if value is None and not required:
        return "", None
    if not isinstance(value, str):
        return None, f"'{key}' must be text."
    value = value.strip()
    if required and not value:
        return None, f"'{key}' is required."
    if len(value) > max_len:
        return None, f"'{key}' is too long."
    return value, None
