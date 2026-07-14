from typing import Any, Optional

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from app.core.models import SummaryMode, SummaryRequest
from app.mcp.request_logger import log_request


class SummaryOptions(BaseModel):
    enabled: bool = True
    mode: SummaryMode = SummaryMode.BASIC


def register(mcp: FastMCP, job_manager, repo) -> None:

    @mcp.tool
    async def ssh_execute(
        host: str,
        username: str,
        command: str,
        password: Optional[str] = None,
        timeout: Optional[int] = None,
        background: bool = False,
        summary: SummaryOptions = Field(default_factory=SummaryOptions),
    ) -> dict[str, Any]:
        """
        Run a shell command on a remote host over SSH.

        - background=False (default): waits for completion and returns status/summary inline (stdout/stderr omitted).
        - background=True: launches the command asynchronously and returns a job_id immediately.
        - summary: optional log summarisation (basic = regex, extreme = Small LLM with basic fallback).
        """
        raw_input = {
            "host": host, "username": username, "password": password,
            "command": command, "timeout": timeout, "background": background,
            "summary": summary.model_dump() if summary else None,
        }

        summary_req = None
        if summary and summary.enabled:
            summary_req = SummaryRequest(enabled=True, mode=summary.mode)

        async with log_request(repo, "ssh_execute", raw_input) as tracker:
            if background:
                result = await job_manager.run_background(
                    host=host, username=username, password=password,
                    command=command, timeout=timeout,
                )
            else:
                result = await job_manager.run_sync(
                    host=host, username=username, password=password,
                    command=command, timeout=timeout,
                    summary_req=summary_req,
                )
            tracker.set_response(result)

        return result
