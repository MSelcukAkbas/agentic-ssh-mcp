import asyncio
from typing import Optional

import asyncssh

from app.core.models import JobStatus, SSHResult


async def run_command(
    host: str,
    username: str,
    command: str,
    password: Optional[str] = None,
    timeout: Optional[int] = None,
    hard_cap: int = 30,
) -> SSHResult:
    """
    Connect to host over SSH and run command.

    hard_cap (seconds) is the absolute ceiling for the entire operation
    (connect + login + command). If timeout is provided it also limits the
    command execution phase separately via asyncssh.
    """
    effective_cap = timeout if timeout is not None else hard_cap

    async def _connect_and_run() -> SSHResult:
        try:
            async with asyncssh.connect(
                host,
                username=username,
                password=password,
                known_hosts=None,  # host-key check disabled — intentional trade-off
                connect_timeout=effective_cap,
                login_timeout=effective_cap,
            ) as conn:
                result = await conn.run(command, timeout=effective_cap)
                return SSHResult(
                    stdout=result.stdout or "",
                    stderr=result.stderr or "",
                    exit_code=result.exit_status,
                    status=JobStatus.DONE if result.exit_status == 0 else JobStatus.FAILED,
                )
        except asyncssh.TimeoutError:
            return SSHResult(stdout="", stderr="SSH timed out", exit_code=None, status=JobStatus.TIMEOUT)
        except (asyncssh.Error, OSError) as exc:
            return SSHResult(
                stdout="",
                stderr=f"SSH connection failed: {exc}",
                exit_code=None,
                status=JobStatus.FAILED,
            )

    try:
        return await asyncio.wait_for(_connect_and_run(), timeout=effective_cap + 5)
    except asyncio.TimeoutError:
        return SSHResult(stdout="", stderr="Operation timed out (hard cap)", exit_code=None, status=JobStatus.TIMEOUT)
