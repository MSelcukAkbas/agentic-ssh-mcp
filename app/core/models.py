from enum import Enum
from dataclasses import dataclass
from typing import Optional


class JobStatus(str, Enum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    TIMEOUT = "timeout"


class StreamType(str, Enum):
    STDOUT = "stdout"
    STDERR = "stderr"


class SummaryMode(str, Enum):
    BASIC = "basic"
    EXTREME = "extreme"


@dataclass
class SSHResult:
    stdout: str
    stderr: str
    exit_code: Optional[int]
    status: JobStatus


@dataclass
class SummaryRequest:
    enabled: bool = False
    mode: SummaryMode = SummaryMode.BASIC
