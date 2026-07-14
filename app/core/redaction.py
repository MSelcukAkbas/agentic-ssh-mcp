import copy
from typing import Any

_REDACTED_KEYS = {"password", "passwd", "secret", "token"}


def redact_input(data: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-copy of data with sensitive fields masked."""
    result = copy.copy(data)
    for key in list(result.keys()):
        if key.lower() in _REDACTED_KEYS and result[key] is not None:
            result[key] = "***"
    return result
