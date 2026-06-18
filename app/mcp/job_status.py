from typing import Any, Optional

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from app.core.models import JobStatus, SummaryMode
from app.mcp.request_logger import log_request
from app.mcp.ssh_execute import SummaryOptions


def register(mcp: FastMCP, repo, summarizer=None) -> None:

    @mcp.tool
    async def check_job_status(
        job_id: str,
        summary: SummaryOptions = Field(default_factory=SummaryOptions),
    ) -> dict[str, Any]:
        """
        Retrieve the current status and summary of a job.

        - summary: produce a log summary from the full (untruncated) DB output.
        """
        raw_input = {
            "job_id": job_id,
            "summary": summary.model_dump() if summary else None,
        }

        async with log_request(repo, "check_job_status", raw_input) as tracker:
            job = await repo.get_job(job_id)
            if job is None:
                result: dict[str, Any] = {"error": "job_not_found", "job_id": job_id}
                tracker.set_response(result)
                return result

            output = await repo.get_job_output(job_id)
            stdout, stderr = output["stdout"], output["stderr"]

            result = {
                "job_id": job_id,
                "status": job["status"],
                "exit_code": job["exit_code"],
                "created_at": job["created_at"],
                "started_at": job["started_at"],
                "finished_at": job["finished_at"],
                "details_available": True,
                "source": "status",
                "authority": "replica",
            }

            # Sadece hata durumlarında tail eklenir (exit_code != 0 veya status timeout/failed ise)
            is_error = False
            if job["exit_code"] is not None and job["exit_code"] != 0:
                is_error = True
            elif job["status"] in (JobStatus.FAILED, JobStatus.TIMEOUT):
                is_error = True

            if is_error:
                combined = stdout + stderr
                result["tail"] = combined[-50:] if len(combined) > 50 else combined

            if summary and summary.enabled and summarizer:
                combined_full = stdout + "\n" + stderr
                summary_text, used_mode = await summarizer.summarize(combined_full, summary.mode)
                result["summary"] = summary_text
                result["summary_mode"] = used_mode

            tracker.set_response(result)

        return result

    @mcp.tool
    async def get_job_output(job_id: str) -> dict[str, Any]:
        """
        Retrieve the complete stdout and stderr for a specific job.
        """
        raw_input = {"job_id": job_id}

        async with log_request(repo, "get_job_output", raw_input) as tracker:
            job = await repo.get_job(job_id)
            if job is None:
                result = {"error": "job_not_found", "job_id": job_id}
                tracker.set_response(result)
                return result

            output = await repo.get_job_output(job_id)
            result = {
                "job_id": job_id,
                "stdout": output["stdout"],
                "stderr": output["stderr"],
                "source": "output",
                "authority": "snapshot",
            }
            tracker.set_response(result)

        return result
