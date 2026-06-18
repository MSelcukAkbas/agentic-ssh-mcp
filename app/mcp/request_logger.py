"""
Helper that wraps every MCP tool call with request_log persistence.
Usage:

    async with log_request(repo, "tool_name", redacted_input) as tracker:
        result = await do_work()
        tracker.set_response(result)
    return result
"""

import json
import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from app.core.redaction import redact_input
from app.db.repository import Repository

logger = logging.getLogger(__name__)


class _Tracker:
    def __init__(self) -> None:
        self._response: Optional[dict[str, Any]] = None

    def set_response(self, data: dict[str, Any]) -> None:
        self._response = data

    @property
    def response(self) -> Optional[dict[str, Any]]:
        return self._response


@asynccontextmanager
async def log_request(repo: Repository, tool_name: str, raw_input: dict[str, Any]):
    safe_input = redact_input(raw_input)
    tracker = _Tracker()
    error_msg: Optional[str] = None
    success = True
    try:
        yield tracker
    except Exception as exc:
        success = False
        error_msg = str(exc)
        logger.exception("Tool '%s' raised an exception", tool_name)
        raise
    finally:
        try:
            await repo.log_request(
                tool_name=tool_name,
                input_data=safe_input,
                response_data=tracker.response,
                success=success,
                error_message=error_msg,
            )
        except Exception:
            logger.exception("Failed to write request_log for tool '%s'", tool_name)
