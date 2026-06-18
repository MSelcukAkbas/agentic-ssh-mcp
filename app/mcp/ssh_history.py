from typing import Any

from fastmcp import FastMCP

from app.mcp.request_logger import log_request


def register(mcp: FastMCP, repo) -> None:

    @mcp.tool
    async def get_ssh_history(host: str, username: str) -> dict[str, Any]:
        """Return past SSH jobs for a given host/username pair (newest first)."""
        raw_input = {"host": host, "username": username}

        async with log_request(repo, "get_ssh_history", raw_input) as tracker:
            jobs = await repo.list_jobs_by_host(host, username)
            result: dict[str, Any] = {
                "host": host,
                "username": username,
                "count": len(jobs),
                "jobs": jobs,
            }
            tracker.set_response(result)

        return result
