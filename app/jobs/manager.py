import asyncio
import uuid
from typing import Any, Optional

from app.core.config import AppConfig
from app.core.models import JobStatus, StreamType, SummaryMode, SummaryRequest
from app.db.repository import Repository
from app.ssh.client import run_command


class JobManager:
    def __init__(self, repo: Repository, config: AppConfig, summarizer=None) -> None:
        self._repo = repo
        self._config = config
        self._summarizer = summarizer
        # Keep references so background tasks are not garbage-collected
        self._tasks: set[asyncio.Task] = set()

    def _new_job_id(self) -> str:
        return str(uuid.uuid4())

    async def _execute(
        self,
        job_id: str,
        host: str,
        username: str,
        command: str,
        password: Optional[str],
        timeout: Optional[int],
    ) -> None:
        """Core SSH execution that writes results to the DB."""
        result = await run_command(
            host=host,
            username=username,
            password=password,
            command=command,
            timeout=timeout,
            hard_cap=self._config.default_timeout,
        )

        await self._repo.append_output(job_id, StreamType.STDOUT, result.stdout)
        if result.stderr:
            await self._repo.append_output(job_id, StreamType.STDERR, result.stderr)

        await self._repo.update_job_status(job_id, result.status, result.exit_code)

    async def _build_response(
        self,
        job_id: str,
        host: str,
        username: str,
        command: str,
        summary_req: Optional[SummaryRequest],
        is_background: bool,
    ) -> dict[str, Any]:
        job = await self._repo.get_job(job_id)
        output = await self._repo.get_job_output(job_id)
        stdout, stderr = output["stdout"], output["stderr"]

        resp: dict[str, Any] = {
            "job_id": job_id,
            "status": job["status"],
            "exit_code": job["exit_code"],
            "details_available": True,
            "source": "execution",
            "authority": "primary",
        }

        # Sadece hata durumlarında tail eklenir (exit_code != 0 veya status timeout/failed ise)
        is_error = False
        if job["exit_code"] is not None and job["exit_code"] != 0:
            is_error = True
        elif job["status"] in (JobStatus.FAILED, JobStatus.TIMEOUT):
            is_error = True

        if is_error:
            combined = stdout + stderr
            resp["tail"] = combined[-50:] if len(combined) > 50 else combined

        if summary_req and summary_req.enabled and self._summarizer:
            combined_full = stdout + "\n" + stderr
            summary_text, used_mode = await self._summarizer.summarize(
                combined_full, summary_req.mode
            )
            resp["summary"] = summary_text
            resp["summary_mode"] = used_mode

        return resp

    async def run_sync(
        self,
        host: str,
        username: str,
        command: str,
        password: Optional[str] = None,
        timeout: Optional[int] = None,
        summary_req: Optional[SummaryRequest] = None,
    ) -> dict[str, Any]:
        job_id = self._new_job_id()
        await self._repo.create_job(job_id, host, username, command, is_background=False)

        await self._execute(job_id, host, username, command, password, timeout)

        return await self._build_response(
            job_id, host, username, command, summary_req, is_background=False
        )

    async def run_background(
        self,
        host: str,
        username: str,
        command: str,
        password: Optional[str] = None,
        timeout: Optional[int] = None,
    ) -> dict[str, Any]:
        job_id = self._new_job_id()
        await self._repo.create_job(job_id, host, username, command, is_background=True)

        async def _bg() -> None:
            try:
                await self._execute(job_id, host, username, command, password, timeout)
            except Exception as exc:
                await self._repo.update_job_status(job_id, JobStatus.FAILED, exit_code=None)

        task = asyncio.create_task(_bg())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

        return {"job_id": job_id, "status": JobStatus.RUNNING}
