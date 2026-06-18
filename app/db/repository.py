import json
from datetime import datetime, timezone
from typing import Any, Optional

from app.db.database import Database
from app.core.models import JobStatus, StreamType


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Repository:
    def __init__(self, db: Database) -> None:
        self._db = db

    # ------------------------------------------------------------------ jobs

    async def create_job(
        self,
        job_id: str,
        host: str,
        username: str,
        command: str,
        is_background: bool,
    ) -> None:
        now = _now()
        async with self._db.lock:
            await self._db.conn.execute(
                """
                INSERT INTO jobs (job_id, host, username, command, status,
                                  is_background, created_at, started_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, host, username, command, JobStatus.RUNNING, int(is_background), now, now),
            )
            await self._db.conn.commit()

    async def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        exit_code: Optional[int] = None,
    ) -> None:
        now = _now()
        async with self._db.lock:
            await self._db.conn.execute(
                """
                UPDATE jobs
                SET status = ?, exit_code = ?, finished_at = ?
                WHERE job_id = ?
                """,
                (status, exit_code, now, job_id),
            )
            await self._db.conn.commit()

    async def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        async with self._db.conn.execute(
            "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def list_jobs_by_host(self, host: str, username: str) -> list[dict[str, Any]]:
        async with self._db.conn.execute(
            """
            SELECT job_id, command, status, is_background, exit_code,
                   created_at, finished_at
            FROM jobs
            WHERE host = ? AND username = ?
            ORDER BY created_at DESC
            """,
            (host, username),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    # --------------------------------------------------------------- outputs

    async def append_output(
        self, job_id: str, stream_type: StreamType, content: str
    ) -> None:
        now = _now()
        async with self._db.lock:
            await self._db.conn.execute(
                """
                INSERT INTO job_output (job_id, stream_type, content, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (job_id, stream_type, content, now),
            )
            await self._db.conn.commit()

    async def get_job_output(self, job_id: str) -> dict[str, str]:
        """Return {"stdout": ..., "stderr": ...} by concatenating all chunks."""
        async with self._db.conn.execute(
            """
            SELECT stream_type, content
            FROM job_output
            WHERE job_id = ?
            ORDER BY id ASC
            """,
            (job_id,),
        ) as cur:
            rows = await cur.fetchall()
        stdout_parts, stderr_parts = [], []
        for row in rows:
            if row["stream_type"] == StreamType.STDOUT:
                stdout_parts.append(row["content"])
            else:
                stderr_parts.append(row["content"])
        return {"stdout": "".join(stdout_parts), "stderr": "".join(stderr_parts)}

    # ---------------------------------------------------------- request log

    async def log_request(
        self,
        tool_name: str,
        input_data: dict[str, Any],
        response_data: Optional[dict[str, Any]] = None,
        success: bool = True,
        error_message: Optional[str] = None,
    ) -> None:
        now = _now()
        async with self._db.lock:
            await self._db.conn.execute(
                """
                INSERT INTO request_log
                    (tool_name, input_json, response_json, success, error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    tool_name,
                    json.dumps(input_data),
                    json.dumps(response_data) if response_data is not None else None,
                    int(success),
                    error_message,
                    now,
                ),
            )
            await self._db.conn.commit()
