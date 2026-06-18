from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastmcp import FastMCP
from fastmcp.server.lifespan import lifespan as make_lifespan

from app.core.config import config as app_config
from app.db.database import Database
from app.db.repository import Repository
from app.jobs.manager import JobManager
from app.summarizer.model_manager import OllamaModelManager
from app.summarizer.service import SummaryService
from app.mcp import ssh_execute, job_status, ssh_history


# ------------------------------------------------------------------ globals
# These are module-level so tool modules can hold references after registration.
_db = Database(app_config.db_path)
_repo = Repository(_db)
_model_mgr = OllamaModelManager(
    ollama_url=app_config.ollama_url,
    model=app_config.ollama_model,
    warm_keep_alive=app_config.summary_warm_keep_alive,
    idle_release_seconds=app_config.summary_idle_release_seconds,
    idle_check_interval=app_config.summary_idle_check_interval,
)
_summarizer = SummaryService(
    model_manager=_model_mgr,
    ollama_url=app_config.ollama_url,
    model=app_config.ollama_model,
)
_job_manager = JobManager(repo=_repo, config=app_config, summarizer=_summarizer)


# ----------------------------------------------------------------- lifespan
@asynccontextmanager
async def _lifespan(server: FastMCP) -> AsyncIterator[dict]:
    import asyncio
    import sys
    try:
        await asyncio.get_event_loop().run_in_executor(None, _model_mgr.test_connection)
    except Exception as exc:
        print(f"WARNING: Ollama startup check failed. Falling back to basic summarization only. Details: {exc}", file=sys.stderr)

    await _db.init_db()
    _model_mgr.start_watcher()
    try:
        yield {}
    finally:
        _model_mgr.stop_watcher()
        await _db.close()


# ---------------------------------------------------------------- MCP server
mcp = FastMCP(name="ssh-mcp", lifespan=_lifespan)

ssh_execute.register(mcp, _job_manager, _repo)
job_status.register(mcp, _repo, _summarizer)
ssh_history.register(mcp, _repo)


# -------------------------------------------------------------------- entry
if __name__ == "__main__":
    mcp.run()
