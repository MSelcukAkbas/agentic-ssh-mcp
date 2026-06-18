from dataclasses import dataclass, field
import os


@dataclass
class AppConfig:
    db_path: str = field(default_factory=lambda: os.environ.get("SSH_MCP_DB", "./.data/ssh_mcp.db"))
    default_timeout: int = 30
    max_inline_output: int = 4000

    ollama_url: str = field(
        default_factory=lambda: os.environ.get(
            "OLLAMA_URL", "http://localhost:11434/api/generate"
        )
    )
    ollama_model: str = field(
        default_factory=lambda: os.environ.get("OLLAMA_MODEL", "phi3:mini")
    )

    # How long to keep model warm while requests are flowing (Ollama keep_alive string)
    summary_warm_keep_alive: str = "30m"
    # Seconds of inactivity before idle-watcher unloads the model
    summary_idle_release_seconds: int = 600
    # How often the idle-watcher polls (seconds)
    summary_idle_check_interval: int = 60


config = AppConfig()
