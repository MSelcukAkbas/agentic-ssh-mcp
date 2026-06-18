"""
OllamaModelManager — controls the lifecycle of the Gemma (or any Ollama) model
used by the 'extreme' summarisation mode.

Strategy:
- On first request: preload the model by sending an empty prompt with keep_alive=warm_keep_alive.
- On each summarisation request: pass keep_alive=warm_keep_alive so Ollama extends the TTL.
- Background idle-watcher task: if no request arrives for `idle_release_seconds`, send
  keep_alive=0 to unload the model and free RAM/GPU.
- Next request after an unload triggers a new preload transparently.
"""

import asyncio
import logging
from time import monotonic
from typing import Optional

import requests

logger = logging.getLogger(__name__)


class OllamaModelManager:
    def __init__(
        self,
        ollama_url: str,
        model: str,
        warm_keep_alive: str = "30m",
        idle_release_seconds: int = 600,
        idle_check_interval: int = 60,
    ) -> None:
        self._url = ollama_url
        self._model = model
        self._warm_keep_alive = warm_keep_alive
        self._idle_release_seconds = idle_release_seconds
        self._idle_check_interval = idle_check_interval

        self._loaded = False
        self._last_used: float = 0.0
        self._lock = asyncio.Lock()
        self._watcher_task: Optional[asyncio.Task] = None

    # ---------------------------------------------------------------- public

    def start_watcher(self) -> None:
        """Call once from lifespan startup."""
        self._watcher_task = asyncio.create_task(self._idle_watcher())

    def stop_watcher(self) -> None:
        """Call from lifespan shutdown."""
        if self._watcher_task:
            self._watcher_task.cancel()

    async def ensure_warm(self) -> None:
        """Preload model if not already loaded."""
        async with self._lock:
            if not self._loaded:
                await asyncio.get_event_loop().run_in_executor(None, self._preload)
                self._loaded = True
        self._last_used = monotonic()

    def touch(self) -> None:
        """Record that a request is happening (call after ensure_warm)."""
        self._last_used = monotonic()

    def test_connection(self) -> None:
        """Verify Ollama server connection and check if the requested model is pulled."""
        from urllib.parse import urlparse, urlunparse
        try:
            parsed = urlparse(self._url)
            tags_url = urlunparse((parsed.scheme, parsed.netloc, "/api/tags", "", "", ""))
            
            resp = requests.get(tags_url, timeout=5)
            if resp.status_code != 200:
                raise RuntimeError(f"Ollama tags endpoint returned status code {resp.status_code}: {resp.text}")
            
            data = resp.json()
            models = data.get("models", [])
            pulled_models = [m.get("name", "") for m in models]
            
            target_model = self._model
            alternatives = {target_model}
            if ":" not in target_model:
                alternatives.add(f"{target_model}:latest")
            else:
                alternatives.add(target_model.split(":")[0])
            
            model_exists = any(
                m_name in alternatives or any(alt in m_name for alt in alternatives)
                for m_name in pulled_models
            )
            
            if not model_exists:
                raise ValueError(
                    f"Model '{self._model}' is not pulled in Ollama. "
                    f"Available models: {', '.join(pulled_models) if pulled_models else 'None'}. "
                    f"Please run 'ollama pull {self._model}' first."
                )
        except Exception as exc:
            raise ConnectionError(
                f"Ollama server check failed for model '{self._model}'. "
                f"Ensure Ollama is running and accessible. "
                f"Error details: {exc}"
            ) from exc

    @property
    def warm_keep_alive(self) -> int:
        # -1: Ollama never auto-unloads; idle-watcher sends keep_alive=0 to unload
        return -1

    # --------------------------------------------------------------- private

    def _preload(self) -> None:
        try:
            # keep_alive=-1: Ollama never auto-unloads; only our idle-watcher controls lifecycle
            requests.post(
                self._url,
                json={"model": self._model, "prompt": "hi", "keep_alive": -1, "stream": False},
                timeout=30,
            )
            logger.info("Ollama model '%s' preloaded (keep_alive=-1)", self._model)
        except Exception as exc:
            logger.warning("Ollama preload failed (non-fatal): %s", exc)

    def _unload(self) -> None:
        try:
            requests.post(
                self._url,
                json={"model": self._model, "prompt": "", "keep_alive": 0},
                timeout=10,
            )
            logger.info("Ollama model '%s' unloaded (idle timeout reached)", self._model)
        except Exception as exc:
            logger.warning("Ollama unload failed (non-fatal): %s", exc)

    async def _idle_watcher(self) -> None:
        while True:
            try:
                await asyncio.sleep(self._idle_check_interval)
                if self._loaded and self._last_used > 0:
                    idle_for = monotonic() - self._last_used
                    if idle_for >= self._idle_release_seconds:
                        async with self._lock:
                            if self._loaded:
                                await asyncio.get_event_loop().run_in_executor(None, self._unload)
                                self._loaded = False
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Idle-watcher error (non-fatal): %s", exc)
