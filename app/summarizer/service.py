import asyncio
import logging
from typing import Optional

from app.core.models import SummaryMode
from app.summarizer.log_summarizer import LogSummarizer
from app.summarizer.model_manager import OllamaModelManager

logger = logging.getLogger(__name__)


class SummaryService:
    def __init__(self, model_manager: OllamaModelManager, ollama_url: str, model: str) -> None:
        self._mgr = model_manager
        self._ollama_url = ollama_url
        self._model = model

    async def summarize(self, text: str, mode: SummaryMode) -> tuple[str, str]:
        """
        Returns (summary_text, effective_mode_used).
        If extreme fails or Ollama is unavailable, falls back to basic.
        """
        if mode == SummaryMode.EXTREME:
            return await self._extreme(text)
        return self._basic(text), SummaryMode.BASIC

    # ---------------------------------------------------------------- modes

    def _basic(self, text: str) -> str:
        return LogSummarizer(mode="normal").summarize(text)

    async def _extreme(self, text: str) -> tuple[str, str]:
        try:
            await self._mgr.ensure_warm()
            self._mgr.touch()
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: LogSummarizer(
                    mode="llm",
                    ollama_url=self._ollama_url,
                    model=self._model,
                    keep_alive=self._mgr.warm_keep_alive,
                ).summarize(text),
            )
            if result.startswith("LLM error:"):
                raise RuntimeError(result)
            return result, SummaryMode.EXTREME
        except Exception as exc:
            logger.warning("Extreme summarisation failed, falling back to basic: %s", exc)
            return self._basic(text), SummaryMode.BASIC
